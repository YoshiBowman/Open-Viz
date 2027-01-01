#include "vizcore/programmer.h"

#include <algorithm>
#include <cmath>

namespace viz {

namespace {


// One function of one channel of the fixture, with what it takes to set it.
struct Handle {
    const ChannelInstance* instance = nullptr;
    const DmxChannel* channel = nullptr;
    const ChannelFunction* function = nullptr;
};

std::vector<Handle> handles_of(const ModeEvaluator& mode, std::string_view attribute) {
    std::vector<Handle> out;
    for (const ChannelInstance& instance : mode.channels()) {
        if (instance.dmx_break != 1 || instance.offsets.empty()) continue;
        const DmxChannel& channel = mode.mode().channels[static_cast<size_t>(instance.channel)];
        for (const LogicalChannel& logical : channel.logical_channels) {
            for (const ChannelFunction& function : logical.functions) {
                if (function.attribute == attribute) out.push_back({&instance, &channel, &function});
            }
        }
    }
    return out;
}

void write(std::vector<uint8_t>& frame, const ChannelInstance& instance, uint32_t value) {
    for (size_t k = 0; k < instance.offsets.size(); ++k) {
        const size_t at = static_cast<size_t>(instance.offsets[k] - 1);
        if (at < frame.size()) frame[at] = static_cast<uint8_t>(value >> (8 * (instance.offsets.size() - 1 - k)));
    }
}

uint32_t read(const std::vector<uint8_t>& frame, const ChannelInstance& instance) {
    uint32_t value = 0;
    for (int offset : instance.offsets) value = value << 8 | (static_cast<size_t>(offset - 1) < frame.size() ? frame[static_cast<size_t>(offset - 1)] : 0u);
    return value;
}

// A function that only works while another channel is in some range: that channel is put there, if it is not.
void wake(const ModeEvaluator& mode, std::vector<uint8_t>& frame, const Handle& handle) {
    const ChannelFunction& function = *handle.function;
    if (function.mode_master_channel < 0) return;
    for (const ChannelInstance& master : mode.channels()) {
        if (master.channel != function.mode_master_channel || master.offsets.empty() || master.dmx_break != 1) continue;
        const uint32_t now = read(frame, master);
        if (now < function.mode_from || now > function.mode_to) write(frame, master, function.mode_from);
    }
}

// Sets a function to a physical value, as near as its range goes.
void set_physical(const ModeEvaluator& mode, std::vector<uint8_t>& frame, const Handle& handle, double physical) {
    const ChannelFunction& function = *handle.function;
    const double span = function.physical_to - function.physical_from;
    const double share = std::fabs(span) > 1e-12 ? std::min(1.0, std::max(0.0, (physical - function.physical_from) / span)) : 0.0;
    wake(mode, frame, handle);
    write(frame, *handle.instance, function.dmx_from + static_cast<uint32_t>(share * static_cast<double>(function.dmx_to - function.dmx_from) + 0.5));
}

// The level of a channel set at which its wheel stands right on the slot. A set may hold the wheel up to half a slot
// to one side, from one end of its range to the other (as colour scrolls do): then at the end, or the place between, where
// that is nothing, or the next slot's edge would stand in the beam. Any level does for the others: the middle.
uint32_t on_the_slot(const ChannelSet& set) {
    const double from = set.physical_from.value_or(0.0), to = set.physical_to.value_or(0.0);
    if (from != to && from * to <= 0.0) return set.dmx_from + static_cast<uint32_t>(std::lround((0.0 - from) / (to - from) * static_cast<double>(set.dmx_to - set.dmx_from)));
    return set.dmx_from + (set.dmx_to - set.dmx_from) / 2;
}

// Whether a wheel's slot can be chosen by this function, and doing so: on_the_slot of the channel set that names it.
bool choose_slot(const ModeEvaluator& mode, std::vector<uint8_t>& frame, const Handle& handle, int slot) {
    for (const ChannelSet& set : handle.function->channel_sets) {
        if (set.wheel_slot_index != slot || set.dmx_to < set.dmx_from) continue;
        wake(mode, frame, handle);
        write(frame, *handle.instance, on_the_slot(set));
        return true;
    }
    return false;
}

const Wheel* wheel_named(const FixtureType& fixture, const std::string& name) {
    for (const Wheel& wheel : fixture.wheels) {
        if (wheel.name == name) return &wheel;
    }
    return nullptr;
}

bool set_color(const FixtureModel& model, std::vector<uint8_t>& frame, std::array<double, 3> color, double level) {
    const ModeEvaluator& mode = model.evaluator();
    const double most = std::max(color[0], std::max(color[1], color[2]));
    for (double& part : color) part = most > 0.0 ? std::max(0.0, part / most) : 1.0;
    const double white = std::min(color[0], std::min(color[1], color[2]));
    bool done = false;
    // Emitters, each as much as the colour holds of it. White is helped by the white ones; what is in between by what
    // is there for it, and nothing else is left on from before.
    const double r = color[0], g = color[1], b = color[2];
    const std::pair<const char*, double> emitters[] = {
        {"ColorAdd_R", r}, {"ColorAdd_G", g}, {"ColorAdd_B", b}, {"ColorRGB_Red", r}, {"ColorRGB_Green", g}, {"ColorRGB_Blue", b},
        {"ColorAdd_W", white}, {"ColorAdd_WW", white}, {"ColorAdd_CW", white},
        {"ColorAdd_RY", std::min(r, 2.0 * g) * (1.0 - b)}, {"ColorAdd_GY", std::min(r, g) * (1.0 - b)}, {"ColorAdd_C", std::min(g, b) * (1.0 - r)},
        {"ColorAdd_GC", std::min(g, b) * (1.0 - r)}, {"ColorAdd_BC", std::min(g, b) * (1.0 - r)}, {"ColorAdd_BM", std::min(r, b) * (1.0 - g)}, {"ColorAdd_M", std::min(r, b) * (1.0 - g)},
        {"ColorAdd_RM", std::min(r, b) * (1.0 - g)}, {"ColorAdd_UV", 0.0}};
    const bool primaries = !handles_of(mode, "ColorAdd_R").empty() || !handles_of(mode, "ColorRGB_Red").empty();
    for (const auto& [attribute, amount] : emitters) {
        if (!primaries) break;    // a light of whites alone has no colour to be asked for
        for (const Handle& handle : handles_of(mode, attribute)) {
            const bool rising = handle.function->physical_to >= handle.function->physical_from;
            const double low = rising ? handle.function->physical_from : handle.function->physical_to, high = rising ? handle.function->physical_to : handle.function->physical_from;
            set_physical(mode, frame, handle, low + (high - low) * std::min(1.0, amount) * level);
            done = true;
        }
    }
    // Colour flags take away. How much of each makes the colour asked for depends on their glass: a cyan flag all the
    // way in is a deep blue on many heads. So beginning with what simple flags would need, they are moved for as
    // long as what comes out gets nearer, by eye (the roots of the parts), to what was asked for.
    const std::pair<const char*, double> flags[] = {{"ColorSub_C", 1.0 - r}, {"ColorSub_M", 1.0 - g}, {"ColorSub_Y", 1.0 - b}};
    std::array<std::vector<Handle>, 3> glasses;
    std::array<double, 3> in = {flags[0].second, flags[1].second, flags[2].second};
    bool flagged = false;
    for (size_t k = 0; k < 3; ++k) {
        glasses[k] = handles_of(mode, flags[k].first);
        flagged = flagged || !glasses[k].empty();
    }
    if (flagged) {
        std::vector<ChannelValue> values;
        FixtureState state;
        // Tried on a copy that is lit: a beam that is dark has no colour to look at.
        std::vector<uint8_t> tried = frame;
        model.set_full(tried);
        const auto set = [&](std::vector<uint8_t>& into, const std::array<double, 3>& amounts) {
            for (size_t k = 0; k < 3; ++k) {
                for (const Handle& handle : glasses[k]) {
                    const double low = std::min(handle.function->physical_from, handle.function->physical_to), high = std::max(handle.function->physical_from, handle.function->physical_to);
                    set_physical(mode, into, handle, low + (high - low) * amounts[k]);
                }
            }
        };
        const auto off = [&](const std::array<double, 3>& amounts) {
            set(tried, amounts);
            mode.evaluate(tried.data(), tried.size(), values);
            model.resolve(values, state);
            if (state.beams.empty()) return 0.0;
            const ColorRGB& now = state.beams[0].color;
            const double top = std::max(1e-9, std::max(now.r, std::max(now.g, now.b)));
            const double parts[3] = {now.r / top, now.g / top, now.b / top};
            double away = 0.0;
            for (size_t k = 0; k < 3; ++k) away += std::pow(std::sqrt(std::max(0.0, parts[k])) - std::sqrt(color[k]), 2.0);
            return away + 0.002 * (amounts[0] + amounts[1] + amounts[2]);    // of two mixtures as good, the one that takes less light
        };
        double best = off(in);
        for (double step = 0.4; step > 0.004;) {
            bool better = false;
            for (size_t k = 0; k < 3 && !better; ++k) {
                if (glasses[k].empty()) continue;
                for (const double way : {-step, step}) {
                    std::array<double, 3> next = in;
                    next[k] = std::min(1.0, std::max(0.0, in[k] + way));
                    if (next[k] == in[k]) continue;
                    const double now = off(next);
                    if (now < best - 1e-6) {
                        best = now;
                        in = next;
                        better = true;
                        break;
                    }
                }
            }
            if (!better) step *= 0.5;
        }
        set(frame, in);
        done = true;
    }
    // A colour wheel: the nearest glass where that is all there is, out of the way where there is mixing.
    for (const Handle& handle : handles_of(mode, "Color1")) {
        const Wheel* wheel = wheel_named(mode.fixture(), handle.function->wheel);
        if (!wheel || wheel->slots.empty()) continue;
        int best = 0;
        double nearest = 1e9;
        for (size_t slot = 0; slot < wheel->slots.size(); ++slot) {
            const ColorRGB glass = wheel_color_at(*wheel, static_cast<double>(slot) / static_cast<double>(wheel->slots.size()));
            const double top = std::max(1e-6, std::max(glass.r, std::max(glass.g, glass.b)));
            // By eye rather than by light: the roots of the parts are nearer to how unlike two colours look.
            const std::array<double, 3> target = primaries || done ? std::array<double, 3>{1.0, 1.0, 1.0} : color;
            const double away = std::pow(std::sqrt(glass.r / top) - std::sqrt(target[0]), 2.0) + std::pow(std::sqrt(glass.g / top) - std::sqrt(target[1]), 2.0) + std::pow(std::sqrt(glass.b / top) - std::sqrt(target[2]), 2.0);
            if (away < nearest - 1e-9) {
                nearest = away;
                best = static_cast<int>(slot) + 1;
            }
        }
        if (best > 0 && choose_slot(mode, frame, handle, best)) {
            done = true;
            break;
        }
    }
    return done;
}

// A head's own light: where it leaves and which way, as the first of its beams has it.
struct Head {
    const FixtureModel& model;
    const std::vector<int> moving;
    Matrix4 rest;                // from the last part that moves down to the beam nothing turns: that much is the same whatever the head does
    size_t part = 0;
    bool found = false;

