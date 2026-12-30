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

// Turns a head until its light passes through a place. Seen from outside, whatever its axes and the show's
// corrections are: how far off it points is measured and brought down.
bool set_aim(const FixtureModel& model, std::vector<uint8_t>& frame, const std::array<double, 3>& target, const LookOptions& options) {
    const ModeEvaluator& mode = model.evaluator();
    const std::vector<Handle> pans = handles_of(mode, "Pan"), tilts = handles_of(mode, "Tilt");
    if (pans.empty() && tilts.empty()) return false;
    std::vector<uint8_t> lit = frame;
    model.set_dimmers(lit, 1.0);
    // The parts of the head's own light: where it leaves and which way, as the first of its beams has it.
    const std::vector<int> moving = moving_parts(model);
    const std::vector<GeometryInstance>& tree = model.geometry();
    int beam = -1;
    for (size_t i = 0; i < tree.size() && beam < 0; ++i) {
        if (tree[i].geometry->type == GeometryType::Beam || tree[i].geometry->type == GeometryType::Laser) beam = static_cast<int>(i);
    }
    if (beam < 0) return false;
    // From the last part that moves down to the beam nothing turns: that much is the same whatever the head does.
    Matrix4 rest = tree[static_cast<size_t>(beam)].local;
    int above = tree[static_cast<size_t>(beam)].parent;
    size_t part = moving.size();
    while (above >= 0) {
        const auto found = std::find(moving.begin(), moving.end(), above);
        if (found != moving.end()) {
            part = static_cast<size_t>(found - moving.begin());
            break;
        }
        rest = multiply(tree[static_cast<size_t>(above)].local, rest);
        above = tree[static_cast<size_t>(above)].parent;
    }
    if (part == moving.size()) return false;    // its beam hangs on nothing that moves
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
        const FixtureLook look = fixture_look(model, moving, lit.data(), lit.size(), options);
        const Matrix4 at = multiply(look.parts[part], rest);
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

}  // namespace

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