    explicit Head(const FixtureModel& of) : model(of), moving(moving_parts(of)) {
        const std::vector<GeometryInstance>& tree = model.geometry();
        for (size_t i = 0; i < tree.size() && !found; ++i) {
            if (tree[i].geometry->type != GeometryType::Beam && tree[i].geometry->type != GeometryType::Laser) continue;
            rest = tree[i].local;
            for (int above = tree[i].parent; above >= 0 && !found; above = tree[static_cast<size_t>(above)].parent) {
                const auto at = std::find(moving.begin(), moving.end(), above);
                found = at != moving.end();
                if (found) part = static_cast<size_t>(at - moving.begin());
                else rest = multiply(tree[static_cast<size_t>(above)].local, rest);
            }
            break;
        }
    }
    // The beam's own coordinates in the fixture's, with the fixture as `frame` has it: it leaves along -Z.
    Matrix4 beam(const std::vector<uint8_t>& frame, const LookOptions& options) const {
        return multiply(fixture_look(model, moving, frame.data(), frame.size(), options).parts[part], rest);
    }
};

// Turns a head until its light passes through a place. Seen from outside, whatever its axes and the show's
// corrections are: how far off it points is measured and brought down.
bool set_aim(const FixtureModel& model, std::vector<uint8_t>& frame, const std::array<double, 3>& target, const LookOptions& options) {
    const ModeEvaluator& mode = model.evaluator();
    const std::vector<Handle> pans = handles_of(mode, "Pan"), tilts = handles_of(mode, "Tilt");
    if (pans.empty() && tilts.empty()) return false;
    std::vector<uint8_t> lit = frame;
    model.set_dimmers(lit, 1.0);
    const Head head(model);
    if (!head.found) return false;    // its beam hangs on nothing that moves
    struct Range {
        double low, high;
        double middle() const { return (low + high) / 2.0; }
    };
    const auto range = [](const std::vector<Handle>& handles) {
        return handles.empty() ? Range{0.0, 0.0} : Range{std::min(handles[0].function->physical_from, handles[0].function->physical_to), std::max(handles[0].function->physical_from, handles[0].function->physical_to)};
    };
    const Range pan = range(pans), tilt = range(tilts);
    const auto put = [&](double p, double t) {
        for (const Handle& handle : pans) set_physical(mode, lit, handle, p);
        for (const Handle& handle : tilts) set_physical(mode, lit, handle, t);
    };
    // How far off the place its light passes, in radians.
    const auto off = [&](double p, double t) {
        put(p, t);
        const Matrix4 at = head.beam(lit, options);
        double to[3], long_to = 0.0, cosine = 0.0;
        for (size_t k = 0; k < 3; ++k) {
            to[k] = target[k] - at.m[k][3];
            long_to += to[k] * to[k];
        }
        long_to = std::sqrt(long_to);
        if (long_to < 1e-6) return 0.0;
        for (size_t k = 0; k < 3; ++k) cosine += to[k] / long_to * -at.m[k][2];
        return std::acos(std::min(1.0, std::max(-1.0, cosine)));
    };
    // First roughly, over all it can do, with a slight liking for the middle of its pan; then closer and
    // closer from the best of those places. A head has several ways to point at one place, and the nearest
    // rough one may end at a stop short of it: the next best is tried then.
    struct Start {
        double cost, p, t;
    };
    std::vector<Start> starts;
    const int pan_steps = pans.empty() ? 0 : static_cast<int>(std::min(24.0, std::max(4.0, (pan.high - pan.low) / 30.0))), tilt_steps = tilts.empty() ? 0 : 10;
    for (int i = 0; i <= pan_steps; ++i) {
        for (int j = 0; j <= tilt_steps; ++j) {
            const double p = pan_steps ? pan.low + (pan.high - pan.low) * i / pan_steps : pan.low, t = tilt_steps ? tilt.low + (tilt.high - tilt.low) * j / tilt_steps : tilt.low;
            starts.push_back({off(p, t) + 0.05 * std::fabs(p - pan.middle()) / 180.0, p, t});
        }
    }
    std::sort(starts.begin(), starts.end(), [](const Start& one, const Start& other) { return one.cost < other.cost; });
    double best_p = starts[0].p, best_t = starts[0].t, best = 1e9;
    std::vector<double> tried;
    for (const Start& start : starts) {
        if (best < 1e-3 || tried.size() >= 6) break;
        if (std::any_of(tried.begin(), tried.end(), [&](double p) { return std::fabs(p - start.p) < 50.0; })) continue;    // the same way round as one already tried
        tried.push_back(start.p);
        double p = start.p, t = start.t, now = off(p, t);
        double step_p = pan_steps ? (pan.high - pan.low) / pan_steps : 0.0, step_t = tilt_steps ? (tilt.high - tilt.low) / tilt_steps : 0.0;
        for (int round = 0; round < 80 && now > 2e-4 && (step_p > 0.003 || step_t > 0.003); ++round) {
            bool better = false;
            static const double ways[8][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}, {1, 1}, {1, -1}, {-1, 1}, {-1, -1}};
            for (const auto& way : ways) {
                const double there_p = std::min(pan.high, std::max(pan.low, p + way[0] * step_p)), there_t = std::min(tilt.high, std::max(tilt.low, t + way[1] * step_t));
                const double here = off(there_p, there_t);
                if (here < now - 1e-9) {
                    now = here;
                    p = there_p;
                    t = there_t;
                    better = true;
                    break;
                }
            }
            if (!better) {
                step_p *= 0.5;
                step_t *= 0.5;
            }
        }
        if (now < best) {
            best = now;
            best_p = p;
            best_t = t;
        }
    }
    for (const Handle& handle : pans) set_physical(mode, frame, handle, best_p);
    for (const Handle& handle : tilts) set_physical(mode, frame, handle, best_t);
    return true;
}

// The physical value a function has in a frame; outside its own levels, that of its nearer end.
double physical_of(const std::vector<uint8_t>& frame, const Handle& handle) {
    const ChannelFunction& function = *handle.function;
    const double share = function.dmx_to > function.dmx_from
                             ? (static_cast<double>(std::min(std::max(read(frame, *handle.instance), function.dmx_from), function.dmx_to)) - function.dmx_from) / static_cast<double>(function.dmx_to - function.dmx_from)
                             : 0.0;
    return function.physical_from + (function.physical_to - function.physical_from) * share;
}

// The colour in the middle of the fixture's light with its dimmers up, the largest part 1; white where it gives none.
std::array<double, 3> color_of(const FixtureModel& model, std::vector<uint8_t> frame) {
    model.set_dimmers(frame, 1.0);
    std::vector<ChannelValue> values;
    FixtureState state;
    model.evaluator().evaluate(frame.data(), frame.size(), values);
    model.resolve(values, state);
    for (const BeamState& beam : state.beams) {
        const double top = std::max(beam.color.r, std::max(beam.color.g, beam.color.b));
        if (top > 1e-6) return {beam.color.r / top, beam.color.g / top, beam.color.b / top};
    }
    return {1.0, 1.0, 1.0};
}

// Whether a fixture has a dimmer; and how bright one without stands: its brightest emitter, 0 to 1.
bool has_dimmer(const FixtureModel& model, const std::vector<uint8_t>& frame) {
    std::vector<uint8_t> off = frame, on = frame;
    model.set_dimmers(off, 0.0);
    model.set_dimmers(on, 1.0);
    return off != on;
}

constexpr const char* kEmitters[] = {"ColorAdd_R", "ColorAdd_G", "ColorAdd_B", "ColorAdd_W", "ColorAdd_WW", "ColorAdd_CW", "ColorAdd_RY", "ColorAdd_GY", "ColorAdd_C", "ColorAdd_GC", "ColorAdd_BC",
                                      "ColorAdd_BM", "ColorAdd_M", "ColorAdd_RM", "ColorAdd_UV", "ColorRGB_Red", "ColorRGB_Green", "ColorRGB_Blue"};

double emitters_at(const ModeEvaluator& mode, const std::vector<uint8_t>& frame) {
    double top = 0.0;
    for (const char* attribute : kEmitters) {
        for (const Handle& handle : handles_of(mode, attribute)) {
            const double most = std::max(std::fabs(handle.function->physical_from), std::fabs(handle.function->physical_to));
            if (most > 0.0) top = std::max(top, std::fabs(physical_of(frame, handle)) / most);
        }
    }
    return top;
}

// Has a fixture's light at a share of what a frame has it at: its dimmers, or what lights one without.
void dim_to(const FixtureModel& model, const std::vector<uint8_t>& frame, std::vector<uint8_t>& into, double share) {
    const ModeEvaluator& mode = model.evaluator();
    std::vector<uint8_t> dark = frame;
    model.set_dark(dark);
    for (size_t index = 0; index < mode.channels().size(); ++index) {
        const ChannelInstance& instance = mode.channels()[index];
        if (instance.dmx_break != 1 || instance.offsets.empty() || model.dimmed_above(index)) continue;
        const double here = read(frame, instance), off = read(dark, instance);
        if (here != off) write(into, instance, static_cast<uint32_t>(std::lround(off + (here - off) * share)));
    }
}

constexpr double kTurn = 2.0 * 3.14159265358979323846;

// Where a movement is at a moment of its round, each way as a share of its size.
void place_of(Round::Kind kind, double at, double& across, double& up) {
    across = up = 0.0;
    switch (kind) {
        case Round::Kind::Circle: across = std::sin(kTurn * at); up = std::cos(kTurn * at); break;
        case Round::Kind::Eight: across = std::sin(kTurn * at); up = 0.5 * std::sin(2.0 * kTurn * at); break;
        case Round::Kind::Across: across = std::sin(kTurn * at); break;
        case Round::Kind::UpDown: up = std::sin(kTurn * at); break;
        // Two and three sweeps in one round: heads that are each somewhere else in it look as if each went its own way.
        case Round::Kind::Ballyhoo: across = std::sin(2.0 * kTurn * at); up = 0.8 * std::sin(3.0 * kTurn * at + 1.0); break;
        default: break;
    }
}

// How much of its light a fixture has at a moment of the round, before how far down it goes is counted in.
double light_at(Round::Kind kind, double at) {
    if (kind == Round::Kind::Pulse) return 0.5 + 0.5 * std::cos(kTurn * at);
    if (kind == Round::Kind::Chase) return at < 0.25 ? 1.0 : 0.0;
    double most = 0.0;    // Sparkle: five short flashes at uneven times, each there at once and gone in a moment
    for (const double flash : {0.03, 0.21, 0.36, 0.63, 0.82}) {
        if (at >= flash) most = std::max(most, 1.0 - (at - flash) / 0.06);
    }
    return most;
}

}  // namespace

std::optional<Round::Kind> round_named(std::string_view name) {
    static const std::pair<std::string_view, Round::Kind> kNames[] = {
        {"circle", Round::Kind::Circle}, {"eight", Round::Kind::Eight}, {"across", Round::Kind::Across}, {"updown", Round::Kind::UpDown}, {"ballyhoo", Round::Kind::Ballyhoo},
        {"rainbow", Round::Kind::Rainbow}, {"color", Round::Kind::Color}, {"pulse", Round::Kind::Pulse}, {"chase", Round::Kind::Chase}, {"sparkle", Round::Kind::Sparkle}, {"zoom", Round::Kind::Zoom}};
    for (const auto& [known, kind] : kNames) {
        if (known == name) return kind;
    }
    return std::nullopt;
}

std::vector<RoundTrack> round_of(const FixtureModel& model, const std::vector<uint8_t>& given, const Round& round, const LookOptions& options, const Matrix4& turned) {
    if (!model.valid()) return {};
    const ModeEvaluator& mode = model.evaluator();
    std::vector<uint8_t> frame = given;
    const std::vector<uint8_t> usual = mode.default_frame();
    for (size_t slot = frame.size(); slot < usual.size(); ++slot) frame.push_back(usual[slot]);
    std::vector<std::vector<uint8_t>> moments;

    if (round.kind <= Round::Kind::Ballyhoo) {
        const std::vector<Handle> pans = handles_of(mode, "Pan"), tilts = handles_of(mode, "Tilt");
        const Head head(model);
        if ((pans.empty() && tilts.empty()) || !head.found) return {};
        // How far the beam goes on the stage, and which way, for a degree of pan and one of tilt.
        std::vector<uint8_t> lit = frame;
        const auto way = [&](double pan_by, double tilt_by) {
            for (const Handle& handle : pans) set_physical(mode, lit, handle, physical_of(frame, handle) + pan_by);
            for (const Handle& handle : tilts) set_physical(mode, lit, handle, physical_of(frame, handle) + tilt_by);
            const Matrix4 at = multiply(turned, head.beam(lit, options));
            const double length = std::sqrt(at.m[0][2] * at.m[0][2] + at.m[1][2] * at.m[1][2] + at.m[2][2] * at.m[2][2]);
            return std::array<double, 3>{-at.m[0][2] / length, -at.m[1][2] / length, -at.m[2][2] / length};
        };
        constexpr double kStep = 2.0;    // degrees to each side: small enough for a direction, large enough for 8-bit channels
        const auto change = [&](bool pan, double& most) {
            const std::array<double, 3> one = way(pan ? kStep : 0.0, pan ? 0.0 : kStep), other = way(pan ? -kStep : 0.0, pan ? 0.0 : -kStep);
            std::array<double, 3> by = {one[0] - other[0], one[1] - other[1], one[2] - other[2]};
            most = std::sqrt(by[0] * by[0] + by[1] * by[1] + by[2] * by[2]) / (2.0 * kStep * kTurn / 360.0);
            return by;
        };
        double pan_moves = 0.0, tilt_moves = 0.0;
        const std::array<double, 3> pan_by = change(true, pan_moves), tilt_by = change(false, tilt_moves);
        // Pan is across, tilt is up: each the way round that has it so on the stage. What is to go toward stage left goes
        // toward the back where the beam is that way itself, and what is to go up goes toward the house where it points straight up or down.
        const auto sign = [](double first, double second) { return std::fabs(first) > 1e-3 ? (first < 0.0 ? -1.0 : 1.0) : second < 0.0 ? -1.0 : 1.0; };
        const double pan_sign = sign(pan_by[0], pan_by[1]) * (round.mirrored ? -1.0 : 1.0), tilt_sign = sign(tilt_by[2], -tilt_by[1]);
        // A beam near the axis it pans about hardly moves with it: it is panned further, but no more than three times as far.
        const double pan_far = round.size / std::max(pan_moves, 1.0 / 3.0), tilt_far = round.size;
        constexpr int kMoments = 96;
        for (int k = 0; k < kMoments; ++k) {
            double across = 0.0, up = 0.0;
            place_of(round.kind, static_cast<double>(k) / kMoments, across, up);
            std::vector<uint8_t> now = frame;
            const auto swing = [&](const std::vector<Handle>& handles, double by, double far) {
                for (const Handle& handle : handles) {
                    // Near a stop the whole movement is laid inside it, or it would lose a side.
                    const double low = std::min(handle.function->physical_from, handle.function->physical_to), high = std::max(handle.function->physical_from, handle.function->physical_to);
                    const double reach = std::min(far, (high - low) / 2.0), middle = std::min(high - reach, std::max(low + reach, physical_of(frame, handle)));
                    set_physical(mode, now, handle, middle + by * reach);
                }
            };
            if (round.kind != Round::Kind::UpDown) swing(pans, across * pan_sign, pan_far);
            if (round.kind != Round::Kind::Across) swing(tilts, up * tilt_sign, tilt_far);
            moments.push_back(std::move(now));
        }
    } else if (round.kind == Round::Kind::Rainbow || round.kind == Round::Kind::Color) {
        // One without a dimmer keeps the brightness its colours have; one that is dark stays dark.
        const double level = has_dimmer(model, frame) ? 1.0 : emitters_at(mode, frame);
        if (level < 0.004) return {};
        const std::array<double, 3> own = color_of(model, frame);
        const int count = 24;
        const double size = std::min(1.0, std::max(0.0, round.size));
        for (int k = 0; k < count; ++k) {
            std::array<double, 3> color{};
            const double at = static_cast<double>(k) / count;
            if (round.kind == Round::Kind::Rainbow) {
                for (size_t part = 0; part < 3; ++part) {
                    // Red, green and blue in turn, each up and down over two thirds of the round; by eye, so squared for light.
                    const double away = std::fabs(std::remainder(at - static_cast<double>(part) / 3.0, 1.0)) * 6.0;
                    const double strength = std::min(1.0, std::max(0.0, 2.0 - away));
                    color[part] = std::pow(1.0 - size * (1.0 - strength), 2.0);
                }
            } else {
                const double there = size * (0.5 - 0.5 * std::cos(kTurn * at));
                for (size_t part = 0; part < 3; ++part) color[part] = std::pow(std::sqrt(own[part]) * (1.0 - there) + std::sqrt(std::max(0.0, round.color[part])) * there, 2.0);
            }
            std::vector<uint8_t> now = frame;
            if (!set_color(model, now, color, level)) return {};
            moments.push_back(std::move(now));
        }
    } else if (round.kind == Round::Kind::Zoom) {
        const std::vector<Handle> zooms = handles_of(mode, "Zoom");
        if (zooms.empty()) return {};
        constexpr int kMoments = 48;
        for (int k = 0; k < kMoments; ++k) {
            std::vector<uint8_t> now = frame;
            for (const Handle& handle : zooms) {
                if (handle.function != zooms[0].function) continue;
                const double low = std::min(handle.function->physical_from, handle.function->physical_to), high = std::max(handle.function->physical_from, handle.function->physical_to);
                const double reach = std::min(1.0, std::max(0.0, round.size)) * (high - low) / 2.0, middle = std::min(high - reach, std::max(low + reach, physical_of(frame, handle)));
                set_physical(mode, now, handle, middle + reach * std::sin(kTurn * k / kMoments));
            }
            moments.push_back(std::move(now));
        }
    } else {
        constexpr int kMoments = 96;
        const double down = std::min(1.0, std::max(0.0, round.size));
        for (int k = 0; k < kMoments; ++k) {
            std::vector<uint8_t> now = frame;
            dim_to(model, frame, now, 1.0 - down * (1.0 - light_at(round.kind, static_cast<double>(k) / kMoments)));
            moments.push_back(std::move(now));
        }
    }

    // What of it is not simply the look: a track for every channel that is somewhere else at some moment.
    std::vector<RoundTrack> tracks;
    for (const ChannelInstance& instance : mode.channels()) {
        if (instance.dmx_break != 1 || instance.offsets.empty()) continue;
        RoundTrack track;
        bool same = true;
        const uint32_t here = read(frame, instance);
        for (const std::vector<uint8_t>& moment : moments) {
            track.values.push_back(read(moment, instance));
            same = same && track.values.back() == here;
        }
        if (same) continue;
        track.offsets = instance.offsets;
        track.geometry = instance.geometry_index;
        track.runs = channel_fades(mode.mode().channels[static_cast<size_t>(instance.channel)]);
        tracks.push_back(std::move(track));
    }
    return tracks;
}

CannotDo grant(const FixtureModel& model, std::vector<uint8_t>& frame, const Wish& wish, const LookOptions& options) {
    CannotDo cannot;
    if (!model.valid()) return {"dimmer", "color", "zoom", "aim", "pan", "tilt", "gobo", "frost", "iris"};
    const ModeEvaluator& mode = model.evaluator();
    const std::vector<uint8_t> usual = mode.default_frame();
    for (size_t slot = frame.size(); slot < usual.size(); ++slot) frame.push_back(usual[slot]);
    // A setting that is one function of its own: the first channel that has it, on every part that has one.
    const auto simply = [&](const char* attribute, double physical) {
        const std::vector<Handle> handles = handles_of(mode, attribute);
        const ChannelFunction* first = nullptr;
        for (const Handle& handle : handles) {
            if (!first) first = handle.function;
            if (handle.function == first) set_physical(mode, frame, handle, physical);
        }
        return !handles.empty();
    };

    bool colored = true;
    if (wish.color) {
        const std::array<double, 3> color = *wish.color;
        colored = set_color(model, frame, color, 1.0);
        if (!colored) cannot.push_back("color");
    }
    if (wish.dimmer) {
        const double level = std::min(1.0, std::max(0.0, *wish.dimmer));
        const std::vector<uint8_t> before = frame;
        std::vector<uint8_t> off = frame, on = frame;
        model.set_dimmers(off, 0.0);
        model.set_dimmers(on, 1.0);
        if (off != on) {
            model.set_dimmers(frame, level);
        } else if (level <= 0.0) {
            model.set_dark(frame);    // no dimmer: its colours are what there is to turn down
        } else {
            // Its emitters as they stand, or white where they are all down, at that level.
            bool any = false;
            for (const char* attribute : {"ColorAdd_R", "ColorAdd_G", "ColorAdd_B", "ColorAdd_W", "ColorAdd_WW", "ColorAdd_CW", "ColorAdd_RY", "ColorAdd_GY", "ColorAdd_C", "ColorAdd_UV", "ColorRGB_Red", "ColorRGB_Green", "ColorRGB_Blue"}) {
                uint32_t most = 0;
                for (const Handle& handle : handles_of(mode, attribute)) most = std::max(most, read(frame, *handle.instance));
                any = any || most > 0;
            }
            if (!any && !wish.color) any = set_color(model, frame, {1.0, 1.0, 1.0}, 1.0);
            double top = 0.0;
            std::vector<std::pair<Handle, double>> now;
            for (const char* attribute : {"ColorAdd_R", "ColorAdd_G", "ColorAdd_B", "ColorAdd_W", "ColorAdd_WW", "ColorAdd_CW", "ColorAdd_RY", "ColorAdd_GY", "ColorAdd_C", "ColorAdd_UV", "ColorRGB_Red", "ColorRGB_Green", "ColorRGB_Blue"}) {
                for (const Handle& handle : handles_of(mode, attribute)) {
                    const double share = static_cast<double>(read(frame, *handle.instance) - std::min(read(frame, *handle.instance), handle.function->dmx_from)) / std::max(1.0, static_cast<double>(handle.function->dmx_to - handle.function->dmx_from));
                    top = std::max(top, share);
                    now.emplace_back(handle, share);
                }
            }
            for (const auto& [handle, share] : now) {
                write(frame, *handle.instance, handle.function->dmx_from + static_cast<uint32_t>((top > 0.0 ? share / top : 0.0) * level * static_cast<double>(handle.function->dmx_to - handle.function->dmx_from) + 0.5));
            }
            if (now.empty()) cannot.push_back("dimmer");
        }
        // Brought up and still dark: its colours all stand at nothing, and nobody asked for one: white.
        if (level > 0.0 && !wish.color) {
            const std::vector<int> parts = moving_parts(model);
            if (fixture_look(model, parts, frame.data(), frame.size(), options).lights.empty()) set_color(model, frame, {1.0, 1.0, 1.0}, 1.0);
        }
        // Brought up and still dark: its shutter is shut at rest.
        const std::vector<int> moving = moving_parts(model);
        if (level > 0.0 && fixture_look(model, moving, frame.data(), frame.size(), options).lights.empty()) {
            for (const char* attribute : {"Shutter1", "Shutter2"}) {
                for (const Handle& handle : handles_of(mode, attribute)) {
                    if (std::max(handle.function->physical_from, handle.function->physical_to) > 0.5) set_physical(mode, frame, handle, 1.0);
                }
            }
        }
    }
    if (wish.zoom && !simply("Zoom", *wish.zoom)) cannot.push_back("zoom");
    if (wish.frost && !simply("Frost1", std::min(1.0, std::max(0.0, *wish.frost)))) cannot.push_back("frost");
    if (wish.iris) {
        const std::vector<Handle> irises = handles_of(mode, "Iris");
        for (const Handle& handle : irises) {
            const double open = std::max(handle.function->physical_from, handle.function->physical_to), shut = std::min(handle.function->physical_from, handle.function->physical_to);
            set_physical(mode, frame, handle, shut + (open - shut) * std::min(1.0, std::max(0.0, *wish.iris)));
        }
        if (irises.empty()) cannot.push_back("iris");
    }
    if (wish.gobo) {
        bool done = false;
        for (const Handle& handle : handles_of(mode, "Gobo1")) done = done || choose_slot(mode, frame, handle, *wish.gobo);
        if (!done) cannot.push_back("gobo");
    }
    if (wish.gobo_degrees) {
        bool done = false;
        for (const Handle& handle : handles_of(mode, "Gobo1Pos")) {
            // The same way up lies a turn further where the range does not hold the angle asked for.
            const double low = std::min(handle.function->physical_from, handle.function->physical_to), high = std::max(handle.function->physical_from, handle.function->physical_to);
            double degrees = *wish.gobo_degrees;
            while (degrees < low - 1e-6 && degrees + 360.0 <= high + 1e-6) degrees += 360.0;
            while (degrees > high + 1e-6 && degrees - 360.0 >= low - 1e-6) degrees -= 360.0;
            set_physical(mode, frame, handle, degrees);
            done = true;
        }
        if (!done) cannot.push_back("goboturn");
    }
    if (wish.prism) {
        // Which level brings which prism in is asked of the fixture itself: files say it in more than one way.
        bool done = false;
        std::vector<ChannelValue> values;
        FixtureState state;
        std::vector<const WheelSlot*> found;
        for (const Handle& handle : handles_of(mode, "Prism1")) {
            std::vector<uint32_t> places;
            for (const ChannelSet& set : handle.function->channel_sets) {
                if (set.dmx_to >= set.dmx_from) places.push_back(set.dmx_from + (set.dmx_to - set.dmx_from) / 2);
            }
            if (places.empty()) places = {handle.function->dmx_from, handle.function->dmx_to};
            for (const uint32_t place : places) {
                if (done) break;
                std::vector<uint8_t> tried = frame;
                wake(mode, tried, handle);
                write(tried, *handle.instance, place);
                mode.evaluate(tried.data(), tried.size(), values);
                model.resolve(values, state);
                const WheelSlot* in = nullptr;
                for (const BeamState& beam : state.beams) in = in ? in : beam.prisms[0].slot;
                if (in && std::find(found.begin(), found.end(), in) == found.end()) found.push_back(in);
                done = *wish.prism <= 0 ? in == nullptr : in && static_cast<int>(found.size()) == *wish.prism;
                if (done) frame = tried;
            }
        }
        if (!done && *wish.prism > 0) cannot.push_back("prism");
    }
    if (wish.pan && !simply("Pan", *wish.pan)) cannot.push_back("pan");
    if (wish.tilt && !simply("Tilt", *wish.tilt)) cannot.push_back("tilt");
    if (wish.aim && !set_aim(model, frame, *wish.aim, options)) cannot.push_back("aim");
    return cannot;
}

}  // namespace viz
