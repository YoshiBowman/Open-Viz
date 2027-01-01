#include "vizcore/fixture_state.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <iterator>
#include <string>
#include <string_view>
#include <unordered_map>

#include "text.h"

namespace viz {

namespace {

double clamp01(double value) { return value < 0.0 ? 0.0 : (value > 1.0 ? 1.0 : value); }

double largest(const ColorRGB& c) { return std::max(c.r, std::max(c.g, c.b)); }

// Scales a colour so its largest component is 1. Returns that component (0 for black).
double normalise(ColorRGB& c) {
    c.r = std::max(c.r, 0.0);
    c.g = std::max(c.g, 0.0);
    c.b = std::max(c.b, 0.0);
    const double peak = largest(c);
    if (peak > 0.0) {
        c.r /= peak;
        c.g /= peak;
        c.b /= peak;
    }
    return peak;
}

bool starts_with(std::string_view text, std::string_view prefix) {
    return text.size() >= prefix.size() && text.compare(0, prefix.size(), prefix) == 0;
}

// True if `text` is `prefix`, one or more digits, then anything; `rest` gets the "anything" and
// `number` what the digits say.
// Whether a name says a shutter is open (1) or closed (-1); 0 when it says neither, or both ("Close/Open").
int open_or_closed(std::string_view name) {
    std::string lower(name);
    for (char& ch : lower) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    const bool open = lower.find("open") != std::string::npos;
    const bool closed = lower.find("close") != std::string::npos || lower.find("blackout") != std::string::npos;
    return open == closed ? 0 : open ? 1 : -1;
}

bool numbered(std::string_view text, std::string_view prefix, int& number, std::string_view& rest) {
    if (!starts_with(text, prefix)) return false;
    size_t i = prefix.size();
    const size_t first_digit = i;
    int value = 0;
    while (i < text.size() && text[i] >= '0' && text[i] <= '9') {
        if (value < 100000) value = value * 10 + (text[i] - '0');
        ++i;
    }
    if (i == first_digit) return false;
    number = value;
    rest = text.substr(i);
    return true;
}

bool numbered(std::string_view text, std::string_view prefix, std::string_view& rest) {
    int number = 0;
    return numbered(text, prefix, number, rest);
}

// The physical value a function's default DMX value stands for, by its plain linear mapping.
double physical_at_default(const ChannelFunction& function) {
    if (function.dmx_to <= function.dmx_from) return function.physical_from;
    const double along = (static_cast<double>(function.default_value) - static_cast<double>(function.dmx_from)) /
                         (static_cast<double>(function.dmx_to) - static_cast<double>(function.dmx_from));
    return function.physical_from + clamp01(along) * (function.physical_to - function.physical_from);
}

bool open_by_name(const WheelSlot& slot) {
    static const char open[] = "open";
    if (slot.name.size() < 4) return slot.name.empty();
    for (size_t i = 0; i < 4; ++i) {
        const char c = slot.name[i];
        if ((c >= 'A' && c <= 'Z' ? static_cast<char>(c - 'A' + 'a') : c) != open[i]) return false;
    }
    return true;
}

// What an additive emitter looks like when the file does not link one: by the attribute's suffix.
ColorRGB default_emitter(std::string_view suffix) {
    struct Named {
        const char* suffix;
        ColorRGB color;
    };
    static const Named table[] = {
        {"R", {1.0, 0.0, 0.0}},   {"G", {0.0, 1.0, 0.0}},   {"B", {0.0, 0.0, 1.0}},   {"W", {1.0, 1.0, 1.0}},
        {"WW", {1.0, 0.72, 0.42}}, {"CW", {0.78, 0.88, 1.0}}, {"A", {1.0, 0.5, 0.0}},   {"UV", {0.25, 0.0, 0.6}},
        {"C", {0.0, 1.0, 1.0}},   {"M", {1.0, 0.0, 1.0}},   {"Y", {1.0, 1.0, 0.0}},   {"RY", {1.0, 0.35, 0.0}},
        {"GY", {0.55, 1.0, 0.0}}, {"GC", {0.0, 1.0, 0.5}},  {"BC", {0.0, 0.5, 1.0}},  {"BM", {0.35, 0.0, 1.0}},
        {"RM", {1.0, 0.0, 0.5}},
    };
    for (const Named& entry : table) {
        if (suffix == entry.suffix) return entry.color;
    }
    return ColorRGB();
}

double srgb_to_linear(double encoded) {
    return encoded <= 0.04045 ? encoded / 12.92 : std::pow((encoded + 0.055) / 1.055, 2.4);
}

}  // namespace

ColorRGB to_linear_srgb(const ColorCIE& color) {
    ColorRGB result{0.0, 0.0, 0.0};
    if (color.y <= 0.0) return result;
    const double Y = color.Y / 100.0;
    const double X = color.x * Y / color.y;
    const double Z = (1.0 - color.x - color.y) * Y / color.y;
    result.r = 3.2404542 * X - 1.5371385 * Y - 0.4985314 * Z;
    result.g = -0.9692660 * X + 1.8760108 * Y + 0.0415560 * Z;
    result.b = 0.0556434 * X - 0.2040259 * Y + 1.0572252 * Z;
    return result;
}

ColorRGB color_temperature_rgb(double kelvin) {
    // Tanner Helland's fit to the black-body locus, in gamma-encoded sRGB.
    const double t = std::min(std::max(kelvin, 1000.0), 40000.0) / 100.0;
    double r = t <= 66.0 ? 255.0 : 329.698727446 * std::pow(t - 60.0, -0.1332047592);
    double g = t <= 66.0 ? 99.4708025861 * std::log(t) - 161.1195681661 : 288.1221695283 * std::pow(t - 60.0, -0.0755148492);
    double b = t >= 66.0 ? 255.0 : (t <= 19.0 ? 0.0 : 138.5177312231 * std::log(t - 10.0) - 305.0447927307);
    ColorRGB result;
    result.r = srgb_to_linear(clamp01(r / 255.0));
    result.g = srgb_to_linear(clamp01(g / 255.0));
    result.b = srgb_to_linear(clamp01(b / 255.0));
    normalise(result);
    return result;
}

FixtureModel::FixtureModel(const FixtureType& fixture, size_t mode_index)
    : evaluator_(fixture, mode_index) {
    if (!evaluator_.valid()) return;
    const DmxMode& mode = evaluator_.mode();

    // Functions that are the same control wherever they appear share a slot, so that only the
    // one nearest a beam is used.
    std::vector<std::string> slot_names;
    auto slot_for = [&slot_names](std::string_view name) {
        for (size_t i = 0; i < slot_names.size(); ++i) {
            if (slot_names[i] == name) return static_cast<int>(i);
        }
        slot_names.emplace_back(name);
        return static_cast<int>(slot_names.size() - 1);
    };

    channels_.resize(mode.channels.size());
    for (size_t c = 0; c < mode.channels.size(); ++c) {
        const DmxChannel& channel = mode.channels[c];
        ChannelInfo& info = channels_[c];
        info.is_virtual = channel.offsets.empty();
        for (const LogicalChannel& logical : channel.logical_channels) {
            info.first_function.push_back(info.functions.size());
            for (const ChannelFunction& function : logical.functions) {
                FunctionInfo entry;
                const std::string_view attribute = function.attribute;
                std::string_view rest;
                int number = 0;
                if (attribute == "Pan") {
                    entry.kind = Kind::Pan;
                } else if (attribute == "Tilt") {
                    entry.kind = Kind::Tilt;
                } else if (attribute.size() == 5 && (attribute.substr(0, 4) == "XYZ_" || attribute.substr(0, 4) == "Rot_") &&
                           attribute[4] >= 'X' && attribute[4] <= 'Z') {
                    entry.kind = attribute[0] == 'X' ? Kind::Slide : Kind::Turn;
                    entry.component = attribute[4] - 'X';
                } else if (attribute == "Dimmer") {
                    entry.kind = Kind::Dimmer;
                } else if ((numbered(attribute, "Fog", number, rest) && rest.empty()) || (numbered(attribute, "Haze", number, rest) && rest.empty()) ||
                           attribute == "Fog" || attribute == "Haze") {
                    // "Fog", "Haze", and numbered as GDTF numbers them ("Haze1": MDG's ATMe has its output level so).
                    entry.kind = Kind::Fog;
                    entry.on_off = !function.channel_sets.empty();
                    for (const ChannelSet& set : function.channel_sets) {
                        const bool fixed = set.physical_from && set.physical_to && *set.physical_from == *set.physical_to &&
                                           (*set.physical_from == 0.0 || *set.physical_from == 1.0);
                        entry.on_off = entry.on_off && fixed;
                    }
                    if (!info.is_virtual) has_fog_ = true;
                } else if (attribute == "Zoom") {
                    entry.kind = Kind::Zoom;
                    entry.slot = slot_for("Zoom");
                } else if (numbered(attribute, "Shutter", rest)) {
                    if (rest.empty()) {
                        entry.kind = Kind::Shutter;
                    } else if (starts_with(rest, "Strobe")) {
                        entry.kind = Kind::Strobe;
                        entry.slot = slot_for("Strobe");
                        const std::string_view how = rest.substr(6);
                        entry.shape = how == "Pulse" ? StrobeShape::Pulse
                                    : how == "PulseClose" ? StrobeShape::RampDown
                                    : how == "PulseOpen" ? StrobeShape::RampUp
                                    : how == "Random" ? StrobeShape::Random
                                    : how == "RandomPulse" ? StrobeShape::RandomPulse
                                    : how == "RandomPulseClose" ? StrobeShape::RandomRampDown
                                    : how == "RandomPulseOpen" ? StrobeShape::RandomRampUp
                                    : StrobeShape::Square;
                    }
                } else if (starts_with(attribute, "ColorAdd_")) {
                    entry.kind = Kind::Additive;
                    entry.slot = slot_for(attribute);
                    entry.color = default_emitter(attribute.substr(9));
                    const Emitter* emitter = function.emitter.empty() ? nullptr : fixture.find_emitter(function.emitter);
                    if (emitter && emitter->color) {
                        // Only the hue is taken: emitter luminances in real files are not on a
                        // common scale, and all emitters at full is expected to read as white.
                        ColorRGB measured = to_linear_srgb(*emitter->color);
                        if (normalise(measured) > 0.0) entry.color = measured;
                    }
                } else if (attribute == "ColorRGB_Red" || attribute == "ColorRGB_Green" || attribute == "ColorRGB_Blue") {
                    entry.kind = Kind::DirectRgb;
                    entry.component = attribute == "ColorRGB_Red" ? 0 : (attribute == "ColorRGB_Green" ? 1 : 2);
                    entry.slot = slot_for(attribute);
                } else if (attribute == "ColorSub_C" || attribute == "ColorSub_M" || attribute == "ColorSub_Y") {
                    entry.kind = Kind::Subtractive;
                    entry.component = attribute == "ColorSub_C" ? 0 : (attribute == "ColorSub_M" ? 1 : 2);
                    entry.slot = slot_for(attribute);
                    // What the flag lets through when fully in: ideally everything but its own
                    // third of the spectrum; really, whatever the manufacturer measured.
                    entry.color = ColorRGB{entry.component == 0 ? 0.0 : 1.0, entry.component == 1 ? 0.0 : 1.0, entry.component == 2 ? 0.0 : 1.0};
                    const Filter* glass = function.filter.empty() ? nullptr : fixture.find_filter(function.filter);
                    if (glass && glass->color) {
                        ColorRGB measured = to_linear_srgb(*glass->color);
                        measured = ColorRGB{clamp01(measured.r), clamp01(measured.g), clamp01(measured.b)};
                        if (normalise(measured) > 0.0) entry.color = measured;
                    }
                } else if (numbered(attribute, "Color", rest) &&
                           (rest.empty() || rest == "WheelSpin" || rest == "WheelIndex" || rest == "WheelRandom" || rest == "WheelAudio")) {
                    // One wheel, several ways of driving it; whichever the channel is doing counts. At random or
                    // to sound it jumps from slot to slot; with no sound to hear, sound is taken as a steady two
                    // changes a second.
                    entry.kind = rest.empty() ? Kind::Wheel : rest == "WheelSpin" ? Kind::WheelSpin : rest == "WheelIndex" ? Kind::WheelIndex : Kind::WheelRandom;
                    if (rest == "WheelAudio") entry.reference = 2.0;
                    entry.slot = slot_for(attribute.substr(0, attribute.size() - rest.size()));
                    entry.wheel = function.wheel.empty() ? nullptr : fixture.find_wheel(function.wheel);
                } else if (attribute == "CTO" || attribute == "CTC" || attribute == "CTB") {
                    entry.kind = Kind::Temperature;
                    entry.slot = slot_for(attribute);
                } else if ((numbered(attribute, "Gobo", number, rest) && number >= 1 && number <= 2) ||
                           (numbered(attribute, "AnimationWheel", number, rest) && number == 1)) {
                    struct Named {
                        const char* suffix;
                        Role role;
                    };
                    static const Named roles[] = {{"", Select},          {"SelectSpin", SelectSpin}, {"SelectShake", SelectShake},
                                                  {"SelectEffects", Select}, {"WheelSpin", WheelTurn},   {"WheelIndex", WheelHold},
                                                  {"WheelShake", WheelShake}, {"Pos", Pos},               {"PosRotate", PosRotate},
                                                  {"PosShake", PosShake},     {"WheelRandom", WheelRandomly}, {"WheelAudio", WheelRandomly}};
                    for (const Named& named : roles) {
                        if (rest != named.suffix) continue;
                        entry.kind = Kind::Gate;
                        entry.component = named.role;
                        entry.index = attribute[0] == 'A' ? kGateLayers - 1 : number - 1;
                        // Choosing the slot is one control; turning it in its holder, usually on a channel of its own, another.
                        std::string control(attribute.substr(0, attribute.size() - rest.size()));
                        if (named.role == Pos || named.role == PosRotate || named.role == PosShake) control += "Pos";
                        entry.slot = slot_for(control);
                        entry.wheel = function.wheel.empty() ? nullptr : fixture.find_wheel(function.wheel);
                        if (rest == "WheelAudio") entry.reference = 2.0;
                        break;
                    }
                } else if (numbered(attribute, "Prism", number, rest) && number >= 1 && number <= kPrisms &&
                           (rest.empty() || rest == "SelectSpin" || rest == "Pos" || rest == "PosRotate")) {
                    entry.kind = Kind::Prism;
                    entry.component = rest.empty() ? Select : rest == "SelectSpin" ? SelectSpin : rest == "Pos" ? Pos : PosRotate;
                    entry.index = number - 1;
                    std::string control(attribute.substr(0, attribute.size() - rest.size()));
                    if (entry.component == Pos || entry.component == PosRotate) control += "Pos";
                    entry.slot = slot_for(control);
                    entry.wheel = function.wheel.empty() ? nullptr : fixture.find_wheel(function.wheel);
                } else if (attribute == "Iris") {
                    entry.kind = Kind::Iris;
                    entry.slot = slot_for("Iris");
                } else if (starts_with(attribute, "Iris")) {
                    const std::string_view how = attribute.substr(4);
                    entry.shape = how == "Strobe" ? StrobeShape::Square
                                : how == "StrobeRandom" ? StrobeShape::Random
                                : how == "PulseClose" ? StrobeShape::RampDown
                                : how == "PulseOpen" ? StrobeShape::RampUp
                                : how == "RandomPulseClose" ? StrobeShape::RandomRampDown
                                : how == "RandomPulseOpen" ? StrobeShape::RandomRampUp
                                : StrobeShape::Pulse;
                    if (entry.shape != StrobeShape::Pulse) {    // Pulse stands for "none of these" here
                        entry.kind = Kind::IrisPulse;
                        entry.slot = slot_for("Iris");
                    }
                } else if (numbered(attribute, "Frost", number, rest) && rest.empty()) {
                    entry.kind = Kind::Frost;
                    entry.slot = slot_for(attribute);
                } else if (numbered(attribute, "Frost", number, rest) && (rest == "PulseOpen" || rest == "PulseClose" || rest == "Ramp")) {
                    // The frost going in and out: fading in and snapping out (opening pulse, a ramp) or the other way.
                    entry.kind = Kind::FrostPulse;
                    entry.slot = slot_for(attribute);    // a control of its own: it pulses whatever frost is in
                    entry.shape = rest == "PulseClose" ? StrobeShape::RampDown : StrobeShape::RampUp;
                } else if (numbered(attribute, "Focus", number, rest) && rest.empty()) {
                    entry.kind = Kind::Focus;
                    entry.slot = slot_for(attribute);
                    entry.reference = physical_at_default(function);
                } else if ((numbered(attribute, "Blade", number, rest) || numbered(attribute, "BladeSoft", number, rest)) && number >= 1 &&
                           number <= 4 && (rest == "A" || rest == "B" || rest == "Rot")) {
                    entry.kind = Kind::Blade;
                    entry.component = rest == "A" ? 0 : rest == "B" ? 1 : 2;
                    entry.index = number - 1;
                    entry.slot = slot_for(attribute);
                } else if (attribute == "ShaperRot") {
                    entry.kind = Kind::ShaperRot;
                    entry.slot = slot_for(attribute);
                } else if (starts_with(attribute, "Laser")) {
                    static const char* const controls[] = {"Width", "Height", "PosX", "PosY", "Beams", "Speed", "ColorEffect", "Draw"};
                    for (int control = 0; control < 8; ++control) {
                        if (attribute.substr(5) != controls[control]) continue;
                        entry.kind = Kind::Laser;
                        entry.component = control;
                        entry.slot = slot_for(attribute);
                    }
                }
                info.functions.push_back(entry);
            }
        }
    }
    slot_count_ = static_cast<int>(slot_names.size());

    // A pulsing iris closes as far as the fixture's plain iris control goes.
    double closed = 1.0;
    bool has_iris = false;
    for (size_t c = 0; c < mode.channels.size(); ++c) {
        size_t f = 0;
        for (const LogicalChannel& logical : mode.channels[c].logical_channels) {
            for (const ChannelFunction& function : logical.functions) {
                if (channels_[c].functions[f++].kind != Kind::Iris) continue;
                has_iris = true;
                closed = std::min(closed, std::min(function.physical_from, function.physical_to));
            }
        }
    }
    closed = has_iris ? clamp01(closed) : 0.15;
    for (ChannelInfo& info : channels_) {
        for (FunctionInfo& function : info.functions) {
            if (function.kind == Kind::IrisPulse) function.reference = closed;
        }
    }

    const std::vector<ChannelInstance>& instances = evaluator_.channels();
    const std::vector<GeometryInstance>& tree = evaluator_.geometry();

    for (size_t i = 0; i < instances.size(); ++i) {
        if (instances[i].geometry_index < 0) continue;
        for (const FunctionInfo& function : channels_[static_cast<size_t>(instances[i].channel)].functions) {
            AxisBinding binding;
            if (!moves(function, binding.motion, binding.axis)) continue;
            binding.geometry = instances[i].geometry_index;
            binding.channel_instance = static_cast<int>(i);
            axes_.push_back(binding);
            break;
        }
    }

    for (size_t g = 0; g < tree.size(); ++g) {
        if (!tree[g].geometry->beam) continue;
        BeamBinding binding;
        binding.geometry = static_cast<int>(g);
        binding.properties = &*tree[g].geometry->beam;
        for (int node = static_cast<int>(g); node >= 0; node = tree[static_cast<size_t>(node)].parent) {
            for (size_t i = 0; i < instances.size(); ++i) {
                if (instances[i].geometry_index == node) binding.channel_instances.push_back(static_cast<int>(i));
            }
        }
        beams_.push_back(std::move(binding));
    }
    find_clusters();
    find_pixel_rows();
    find_pixel_switches();
    find_lumens();
}

void FixtureModel::find_lumens() {
    const std::vector<GeometryInstance>& tree = evaluator_.geometry();
    lumens_.assign(tree.size(), 0.0);
    std::unordered_map<const Geometry*, int> uses;
    for (const BeamBinding& beam : beams_) ++uses[tree[static_cast<size_t>(beam.geometry)].geometry];
    std::vector<uint8_t> frame = evaluator_.default_frame();
    set_full(frame);
    std::vector<ChannelValue> values;
    evaluator_.evaluate(frame.data(), frame.size(), values);
    FixtureState state;
    resolve(values, state);
    // Dark even so (patched on a second break, say): then all that its file states.
    const bool dark = std::none_of(state.beams.begin(), state.beams.end(), [](const BeamState& beam) { return beam.intensity > 0.0; });
    // Light that leaves: a cell that only glows counts where the fixture has nothing else.
    const auto total = [&](bool shared) {
        double thrown = 0.0, glow = 0.0;
        for (const BeamState& beam : state.beams) {
            const Geometry& geometry = *tree[static_cast<size_t>(beam.geometry)].geometry;
            if (geometry.laser) continue;
            const int count = uses[&geometry];
            const double flux = std::max(0.0, geometry.beam->luminous_flux) * (dark ? 1.0 : beam.intensity) / (shared && count >= 4 ? count : 1);
            (geometry.beam->beam_type == BeamType::None ? glow : thrown) += std::isfinite(flux) ? flux : 0.0;
        }
        return thrown > 0.0 ? thrown : glow;
    };
    stated_lumens_ = total(false);
    const bool shared = stated_lumens_ > kMostLumens;
    full_lumens_ = shared ? total(true) : stated_lumens_;
    for (const BeamBinding& beam : beams_) {
        const Geometry& geometry = *tree[static_cast<size_t>(beam.geometry)].geometry;
        const int count = uses[&geometry];
        lumens_[static_cast<size_t>(beam.geometry)] = geometry.beam->luminous_flux / (shared && count >= 4 && !geometry.laser ? count : 1);
    }
}

double FixtureModel::lumens(int geometry, const BeamSetup& beams) const {
    if (geometry < 0 || static_cast<size_t>(geometry) >= lumens_.size()) return 0.0;
    const double own = lumens_[static_cast<size_t>(geometry)];
    return beams.lumens > 0.0 && full_lumens_ > 0.0 && !evaluator_.geometry()[static_cast<size_t>(geometry)].geometry->laser ? own * beams.lumens / full_lumens_ : own;
}

std::vector<Matrix4> FixtureModel::rest_places() const {
    const std::vector<GeometryInstance>& tree = evaluator_.geometry();
    std::vector<Matrix4> placed(tree.size());
    for (size_t i = 0; i < tree.size(); ++i) {
        const int parent = tree[i].parent;
        placed[i] = parent >= 0 ? multiply(placed[static_cast<size_t>(parent)], tree[i].local) : tree[i].local;
    }
    return placed;
}

void FixtureModel::find_clusters() {
    cluster_of_.assign(beams_.size(), -1);
    clusters_.clear();
    if (beams_.size() < 2) return;
    const std::vector<GeometryInstance>& tree = evaluator_.geometry();

    // Where every part is at rest in the fixture's own frame, and the nearest part at or above
    // it that an axis moves: beams that share that one move as one.
    const std::vector<Matrix4> placed = rest_places();
    std::vector<int> mover(tree.size(), -1);
    std::vector<char> moved(tree.size(), 0);
    for (const AxisBinding& axis : axes_) {
        if (axis.geometry >= 0 && static_cast<size_t>(axis.geometry) < tree.size()) moved[static_cast<size_t>(axis.geometry)] = 1;
    }
    for (size_t i = 0; i < tree.size(); ++i) {
        const int parent = tree[i].parent;
        mover[i] = moved[i] ? static_cast<int>(i) : (parent >= 0 ? mover[static_cast<size_t>(parent)] : -1);
    }

    struct Lens {
        bool fit = false;       // may be clustered at all
        bool wide = false;      // its light is a glow rather than a shaft
        double at[3] = {0, 0, 0};
        double along[3] = {0, 0, -1};
        double radius = 0.01;
        double field = 25.0;
        int mover = -1;
        BeamType type = BeamType::Wash;
    };
    std::vector<Lens> lenses(beams_.size());
    for (size_t b = 0; b < beams_.size(); ++b) {
        const BeamBinding& binding = beams_[b];
        const size_t g = static_cast<size_t>(binding.geometry);
        Lens& lens = lenses[b];
        lens.type = binding.properties->beam_type;
        lens.field = std::max(binding.properties->field_angle, binding.properties->beam_angle);
        lens.wide = lens.field >= 100.0;
        lens.radius = std::max(binding.properties->beam_radius, 0.005);
        lens.mover = mover[g];
        double length = 0.0;
        for (int k = 0; k < 3; ++k) {
            lens.at[k] = placed[g].m[k][3];
            lens.along[k] = -placed[g].m[k][2];    // a beam shines along its own -Z
            length += lens.along[k] * lens.along[k];
        }
        length = std::sqrt(length);
        if (length > 1e-9) {
            for (double& part : lens.along) part /= length;
        }
        // Not a beam that is only a glowing surface, not one that moves by itself, and not one whose path has anything in it.
        bool shaped = false;
        for (int instance : binding.channel_instances) {
            const ChannelInfo& info = channels_[static_cast<size_t>(evaluator_.channels()[static_cast<size_t>(instance)].channel)];
            for (const FunctionInfo& function : info.functions) {
                shaped = shaped || function.kind == Kind::Gate || function.kind == Kind::Prism || function.kind == Kind::Iris ||
                         function.kind == Kind::IrisPulse || function.kind == Kind::Blade || function.kind == Kind::ShaperRot;
            }
        }
        lens.fit = length > 1e-9 && !shaped && lens.type != BeamType::None && lens.type != BeamType::Glow && lens.mover != binding.geometry;
    }

    // Lenses that belong together: side by side for shafts, anywhere near for glows.
    std::vector<int> group(beams_.size());
    for (size_t b = 0; b < group.size(); ++b) group[b] = static_cast<int>(b);
    auto root = [&group](int b) {
        while (group[static_cast<size_t>(b)] != b) b = group[static_cast<size_t>(b)] = group[static_cast<size_t>(group[static_cast<size_t>(b)])];
        return b;
    };
    for (size_t a = 0; a < lenses.size(); ++a) {
        if (!lenses[a].fit) continue;
        for (size_t b = a + 1; b < lenses.size(); ++b) {
            const Lens& one = lenses[a];
            const Lens& other = lenses[b];
            if (!other.fit || one.mover != other.mover || one.type != other.type || one.wide != other.wide || std::fabs(one.field - other.field) > 5.0) continue;
            double dot = 0.0, across2 = 0.0, axial = 0.0;
            for (int k = 0; k < 3; ++k) {
                dot += one.along[k] * other.along[k];
                axial += (other.at[k] - one.at[k]) * one.along[k];
            }
            for (int k = 0; k < 3; ++k) {
                const double across = (other.at[k] - one.at[k]) - axial * one.along[k];
                across2 += across * across;
            }
            if (dot < 0.9995) continue;
            const double reach = one.wide ? 0.7 : 1.6 * (one.radius + other.radius);
            if (std::fabs(axial) > (one.wide ? 0.1 : 0.03) || across2 > reach * reach) continue;
            group[static_cast<size_t>(root(static_cast<int>(b)))] = root(static_cast<int>(a));
        }
    }

    // A group is a cluster if it is compact; a glow's group that is too big is cut into lengths.
    std::vector<std::vector<int>> groups(beams_.size());
    for (size_t b = 0; b < lenses.size(); ++b) {
        if (lenses[b].fit) groups[static_cast<size_t>(root(static_cast<int>(b)))].push_back(static_cast<int>(b));
    }
    auto close_cluster = [&](const std::vector<int>& members, bool must_be_round) {
        if (members.size() < 2) return;
        double middle[3] = {0, 0, 0};
        for (int member : members) {
            for (int k = 0; k < 3; ++k) middle[k] += lenses[static_cast<size_t>(member)].at[k] / static_cast<double>(members.size());
        }
        BeamCluster cluster;
        double nearest = 1e30, lens_area = 0.0;
        for (int member : members) {
            const Lens& lens = lenses[static_cast<size_t>(member)];
            double distance = 0.0;
            for (int k = 0; k < 3; ++k) distance += (lens.at[k] - middle[k]) * (lens.at[k] - middle[k]);
            distance = std::sqrt(distance);
            cluster.radius = std::max(cluster.radius, distance + lens.radius);
            lens_area += lens.radius * lens.radius;
            if (distance < nearest) {
                nearest = distance;
                cluster.leader = member;
            }
        }
        // Round enough: the lenses fill a fair share of the circle that holds them. Three in a row do; a batten's twenty do not.
        if (must_be_round && (cluster.radius > 0.35 || lens_area < 0.3 * cluster.radius * cluster.radius)) return;
        cluster.members = members;
        for (int member : members) cluster_of_[static_cast<size_t>(member)] = static_cast<int>(clusters_.size());
        clusters_.push_back(std::move(cluster));
    };
    for (const std::vector<int>& members : groups) {
        if (members.size() < 2) continue;
        if (!lenses[static_cast<size_t>(members[0])].wide) {
            close_cluster(members, true);
            continue;
        }
        // The longest way across the group, along one of the fixture's own axes: cut there into equal lengths of at most half a metre.
        double low[3] = {1e30, 1e30, 1e30}, high[3] = {-1e30, -1e30, -1e30};
        for (int member : members) {
            for (int k = 0; k < 3; ++k) {
                low[k] = std::min(low[k], lenses[static_cast<size_t>(member)].at[k]);
                high[k] = std::max(high[k], lenses[static_cast<size_t>(member)].at[k]);
            }
        }
        int longest = 0;
        for (int k = 1; k < 3; ++k) {
            if (high[k] - low[k] > high[longest] - low[longest]) longest = k;
        }
        const double extent = high[longest] - low[longest];
        const int pieces = extent > 0.7 ? static_cast<int>(std::ceil(extent / 0.5)) : 1;
        std::vector<std::vector<int>> cut(static_cast<size_t>(pieces));
        for (int member : members) {
            int piece = pieces > 1 ? static_cast<int>((lenses[static_cast<size_t>(member)].at[longest] - low[longest]) / extent * pieces) : 0;
            cut[static_cast<size_t>(std::min(std::max(piece, 0), pieces - 1))].push_back(member);
        }
        for (const std::vector<int>& piece : cut) close_cluster(piece, false);
    }
}

namespace {

// The words of a name, in lower case, with numbers apart: "Plate_Pixel_Group" is plate, pixel,
// group; "PlatePixel12" is plate, pixel, 12.
std::vector<std::string> name_words(std::string_view name) {
    std::vector<std::string> words;
    std::string word;
    char before = 0;
    for (char c : name) {
        const bool digit = c >= '0' && c <= '9';
        const bool upper = c >= 'A' && c <= 'Z';
        const bool letter = upper || (c >= 'a' && c <= 'z');
        const bool starts = !word.empty() && (!(digit || letter) || digit != (word.back() >= '0' && word.back() <= '9') ||
                                              (upper && before >= 'a' && before <= 'z'));
        if (starts) {
            words.push_back(word);
            word.clear();
        }
        if (digit || letter) word += upper ? static_cast<char>(c - 'A' + 'a') : c;
        before = c;
    }
    if (!word.empty()) words.push_back(word);
    return words;
}

bool all_digits(const std::string& word) {
    return !word.empty() && std::all_of(word.begin(), word.end(), [](char c) { return c >= '0' && c <= '9'; });
}

// What a repeated part is called without the words every such part has: "Plate_Pixel_Group" is a
// Plate, "68ch_Pixel_Beam_ 3" a Beam, "Cell" or "Pixel 12" a Pixel.
std::string kind_name(std::string_view part) {
    static const char* const plain[] = {"pixel", "pixels", "px", "group", "groups", "grp", "cell", "cells", "led", "leds", "zone", "zones",
                                        "segment", "segments", "seg", "element", "elements", "emitter", "emitters", "section", "sections",
                                        "ch", "mode", "geometry", "ref", "reference"};
    std::string kind;
    for (const std::string& word : name_words(part)) {
        if (all_digits(word) || std::any_of(std::begin(plain), std::end(plain), [&word](const char* p) { return word == p; })) continue;
        if (!kind.empty()) kind += ' ';
        kind += static_cast<char>(word[0] >= 'a' && word[0] <= 'z' ? word[0] - 'a' + 'A' : word[0]);
        kind += word.substr(1);
    }
    return kind.empty() ? std::string("Pixel") : kind;
}

}  // namespace

void FixtureModel::find_pixel_rows() {
    pixel_rows_.clear();
    if (beams_.size() < 2) return;
    const std::vector<GeometryInstance>& tree = evaluator_.geometry();
    const std::vector<Matrix4> placed = rest_places();

    // Cells of one kind: the same part repeated.
    struct Group {
        std::string key;
        std::string part;
        std::vector<int> beams;
    };
    std::vector<Group> groups;
    for (size_t b = 0; b < beams_.size(); ++b) {
        const GeometryInstance& cell = tree[static_cast<size_t>(beams_[b].geometry)];
        std::string key, part;
        if (!cell.references.empty()) {
            part = cell.references.back()->reference;
            key = "ref:" + part + "/" + cell.geometry->name;
        } else {
            const BeamProperties& beam = *beams_[b].properties;
            char shape[64];
            std::snprintf(shape, sizeof(shape), "|%d|%.1f|%.1f|%.3f", static_cast<int>(beam.beam_type), beam.beam_angle, beam.field_angle, beam.beam_radius);
            part = cell.geometry->name;
            key = "model:" + cell.geometry->model + shape;
        }
        auto found = std::find_if(groups.begin(), groups.end(), [&key](const Group& group) { return group.key == key; });
        if (found == groups.end()) {
            groups.push_back(Group{key, part, {}});
            found = groups.end() - 1;
        }
        found->beams.push_back(static_cast<int>(b));
    }

    std::vector<std::string> kinds;
    for (const Group& group : groups) {
        const size_t n = group.beams.size();
        if (n < 2) continue;
        std::vector<std::array<double, 3>> at(n);
        double along[3] = {0, 0, 0};
        for (size_t i = 0; i < n; ++i) {
            const Matrix4& m = placed[static_cast<size_t>(beams_[static_cast<size_t>(group.beams[i])].geometry)];
            for (int k = 0; k < 3; ++k) {
                at[i][static_cast<size_t>(k)] = m.m[k][3];
                along[k] -= m.m[k][2];    // a beam shines along its own -Z
            }
        }
        auto normalised = [](double v[3]) {
            const double length = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
            if (length < 1e-9) return false;
            for (int k = 0; k < 3; ++k) v[k] /= length;
            return true;
        };
        if (!normalised(along)) along[2] = -1.0;
        // Two directions across the face: the fixture's X as far as it lies in the face, and the one square to both.
        double across[3] = {1, 0, 0};
        for (int attempt = 0; attempt < 2; ++attempt) {
            const double share = across[0] * along[0] + across[1] * along[1] + across[2] * along[2];
            for (int k = 0; k < 3; ++k) across[k] -= share * along[k];
            if (normalised(across)) break;
            across[0] = 0.0, across[1] = 1.0, across[2] = 0.0;
        }
        const double up[3] = {along[1] * across[2] - along[2] * across[1], along[2] * across[0] - along[0] * across[2],
                              along[0] * across[1] - along[1] * across[0]};
        std::vector<double> x(n), y(n);
        for (size_t i = 0; i < n; ++i) {
            x[i] = at[i][0] * across[0] + at[i][1] * across[1] + at[i][2] * across[2];
            y[i] = at[i][0] * up[0] + at[i][1] * up[1] + at[i][2] * up[2];
        }
        double spacing = 1e30;
        for (size_t i = 0; i < n; ++i) {
            for (size_t j = i + 1; j < n; ++j) spacing = std::min(spacing, std::hypot(x[i] - x[j], y[i] - y[j]));
        }
        if (spacing < 1e-4) continue;    // cells on top of one another
        const double tolerance = 0.3 * spacing;

        // Lines of cells running along `on`: cells level in `off`. A grid only: lines equally long, their cells lined up.
        auto lines = [&](const std::vector<double>& on, const std::vector<double>& off) {
            std::vector<size_t> order(n);
            for (size_t i = 0; i < n; ++i) order[i] = i;
            std::sort(order.begin(), order.end(), [&off](size_t a, size_t b) { return off[a] < off[b]; });
            std::vector<std::vector<size_t>> found;
            for (size_t i : order) {
                if (found.empty() || off[i] - off[found.back().back()] > tolerance) found.emplace_back();
                found.back().push_back(i);
            }
            bool grid = true;
            for (std::vector<size_t>& line : found) {
                std::sort(line.begin(), line.end(), [&on](size_t a, size_t b) { return on[a] < on[b]; });
                grid = grid && line.size() >= 2 && line.size() == found[0].size();
            }
            for (size_t k = 0; grid && k < found[0].size(); ++k) {
                for (const std::vector<size_t>& line : found) grid = grid && std::fabs(on[line[k]] - on[found[0][k]]) <= tolerance;
            }
            if (!grid) found.clear();
            return found;
        };
        std::vector<std::vector<size_t>> rows = lines(x, y);
        const std::vector<std::vector<size_t>> columns = lines(y, x);
        if (rows.empty() || (!columns.empty() && columns.size() < rows.size())) rows = columns;
        if (rows.empty()) continue;
        // Counted as the file numbers the cells: the row with the cell it lists first is the first.
        std::sort(rows.begin(), rows.end(), [](const std::vector<size_t>& a, const std::vector<size_t>& b) {
            return *std::min_element(a.begin(), a.end()) < *std::min_element(b.begin(), b.end());
        });

        std::string kind = kind_name(group.part);
        for (char letter = 'B'; std::find(kinds.begin(), kinds.end(), kind) != kinds.end() && letter <= 'Z'; ++letter) {
            kind = kind_name(group.part) + " " + letter;
        }
        kinds.push_back(kind);
        for (size_t r = 0; r < rows.size(); ++r) {
            PixelRow row;
            row.kind = kind;
            row.name = rows.size() == 1 ? kind : kind + " " + std::to_string(r + 1);
            for (size_t i : rows[r]) row.beams.push_back(group.beams[i]);
            pixel_rows_.push_back(std::move(row));
        }
    }
}

std::vector<std::string> FixtureModel::swappable_kinds() const {
    std::vector<std::string> kinds;
    for (size_t i = 0; i < pixel_rows_.size(); ++i) {
        const PixelRow& row = pixel_rows_[i];
        if (std::find(kinds.begin(), kinds.end(), row.kind) != kinds.end()) continue;
        size_t count = 0;
        bool even = true;
        for (const PixelRow& other : pixel_rows_) {
            if (other.kind != row.kind) continue;
            ++count;
            even = even && other.beams.size() == row.beams.size();
        }
        if (count >= 2 && even) kinds.push_back(row.kind);
    }
    return kinds;
}

void FixtureModel::reorder(FixtureState& state, const PixelOrder& order) const {
    if (order.empty() || pixel_rows_.empty() || state.beams.size() != beams_.size()) return;
    const std::vector<BeamState> before = state.beams;
    const std::vector<std::string> swappable = swappable_kinds();
    for (size_t first = 0; first < pixel_rows_.size();) {
        // The rows of one kind follow one another.
        size_t end = first;
        while (end < pixel_rows_.size() && pixel_rows_[end].kind == pixel_rows_[first].kind) ++end;
        const bool swap = order.swaps(pixel_rows_[first].kind) &&
                          std::find(swappable.begin(), swappable.end(), pixel_rows_[first].kind) != swappable.end();
        for (size_t r = first; r < end; ++r) {
            const PixelRow& built = pixel_rows_[r];
            const PixelRow& shown = swap ? pixel_rows_[first + (end - 1 - r)] : built;
            const bool inverted = order.inverts(built.name);
            const size_t count = std::min(built.beams.size(), shown.beams.size());
            for (size_t i = 0; i < count; ++i) {
                const size_t target = static_cast<size_t>(built.beams[i]);
                const size_t source = static_cast<size_t>(shown.beams[inverted ? count - 1 - i : i]);
                if (target == source) continue;
                const int geometry = state.beams[target].geometry;
                state.beams[target] = before[source];
                state.beams[target].geometry = geometry;
            }
        }
        first = end;
    }
}

void FixtureModel::find_pixel_switches() {
    pixel_switches_.clear();
    if (pixel_rows_.empty() || !evaluator_.valid()) return;
    const DmxMode& mode = evaluator_.mode();
    const std::vector<ChannelInstance>& instances = evaluator_.channels();
    const std::vector<GeometryInstance>& tree = evaluator_.geometry();
    const std::vector<std::string> swappable = swappable_kinds();
    std::vector<std::string> kinds;
    for (const PixelRow& row : pixel_rows_) {
        if (std::find(kinds.begin(), kinds.end(), row.kind) == kinds.end()) kinds.push_back(row.kind);
    }
    auto kind_of = [&kinds](const std::string& word) {
        for (const std::string& kind : kinds) {
            const std::vector<std::string> words = name_words(kind);
            if (words.size() == 1 && (word == words[0] || word == words[0] + "s")) return kind;
        }
        return std::string();
    };
    auto row_named = [this](const std::string& kind, long number) {
        size_t count = 0;
        for (const PixelRow& row : pixel_rows_) count += row.kind == kind ? 1 : 0;
        const std::string name = number > 0 && count > 1 ? kind + " " + std::to_string(number) : kind;
        for (const PixelRow& row : pixel_rows_) {
            if (row.kind == kind && row.name == name && (number > 0) == (count > 1)) return row.name;
        }
        return std::string();
    };
    // The kind of cells that hang under a channel's part, where that is one kind only.
    auto kind_under = [&](int geometry) {
        std::string found;
        for (const PixelRow& row : pixel_rows_) {
            for (int beam : row.beams) {
                for (int node = beams_[static_cast<size_t>(beam)].geometry; node >= 0; node = tree[static_cast<size_t>(node)].parent) {
                    if (node != geometry) continue;
                    if (!found.empty() && found != row.kind) return std::string();
                    found = row.kind;
                    break;
                }
            }
        }
        return found;
    };

    // What a channel set's name asks for, if anything. Every word of it must be one that such a
    // setting is worded in, so that "Strobe 1 Normal" or "Tilt Invert On" asks for nothing.
    auto commands_of = [&](std::string_view name, const std::string& context) {
        std::vector<PixelCommand> out;
        const std::vector<std::string> words = name_words(name);
        if (words.empty()) return out;
        auto has = [&words](const char* word) { return std::find(words.begin(), words.end(), word) != words.end(); };
        for (const std::string& word : words) {
            static const char* const known[] = {"invert", "swap", "on", "off", "normal", "alignment", "and", "pixel", "pixels"};
            if (!all_digits(word) && kind_of(word).empty() &&
                std::none_of(std::begin(known), std::end(known), [&word](const char* k) { return word == k; })) {
                return out;
            }
        }
        const bool on = words.back() == "on", off = words.back() == "off";
        if (has("swap")) {
            // A control channel's "Plate Swap On".
            if (!on && !off) return out;
            std::string kind;
            for (const std::string& word : words) {
                if (kind.empty()) kind = kind_of(word);
            }
            if (kind.empty()) kind = context;
            if (std::find(swappable.begin(), swappable.end(), kind) != swappable.end()) out.push_back({PixelCommand::Swap, kind, on, false});
            return out;
        }
        if (has("invert") && (on || off)) {
            // A control channel's "Plate 1 Invert On".
            std::string kind;
            long number = 0;
            for (size_t i = 0; i < words.size(); ++i) {
                if (kind.empty()) kind = kind_of(words[i]);
                if (number == 0 && all_digits(words[i])) number = std::strtol(words[i].c_str(), nullptr, 10);
            }
            if (kind.empty()) kind = context;
            const std::string row = kind.empty() ? std::string() : row_named(kind, number);
            if (!row.empty()) out.push_back({PixelCommand::Invert, row, on, false});
            return out;
        }
        if (!has("invert") && !has("normal")) return out;
        // A channel that says how the rows stand: its own part's kind first, as a file may word a
        // tube's channel as it words the plate's.
        std::string kind = context;
        for (const std::string& word : words) {
            if (kind.empty()) kind = kind_of(word);
        }
        if (kind.empty()) return out;
        if (has("normal") && has("alignment") && !has("invert")) {
            for (const PixelRow& row : pixel_rows_) {
                if (row.kind == kind) out.push_back({PixelCommand::Invert, row.name, false, true});
            }
            return out;
        }
        // "Plate 1 > 2 Invert", "Plate 1 Invert: Plate 2 Normal": each part names rows and how they stand.
        size_t start = 0;
        while (start <= name.size()) {
            size_t stop = name.find_first_of(":;,", start);
            if (stop == std::string_view::npos) stop = name.size();
            const std::vector<std::string> part = name_words(name.substr(start, stop - start));
            const bool inverted = std::find(part.begin(), part.end(), "invert") != part.end();
            const bool normal = std::find(part.begin(), part.end(), "normal") != part.end();
            if (inverted != normal) {
                for (const std::string& word : part) {
                    if (!all_digits(word)) continue;
                    const std::string row = row_named(kind, std::strtol(word.c_str(), nullptr, 10));
                    if (!row.empty()) out.push_back({PixelCommand::Invert, row, inverted, true});
                }
            }
            start = stop + 1;
        }
        return out;
    };

    for (size_t i = 0; i < instances.size(); ++i) {
        const ChannelInstance& instance = instances[i];
        if (instance.offsets.empty()) continue;    // a virtual channel says what the console does, not the fixture
        const DmxChannel& channel = mode.channels[static_cast<size_t>(instance.channel)];
        const std::string context = instance.geometry_index >= 0 ? kind_under(instance.geometry_index) : std::string();
        for (size_t l = 0; l < channel.logical_channels.size(); ++l) {
            const LogicalChannel& logical = channel.logical_channels[l];
            for (size_t f = 0; f < logical.functions.size(); ++f) {
                const ChannelFunction& function = logical.functions[f];
                for (size_t c = 0; c < function.channel_sets.size(); ++c) {
                    std::vector<PixelCommand> commands = commands_of(function.channel_sets[c].name, context);
                    if (commands.empty()) continue;
                    pixel_switches_.push_back(PixelSwitch{static_cast<int>(i), static_cast<int>(l), static_cast<int>(f), static_cast<int>(c), std::move(commands)});
                }
            }
        }
    }
}

void FixtureModel::pixel_commands(const std::vector<ChannelValue>& values, std::vector<PixelCommand>& out) const {
    out.clear();
    for (const PixelSwitch& entry : pixel_switches_) {
        if (static_cast<size_t>(entry.channel_instance) >= values.size()) continue;
        const ChannelValue& value = values[static_cast<size_t>(entry.channel_instance)];
        if (value.logical_channel != entry.logical_channel || value.function != entry.function || value.channel_set != entry.channel_set) continue;
        out.insert(out.end(), entry.commands.begin(), entry.commands.end());
    }
}

namespace {

void apply_pixel_command(PixelOrder& order, const PixelCommand& command) {
    std::vector<std::string>& names = command.what == PixelCommand::Swap ? order.swapped : order.inverted;
    const bool has = command.what == PixelCommand::Swap ? order.swaps(command.target) : order.inverts(command.target);
    if (command.on && !has) names.push_back(command.target);
    if (!command.on && has) {
        names.erase(std::remove_if(names.begin(), names.end(), [&command](const std::string& name) { return text::iequals(name, command.target); }),
                    names.end());
    }
}

}  // namespace

void PixelMemory::set_menu(const PixelOrder& menu) {
    memory_ = menu;
    order_ = menu;
    held_.clear();
    held_for_ = 0.0;
    held_taken_ = false;
}

bool PixelMemory::step(const std::vector<PixelCommand>& active, double seconds, std::vector<PixelCommand>* taken) {
    std::vector<PixelCommand> held;
    for (const PixelCommand& command : active) {
        if (!command.live) held.push_back(command);
    }
    if (held != held_) {
        held_ = std::move(held);
        held_for_ = 0.0;
        held_taken_ = false;
    } else {
        held_for_ += std::max(seconds, 0.0);
    }
    if (!held_.empty() && !held_taken_ && held_for_ >= kHoldSeconds) {
        held_taken_ = true;
        for (const PixelCommand& command : held_) {
            apply_pixel_command(memory_, command);
            if (taken) taken->push_back(command);
        }
    }
    PixelOrder now = memory_;
    for (const PixelCommand& command : active) {
        if (command.live) apply_pixel_command(now, command);
    }
    const bool changed = now != order_;
    order_ = std::move(now);
    return changed;
}

const FixtureModel::FunctionInfo* FixtureModel::active(int channel_instance, const ChannelValue& value) const {
    if (value.function < 0 || value.logical_channel < 0) return nullptr;
    const ChannelInfo& info = channels_[static_cast<size_t>(evaluator_.channels()[static_cast<size_t>(channel_instance)].channel)];
    const size_t index = info.first_function[static_cast<size_t>(value.logical_channel)] + static_cast<size_t>(value.function);
    return index < info.functions.size() ? &info.functions[index] : nullptr;
}

Matrix4 axis_matrix(const AxisState& axis, double value) {
    Matrix4 out;
    const int about = axis.axis == 'X' ? 0 : axis.axis == 'Y' ? 1 : 2;
    if (axis.motion == Motion::Slide) {
        out.m[about][3] = value;
        return out;
    }
    const double radians = value * 3.14159265358979323846 / 180.0;
    const double c = std::cos(radians), s = std::sin(radians);
    // A right-handed turn about the axis: the next axis round turns toward the one after it.
    const int a = (about + 1) % 3, b = (about + 2) % 3;
    out.m[a][a] = c;
    out.m[a][b] = -s;
    out.m[b][a] = s;
    out.m[b][b] = c;
    return out;
}

int FixtureModel::carrier() const {
    int found = -1;
    for (const AxisBinding& binding : axes_) {
        if (binding.motion == Motion::Slide || binding.motion == Motion::Turn) found = std::max(found, binding.geometry);
    }
    return found;
}

bool FixtureModel::moves(const FunctionInfo& info, Motion& motion, char& axis) {
    switch (info.kind) {
        case Kind::Pan: motion = Motion::Pan; axis = 'Z'; return true;
        case Kind::Tilt: motion = Motion::Tilt; axis = 'X'; return true;
        case Kind::Slide: motion = Motion::Slide; axis = static_cast<char>('X' + info.component); return true;
        case Kind::Turn: motion = Motion::Turn; axis = static_cast<char>('X' + info.component); return true;
        default: return false;
    }
}

// Writes a channel's value into its slots of a frame, most significant byte first.
static void write_slots(std::vector<uint8_t>& frame, const ChannelInstance& instance, uint32_t value) {
    for (size_t i = instance.offsets.size(); i-- > 0;) {
        const size_t slot = static_cast<size_t>(instance.offsets[i] - 1);
        if (slot < frame.size()) frame[slot] = static_cast<uint8_t>(value & 0xFFu);
        value >>= 8;
    }
}

void FixtureModel::set_dimmers(std::vector<uint8_t>& frame, double level) const {
    if (!evaluator_.valid()) return;
    const DmxMode& mode = evaluator_.mode();
    for (const ChannelInstance& instance : evaluator_.channels()) {
        if (instance.dmx_break != 1 || instance.offsets.empty()) continue;
        const DmxChannel& channel = mode.channels[static_cast<size_t>(instance.channel)];
        // A dimmer channel is one whose resting function is the dimmer.
        const ChannelInfo& info = channels_[static_cast<size_t>(instance.channel)];
        const size_t resting = info.first_function[static_cast<size_t>(channel.initial_logical)] + static_cast<size_t>(channel.initial_function);
        if (resting >= info.functions.size() || info.functions[resting].kind != Kind::Dimmer) continue;
        const ChannelFunction& function = channel.logical_channels[static_cast<size_t>(channel.initial_logical)].functions[static_cast<size_t>(channel.initial_function)];
        // Full is whichever end of the function's range has the larger physical value.
        const bool rising = function.physical_to >= function.physical_from;
        const double position = rising ? clamp01(level) : 1.0 - clamp01(level);
        write_slots(frame, instance, function.dmx_from + static_cast<uint32_t>(position * static_cast<double>(function.dmx_to - function.dmx_from) + 0.5));
    }
}

bool FixtureModel::is_dimmer(const ChannelInstance& instance) const {
    if (instance.offsets.empty()) return false;
    const DmxChannel& channel = evaluator_.mode().channels[static_cast<size_t>(instance.channel)];
    const ChannelInfo& info = channels_[static_cast<size_t>(instance.channel)];
    const size_t resting = info.first_function[static_cast<size_t>(channel.initial_logical)] + static_cast<size_t>(channel.initial_function);
    return resting < info.functions.size() && info.functions[resting].kind == Kind::Dimmer;
}

bool FixtureModel::dimmed_above(size_t channel_instance) const {
    const std::vector<ChannelInstance>& channels = evaluator_.channels();
    if (channel_instance >= channels.size() || !is_dimmer(channels[channel_instance])) return false;
    const std::vector<GeometryInstance>& tree = evaluator_.geometry();
    for (int part = channels[channel_instance].geometry_index; part >= 0 && static_cast<size_t>(part) < tree.size(); part = tree[static_cast<size_t>(part)].parent) {
        for (size_t other = 0; other < channels.size(); ++other) {
            if (channels[other].geometry_index != part || other == channel_instance || !is_dimmer(channels[other])) continue;
            if (part != channels[channel_instance].geometry_index || other < channel_instance) return true;    // of two on one part the first leads
        }
    }
    return false;
}

void FixtureModel::set_full(std::vector<uint8_t>& frame, double level) const {
    if (!evaluator_.valid()) return;
    set_dimmers(frame, 1.0);
    std::vector<ChannelValue> values;
    FixtureState state;
    const auto look = [&] {
        evaluator_.evaluate(frame.data(), frame.size(), values);
        resolve(values, state);
    };
    const auto light = [&](size_t beam) {
        const BeamState& now = state.beams[beam];
        return now.intensity * std::max(now.color.r, std::max(now.color.g, now.color.b));
    };
    const DmxMode& mode = evaluator_.mode();
    look();
    // Colours that all rest at nothing: white is all of them.
    for (size_t beam = 0; beam < beams_.size() && beam < state.beams.size(); ++beam) {
        if (light(beam) >= 0.02) continue;
        // Part by part: a lens may have colours of its own under those of the whole head.
        struct Colour {
            int channel, geometry;
            const ChannelFunction* function;
            bool up;
        };
        std::vector<Colour> colours;
        for (const int channel : beams_[beam].channel_instances) {
            const ChannelInstance& instance = evaluator_.channels()[static_cast<size_t>(channel)];
            if (instance.offsets.empty() || instance.dmx_break != 1) continue;
            const DmxChannel& description = mode.channels[static_cast<size_t>(instance.channel)];
            const ChannelInfo& info = channels_[static_cast<size_t>(instance.channel)];
            const size_t resting = info.first_function[static_cast<size_t>(description.initial_logical)] + static_cast<size_t>(description.initial_function);
            if (resting >= info.functions.size() || (info.functions[resting].kind != Kind::Additive && info.functions[resting].kind != Kind::DirectRgb)) continue;
            const ChannelFunction& function = description.logical_channels[static_cast<size_t>(description.initial_logical)].functions[static_cast<size_t>(description.initial_function)];
            const double most = std::max(function.physical_from, function.physical_to);
            colours.push_back({channel, instance.geometry_index, &function, values[static_cast<size_t>(channel)].physical > 0.02 * most});
        }
        for (const Colour& colour : colours) {
            if (std::any_of(colours.begin(), colours.end(), [&](const Colour& other) { return other.geometry == colour.geometry && other.up; })) continue;    // that part has a colour
            write_slots(frame, evaluator_.channels()[static_cast<size_t>(colour.channel)], colour.function->physical_to >= colour.function->physical_from ? colour.function->dmx_to : colour.function->dmx_from);
        }
    }
    look();
    // A shutter that rests shut: the first place of its channel that stands open without strobing.
    for (size_t beam = 0; beam < beams_.size() && beam < state.beams.size(); ++beam) {
        for (const int channel : beams_[beam].channel_instances) {
            if (light(beam) >= 0.02) break;
            const ChannelInstance& instance = evaluator_.channels()[static_cast<size_t>(channel)];
            if (instance.offsets.empty() || instance.dmx_break != 1) continue;
            const ChannelInfo& info = channels_[static_cast<size_t>(instance.channel)];
            if (std::none_of(info.functions.begin(), info.functions.end(), [](const FunctionInfo& function) { return function.kind == Kind::Shutter; })) continue;
            const std::vector<uint8_t> before = frame;
            std::vector<uint32_t> places;
            for (const LogicalChannel& logical : mode.channels[static_cast<size_t>(instance.channel)].logical_channels) {
                for (const ChannelFunction& function : logical.functions) {
                    for (const ChannelSet& set : function.channel_sets) {
                        if (set.dmx_to >= set.dmx_from) places.push_back(set.dmx_from + (set.dmx_to - set.dmx_from) / 2);
                    }
                    places.push_back(function.dmx_from);
                    places.push_back(function.dmx_to);
                }
            }
            bool open = false;
            for (size_t at = 0; at < places.size() && !open; ++at) {
                write_slots(frame, instance, places[at]);
                look();
                open = state.beams[beam].intensity > 0.9 && state.beams[beam].strobe_hz == 0.0;
            }
            if (!open) {
                frame = before;
                look();
            }
        }
    }
    if (level < 1.0) set_dimmers(frame, level);
}

void FixtureModel::set_dark(std::vector<uint8_t>& frame) const {
    if (!evaluator_.valid()) return;
    set_dimmers(frame, 0.0);
    const DmxMode& mode = evaluator_.mode();
    // What a channel does at rest, or null for one without an address.
    const auto resting = [&](int channel_instance, const ChannelFunction*& function) -> const FunctionInfo* {
        const ChannelInstance& instance = evaluator_.channels()[static_cast<size_t>(channel_instance)];
        if (instance.offsets.empty()) return nullptr;
        const DmxChannel& channel = mode.channels[static_cast<size_t>(instance.channel)];
        const ChannelInfo& info = channels_[static_cast<size_t>(instance.channel)];
        const size_t index = info.first_function[static_cast<size_t>(channel.initial_logical)] + static_cast<size_t>(channel.initial_function);
        if (index >= info.functions.size()) return nullptr;
        function = &channel.logical_channels[static_cast<size_t>(channel.initial_logical)].functions[static_cast<size_t>(channel.initial_function)];
        return &info.functions[index];
    };
    for (const BeamBinding& beam : beams_) {
        const ChannelFunction* function = nullptr;
        bool dimmed = false;
        for (const int channel : beam.channel_instances) {
            const FunctionInfo* info = resting(channel, function);
            dimmed = dimmed || (info && info->kind == Kind::Dimmer);
        }
        if (dimmed) continue;
        for (const int channel : beam.channel_instances) {
            const FunctionInfo* info = resting(channel, function);
            const ChannelInstance& instance = evaluator_.channels()[static_cast<size_t>(channel)];
            if (!info || instance.dmx_break != 1 || (info->kind != Kind::Additive && info->kind != Kind::DirectRgb)) continue;
            write_slots(frame, instance, function->physical_to >= function->physical_from ? function->dmx_from : function->dmx_to);
        }
    }
}

std::vector<RestBeam> rest_beams(const FixtureType& fixture, size_t mode_index, const BeamSetup& beams) {
    std::vector<RestBeam> out;
    const FixtureModel model(fixture, mode_index);
    if (!model.valid()) return out;
    std::vector<uint8_t> frame = model.evaluator().default_frame();
    model.set_full(frame);
    std::vector<ChannelValue> values;
    model.evaluator().evaluate(frame.data(), frame.size(), values);
    FixtureState state;
    model.resolve(values, state, DimmerCurve::Linear, beams);

    // Every part's place in the fixture: its parent's, then its own rest position, then its turn
    // about its own axis where pan or tilt moves it.
    const std::vector<GeometryInstance>& tree = model.geometry();
    std::vector<Matrix4> placed(tree.size());
    for (size_t i = 0; i < tree.size(); ++i) {
        // Turned about its own origin first, then slid: a slide is along the part's own axes as
        // they stand at rest, whichever way the part has been turned.
        Matrix4 own = tree[i].local;
        for (int pass = 0; pass < 2; ++pass) {
            for (const AxisState& axis : state.axes) {
                if (axis.geometry != static_cast<int>(i) || (axis.motion == Motion::Slide) != (pass == 0)) continue;
                own = multiply(own, axis_matrix(axis, axis.target));
            }
        }
        placed[i] = tree[i].parent >= 0 ? multiply(placed[static_cast<size_t>(tree[i].parent)], own) : own;
    }
    for (const BeamState& beam : state.beams) {
        if (beam.geometry < 0 || static_cast<size_t>(beam.geometry) >= tree.size() || !tree[static_cast<size_t>(beam.geometry)].geometry->beam) continue;
        const BeamProperties& properties = *tree[static_cast<size_t>(beam.geometry)].geometry->beam;
        RestBeam rest;
        rest.geometry = beam.geometry;
        rest.world = placed[static_cast<size_t>(beam.geometry)];
        rest.beam_type = properties.beam_type;
        rest.lumens = model.lumens(beam.geometry, beams);
        rest.beam_angle = beam.beam_angle;
        rest.field_angle = beam.field_angle;
        rest.intensity = beam.intensity;
        out.push_back(rest);
    }
    return out;
}

bool aim_at(Transform& world, const std::vector<RestBeam>& beams, const double target[3]) {
    if (beams.empty()) return false;
    double centre[3] = {0, 0, 0}, along[3] = {0, 0, 0};
    for (const RestBeam& beam : beams) {
        for (int k = 0; k < 3; ++k) {
            centre[k] += beam.world.m[k][3] * 1000.0 / static_cast<double>(beams.size());    // metres to the placing's millimetres
            along[k] -= beam.world.m[k][2];                                                  // a beam shines along its own -Z
        }
    }
    auto unit = [](double v[3]) {
        const double length = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
        if (length < 1e-12) return false;
        for (int k = 0; k < 3; ++k) v[k] /= length;
        return true;
    };
    if (!unit(along)) return false;
    Transform turned = world;
    // The lens moves as the fixture turns about its origin, so the turn is found again from where it now is.
    for (int pass = 0; pass < 6; ++pass) {
        double lens[3], now[3], wanted[3];
        for (int k = 0; k < 3; ++k) {
            lens[k] = turned.o[k] + centre[0] * turned.u[k] + centre[1] * turned.v[k] + centre[2] * turned.w[k];
            now[k] = along[0] * turned.u[k] + along[1] * turned.v[k] + along[2] * turned.w[k];
            wanted[k] = target[k] - lens[k];
        }
        if (std::sqrt(wanted[0] * wanted[0] + wanted[1] * wanted[1] + wanted[2] * wanted[2]) < 1.0) return false;    // within a millimetre
        if (!unit(now) || !unit(wanted)) return false;
        double axis[3] = {now[1] * wanted[2] - now[2] * wanted[1], now[2] * wanted[0] - now[0] * wanted[2], now[0] * wanted[1] - now[1] * wanted[0]};
        const double cosine = now[0] * wanted[0] + now[1] * wanted[1] + now[2] * wanted[2];
        double sine = std::sqrt(axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2]);
        if (sine < 1e-12) {
            if (cosine > 0.0) break;    // already there
            // Straight away from it: half a turn about any line across the beam.
            const double across[3] = {std::fabs(now[0]) < 0.9 ? 1.0 : 0.0, std::fabs(now[0]) < 0.9 ? 0.0 : 1.0, 0.0};
            axis[0] = now[1] * across[2] - now[2] * across[1];
            axis[1] = now[2] * across[0] - now[0] * across[2];
            axis[2] = now[0] * across[1] - now[1] * across[0];
            sine = 0.0;
        }
        unit(axis);
        // Rodrigues: v' = v cos + (axis x v) sin + axis (axis . v)(1 - cos).
        auto turn = [&](double v[3]) {
            const double cross[3] = {axis[1] * v[2] - axis[2] * v[1], axis[2] * v[0] - axis[0] * v[2], axis[0] * v[1] - axis[1] * v[0]};
            const double dot = axis[0] * v[0] + axis[1] * v[1] + axis[2] * v[2];
            for (int k = 0; k < 3; ++k) v[k] = v[k] * cosine + cross[k] * sine + axis[k] * dot * (1.0 - cosine);
        };
        turn(turned.u);
        turn(turned.v);
        turn(turned.w);
    }
    world = turned;
    return true;
}

double dimmer_curve(DimmerCurve curve, double level) {
    const double x = level < 0.0 ? 0.0 : (level > 1.0 ? 1.0 : level);
    switch (curve) {
        case DimmerCurve::Square: return x * x;
        case DimmerCurve::InverseSquare: return std::sqrt(x);
        case DimmerCurve::SCurve: return x * x * (3.0 - 2.0 * x);
        case DimmerCurve::Linear: break;
    }
    return x;
}

const char* dimmer_curve_name(DimmerCurve curve) {
    switch (curve) {
        case DimmerCurve::Square: return "square";
        case DimmerCurve::InverseSquare: return "inverse-square";
        case DimmerCurve::SCurve: return "s-curve";
        case DimmerCurve::Linear: break;
    }
    return "linear";
}

bool parse_dimmer_curve(std::string_view name, DimmerCurve& out) {
    for (DimmerCurve curve : {DimmerCurve::Linear, DimmerCurve::Square, DimmerCurve::InverseSquare, DimmerCurve::SCurve}) {
        if (name == dimmer_curve_name(curve)) {
            out = curve;
            return true;
        }
    }
    return false;
}

void FixtureModel::resolve(const std::vector<ChannelValue>& values, FixtureState& out, DimmerCurve curve, const BeamSetup& setup) const {
    out.axes.resize(axes_.size());
    out.beams.resize(beams_.size());
    if (!evaluator_.valid() || values.size() != evaluator_.channels().size()) return;
    const DmxMode& mode = evaluator_.mode();

    auto function_of = [&](int channel_instance, const ChannelValue& value) -> const ChannelFunction& {
        const DmxChannel& channel = mode.channels[static_cast<size_t>(evaluator_.channels()[static_cast<size_t>(channel_instance)].channel)];
        return channel.logical_channels[static_cast<size_t>(value.logical_channel)].functions[static_cast<size_t>(value.function)];
    };

    for (size_t a = 0; a < axes_.size(); ++a) {
        const AxisBinding& binding = axes_[a];
        AxisState& axis = out.axes[a];
        axis.geometry = binding.geometry;
        axis.motion = binding.motion;
        axis.axis = binding.axis;
        const ChannelValue& value = values[static_cast<size_t>(binding.channel_instance)];
        const FunctionInfo* info = active(binding.channel_instance, value);
        Motion motion = Motion::Pan;
        char about = 'Z';
        if (!info || !moves(*info, motion, about) || motion != binding.motion || about != binding.axis) continue;
        const ChannelFunction& function = function_of(binding.channel_instance, value);
        axis.target = value.physical;
        axis.range = std::fabs(function.physical_to - function.physical_from);
        axis.center = 0.5 * (function.physical_from + function.physical_to);
        axis.real_fade = function.real_fade;
        axis.real_acceleration = function.real_acceleration;
    }

    // The fog or haze machine, wherever in the fixture its channel sits.
    double amount = -1.0, gate = 1.0;    // -1: no channel sets an amount, only switches
    for (size_t c = 0; c < values.size(); ++c) {
        if (channels_[static_cast<size_t>(evaluator_.channels()[c].channel)].is_virtual) continue;
        const ChannelValue& value = values[c];
        const FunctionInfo* info = active(static_cast<int>(c), value);
        if (!info || info->kind != Kind::Fog) continue;
        const ChannelFunction& function = function_of(static_cast<int>(c), value);
        const double low = function.physical_from, high = function.physical_to;
        const double share = high > low ? clamp01((value.physical - low) / (high - low)) : clamp01(value.physical);
        if (info->on_off) {
            gate *= clamp01(value.physical);
        } else {
            amount = std::max(amount, share);
        }
    }
    out.fog = (amount < 0.0 ? 1.0 : amount) * gate;
    if (!has_fog_) out.fog = 0.0;

    for (size_t b = 0; b < beams_.size(); ++b) {
        const BeamBinding& binding = beams_[b];
        BeamState& beam = out.beams[b];
        beam.geometry = binding.geometry;
        beam.beam_angle = binding.properties->beam_angle;
        beam.field_angle = binding.properties->field_angle;
        beam.strobe_hz = 0.0;
        beam.strobe_shape = StrobeShape::Square;
        beam.wheel = nullptr;
        beam.wheel_degrees = 0.0;
        beam.wheel_degrees_per_second = 0.0;
        for (GateLayer& layer : beam.layers) layer = GateLayer();
        for (PrismState& prism : beam.prisms) prism = PrismState();
        beam.iris = 1.0;
        beam.iris_hz = 0.0;
        beam.iris_shape = StrobeShape::Square;
        beam.frost = 0.0;
        beam.frost_degrees = setup.frost_degrees > 0.0 ? setup.frost_degrees : kFrostDegrees;
        beam.defocus = 0.0;
        for (BladeState& blade : beam.blades) blade = BladeState();
        beam.shaper_degrees = 0.0;
        beam.laser = LaserControls();

        double level = 1.0;
        uint64_t seen[4] = {0, 0, 0, 0};
        bool has_additive = false;
        ColorRGB mix{0.0, 0.0, 0.0};     // what the additive emitters add up to now
        ColorRGB full{0.0, 0.0, 0.0};    // what they add up to with every one at full
        bool has_rgb = false;
        const ColorSpace* rgb_space = nullptr;    // the colour space the RGB channels name, if not the file's default
        double rgb[3] = {0.0, 0.0, 0.0};
        ColorRGB filter;                 // everything subtractive, multiplied together

        for (int channel_instance : binding.channel_instances) {
            const ChannelValue& value = values[static_cast<size_t>(channel_instance)];
            const FunctionInfo* info = active(channel_instance, value);
            if (!info || info->kind == Kind::None || info->kind == Kind::Pan || info->kind == Kind::Tilt || info->kind == Kind::Slide ||
                info->kind == Kind::Turn) {
                continue;
            }
            const ChannelInfo& channel = channels_[static_cast<size_t>(evaluator_.channels()[static_cast<size_t>(channel_instance)].channel)];
            const ChannelFunction& function = function_of(channel_instance, value);

            // Nearest wins: skip a control that a geometry closer to the beam already supplied.
            if (info->slot >= 0) {
                const int place = std::min(info->slot, 255);
                const uint64_t bit = uint64_t(1) << (place & 63);
                if (seen[place >> 6] & bit) continue;
                // A virtual zoom still gives the manual setting; virtual colour and strobe do nothing.
                if (channel.is_virtual && info->kind != Kind::Zoom) continue;
                seen[place >> 6] |= bit;
            } else if (channel.is_virtual) {
                continue;
            }

            const double low = std::min(function.physical_from, function.physical_to);
            const double high = std::max(function.physical_from, function.physical_to);
            const double fraction = high > low ? clamp01((value.physical - low) / (high - low)) : clamp01(value.physical);

            // The slot of the function's wheel that the active channel set names, or 0.
            const auto chosen_slot = [&]() {
                if (!info->wheel || value.channel_set < 0) return 0;
                const int slot = function.channel_sets[static_cast<size_t>(value.channel_set)].wheel_slot_index;
                return (slot >= 1 && static_cast<size_t>(slot) <= info->wheel->slots.size()) ? slot : 0;
            };
            // A shake's rate in Hz. A file that leaves the range at 0 to 1 gives no real figure: 1 to 10 Hz then.
            const auto shake_rate = [&]() { return (low == 0.0 && high == 1.0) ? 1.0 + 9.0 * fraction : std::max(value.physical, 0.0); };
            // How often a wheel driven at random jumps: its rate where the file gives one in Hz, else (0 to 1) up
            // to five times a second; 0 is still. To sound, a steady rate (`reference`): there is no sound to hear.
            const auto random_rate = [&]() {
                if (info->reference > 0.0) return info->reference;
                return (low == 0.0 && high == 1.0) ? 5.0 * fraction : std::max(value.physical, 0.0);
            };

            switch (info->kind) {
                case Kind::Gate: {
                    GateLayer& layer = beam.layers[info->index];
                    switch (info->component) {
                        case Select:
                        case SelectSpin:
                        case SelectShake:
                        case WheelShake:
                            if (const int slot = chosen_slot()) {
                                layer.wheel = info->wheel;
                                layer.slot = slot;
                                if (info->component == SelectSpin) layer.degrees_per_second = value.physical;
                                if (info->component == SelectShake || info->component == WheelShake) layer.shake_hz = shake_rate();
                            }
                            break;
                        case WheelTurn:
                        case WheelHold:
                            if (info->wheel && !info->wheel->slots.empty()) {
                                layer.wheel = info->wheel;
                                layer.slot = 0;
                                (info->component == WheelTurn ? layer.wheel_degrees_per_second : layer.wheel_degrees) = value.physical;
                            }
                            break;
                        case WheelRandomly:
                            if (info->wheel && info->wheel->slots.size() > 1) {
                                layer.wheel = info->wheel;
                                layer.slot = 0;
                                layer.random_hz = random_rate();
                            }
                            break;
                        case Pos:
                            layer.degrees = value.physical;
                            break;
                        case PosRotate:
                            layer.degrees_per_second = value.physical;
                            break;
                        default:
                            layer.shake_hz = shake_rate();
                            break;
                    }
                    break;
                }
                case Kind::Prism: {
                    PrismState& prism = beam.prisms[info->index];
                    if (info->component == Select || info->component == SelectSpin) {
                        const int slot = chosen_slot();
                        if (!slot) break;
                        const WheelSlot& glass = info->wheel->slots[static_cast<size_t>(slot - 1)];
                        // A slot without facets is the open one if it is the first or says so; otherwise a prism the file does not describe.
                        if (glass.facets.empty() && (slot == 1 || open_by_name(glass))) break;
                        prism.slot = &glass;
                        if (info->component == SelectSpin) prism.degrees_per_second = value.physical;
                    } else if (info->component == Pos) {
                        prism.degrees = value.physical;
                    } else {
                        prism.degrees_per_second = value.physical;
                    }
                    break;
                }
                case Kind::Iris:
                    beam.iris = clamp01(value.physical);
                    break;
                case Kind::IrisPulse:
                    beam.iris = info->reference;
                    beam.iris_hz = std::max(value.physical, 0.0);
                    beam.iris_shape = info->shape;
                    break;
                case Kind::Frost:
                    beam.frost = std::max(beam.frost, clamp01(high > 1.0 ? value.physical / high : value.physical));
                    break;
                case Kind::FrostPulse:
                    beam.frost_hz = (low == 0.0 && high == 1.0) ? 10.0 * fraction : std::max(value.physical, 0.0);    // as a rate, 0 is none
                    beam.frost_shape = info->shape;
                    break;
                case Kind::Focus: {
                    const double reach = std::max(info->reference - low, high - info->reference);
                    beam.defocus = reach > 0.0 ? clamp01(std::fabs(value.physical - info->reference) / reach) : 0.0;
                    break;
                }
                case Kind::Blade: {
                    BladeState& blade = beam.blades[info->index];
                    blade.present = true;
                    if (info->component == 0) {
                        blade.a = value.physical;
                    } else if (info->component == 1) {
                        blade.b = value.physical;
                        blade.two_ends = true;
                    } else {
                        blade.degrees = value.physical;
                    }
                    break;
                }
                case Kind::ShaperRot:
                    beam.shaper_degrees = value.physical;
                    break;
                case Kind::Laser: {
                    LaserControls& laser = beam.laser;
                    double* const controls[] = {&laser.width, &laser.height, &laser.x, &laser.y, &laser.beams, &laser.speed, &laser.color_effect, &laser.draw};
                    *controls[info->component] = value.physical;
                    break;
                }
                case Kind::Dimmer:
                    level *= dimmer_curve(curve, fraction);
                    break;
                case Kind::Shutter: {
                    // Open is 1 and closed 0. Files do not all keep to that: Clay Paky's Sharpy has "Closed" at
                    // 1 to 12 and "Open" as a set from 0 to 1 across four values. Where the set or the function is
                    // called open or closed, that is what it is; otherwise its value, if it runs within 0 to 1.
                    int said = value.channel_set >= 0 ? open_or_closed(function.channel_sets[static_cast<size_t>(value.channel_set)].name) : 0;
                    if (said == 0) said = open_or_closed(function.name);
                    if (said != 0) {
                        level *= said > 0 ? 1.0 : 0.0;
                    } else if (std::max(std::fabs(function.physical_from), std::fabs(function.physical_to)) <= 1.0) {
                        level *= clamp01(value.physical);
                    }
                    break;
                }
                case Kind::Strobe:
                    // Hz. A file that leaves the range at 0 to 1 gives no real figure (the community RUSH PAR 2's
                    // file): up to 20 flashes a second then, slow to fast, as most fixtures' strobes run; at 0 none,
                    // as a separate strobe-effect channel at rest (GLP's X4 Bar) has it.
                    beam.strobe_hz = std::max(high <= 1.0 ? (fraction > 0.0 ? 1.0 + 19.0 * fraction : 0.0) : value.physical, 0.0);
                    beam.strobe_shape = info->shape;
                    break;
                case Kind::Zoom:
                    // Degrees, as GDTF has a zoom. A file whose zoom runs no further than 0 to 1 gives no angle
                    // (the RUSH PAR 2 RGBW Zoom on GDTF Share, whose beam would otherwise be half a degree wide):
                    // the beam keeps the angles the file gives it.
                    if (setup.zooms()) {
                        // What the show says of it: from the channel's lowest value to its highest. Which
                        // of its functions is in, a file's fast or fine zoom, does not matter.
                        const double ratio = binding.properties->beam_angle > 0.0 ? std::max(1.0, binding.properties->field_angle / binding.properties->beam_angle) : 1.0;
                        const double run = function.physical_to - function.physical_from;    // either way round: from the lowest DMX value up
                        const double share = run != 0.0 ? clamp01((value.physical - function.physical_from) / run) : 0.0;
                        beam.beam_angle = setup.zoom_from + (setup.zoom_to - setup.zoom_from) * share;
                        beam.field_angle = std::min(170.0, beam.beam_angle * ratio);
                        break;
                    }
                    if (value.physical > 0.0 && std::max(std::fabs(function.physical_from), std::fabs(function.physical_to)) > 1.0) {
                        const double ratio = binding.properties->beam_angle > 0.0
                                                 ? binding.properties->field_angle / binding.properties->beam_angle
                                                 : 1.0;
                        beam.beam_angle = value.physical;
                        beam.field_angle = value.physical * ratio;
                    }
                    break;
                case Kind::Additive:
                    has_additive = true;
                    mix.r += fraction * info->color.r;
                    mix.g += fraction * info->color.g;
                    mix.b += fraction * info->color.b;
                    full.r += info->color.r;
                    full.g += info->color.g;
                    full.b += info->color.b;
                    break;
                case Kind::DirectRgb:
                    has_rgb = true;
                    rgb[info->component] = fraction;
                    if (!function.color_space.empty()) rgb_space = &evaluator_.fixture().color_space_named(function.color_space);
                    break;
                case Kind::Subtractive:
                    // Part way in, the beam is part filtered and part not.
                    filter.r *= 1.0 - fraction * (1.0 - info->color.r);
                    filter.g *= 1.0 - fraction * (1.0 - info->color.g);
                    filter.b *= 1.0 - fraction * (1.0 - info->color.b);
                    break;
                case Kind::WheelSpin:
                    if (info->wheel && !info->wheel->slots.empty()) {
                        beam.wheel = info->wheel;
                        beam.wheel_degrees_per_second = value.physical;
                    }
                    break;
                case Kind::WheelIndex:
                    if (info->wheel && !info->wheel->slots.empty()) {
                        beam.wheel = info->wheel;
                        beam.wheel_degrees = value.physical;
                    }
                    break;
                case Kind::WheelRandom:
                    if (info->wheel && info->wheel->slots.size() > 1) {
                        beam.wheel = info->wheel;
                        beam.wheel_random_hz = random_rate();
                    }
                    break;
                case Kind::Wheel: {
                    if (!info->wheel || value.channel_set < 0) break;
                    const ChannelSet& set = function.channel_sets[static_cast<size_t>(value.channel_set)];
                    const int slot = set.wheel_slot_index;
                    if (slot < 1 || static_cast<size_t>(slot) > info->wheel->slots.size()) break;
                    // A set that runs from a slot's middle toward its neighbour (one end at 0, the other
                    // within half a slot, as Clay Paky's files have "White->White+Red") holds the wheel
                    // that far round: between two colours, as a spinning wheel is drawn.
                    const double from = set.physical_from.value_or(0.0), to = set.physical_to.value_or(0.0);
                    const bool offset = (set.physical_from || set.physical_to) && (from == 0.0 || to == 0.0) && std::fabs(from) <= 0.5 && std::fabs(to) <= 0.5;
                    if (offset && std::fabs(value.physical) > 1e-3) {
                        beam.wheel = info->wheel;
                        beam.wheel_degrees = (static_cast<double>(slot - 1) + value.physical) / static_cast<double>(info->wheel->slots.size()) * 360.0;
                        break;
                    }
                    const ColorRGB glass = to_linear_srgb(info->wheel->slots[static_cast<size_t>(slot - 1)].color);
                    filter.r *= clamp01(glass.r);
                    filter.g *= clamp01(glass.g);
                    filter.b *= clamp01(glass.b);
                    break;
                }
                case Kind::Temperature: {
                    // In kelvin, the tint relative to the start of the range. A file that gives a CTO or CTB as an
                    // amount from 0 to 1 instead (GLP's X4 Bar 20) is read as going from daylight to tungsten (CTO)
                    // or the other way (CTB), 6500 K and 3200 K.
                    double kelvin = value.physical, from = function.physical_from;
                    if (std::max(std::fabs(function.physical_from), std::fabs(function.physical_to)) <= 1.0 && function.attribute != "CTC") {
                        const double share = clamp01(value.physical);
                        const bool warmer = function.attribute == "CTO";
                        from = warmer ? 6500.0 : 3200.0;
                        kelvin = warmer ? 6500.0 + (3200.0 - 6500.0) * share : 3200.0 + (6500.0 - 3200.0) * share;
                    }
                    if (kelvin < 1000.0 || from < 1000.0) break;
                    const ColorRGB now = color_temperature_rgb(kelvin);
                    const ColorRGB start = color_temperature_rgb(from);
                    ColorRGB tint{now.r / std::max(start.r, 1e-6), now.g / std::max(start.g, 1e-6), now.b / std::max(start.b, 1e-6)};
                    normalise(tint);
                    filter.r *= tint.r;
                    filter.g *= tint.g;
                    filter.b *= tint.b;
                    break;
                }
                default:
                    break;
            }
        }

        ColorRGB color;
        if (has_additive) {
            const double scale = largest(full);
            color = scale > 0.0 ? ColorRGB{mix.r / scale, mix.g / scale, mix.b / scale} : ColorRGB{0.0, 0.0, 0.0};
        } else if (has_rgb) {
            // Amounts of the fixture's own primaries: as sRGB, where its colour space is another.
            double srgb[3];
            (rgb_space ? *rgb_space : evaluator_.fixture().color_space).to_linear_srgb(rgb, srgb);
            color = ColorRGB{clamp01(srgb[0]), clamp01(srgb[1]), clamp01(srgb[2])};
        }
        // A filament's light is warm, and warmer the lower it burns. Light grows about as the voltage
        // to the power 3.4 and colour temperature as its 0.42nd power, so a lamp burning at a fraction
        // f of its light is at its rated temperature times f^(0.42/3.4): a 3200 K lamp at a fifth
        // glows near 2600 K, at a twentieth near 2200 K. Only for lamps the file says are filaments,
        // and not where emitters make the colour.
        const LampType lamp = binding.properties->lamp_type;
        if ((lamp == LampType::Tungsten || lamp == LampType::Halogen) && !has_additive && !has_rgb && level > 0.0) {
            const double rated = binding.properties->color_temperature >= 1000.0 ? binding.properties->color_temperature : 3200.0;
            const ColorRGB warm = color_temperature_rgb(std::max(rated * std::pow(clamp01(level), 0.42 / 3.4), 1200.0));
            color.r *= warm.r;
            color.g *= warm.g;
            color.b *= warm.b;
        }
        color.r *= filter.r;
        color.g *= filter.g;
        color.b *= filter.b;
        // Split what is left into a hue and how much light gets through.
        level *= normalise(color);
        if (level <= 0.0) color = ColorRGB();
        beam.color = color;
        beam.intensity = clamp01(level);
    }
}

void MotorAxis::configure(double range, double real_fade, double real_acceleration) {
    max_speed_ = 0.0;
    acceleration_ = 0.0;
    if (range <= 0.0 || real_fade <= 0.0) return;
    const double ramp = std::max(real_acceleration, 0.0);
    if (real_fade > 2.0 * ramp) {
        // Ramp up, cruise, ramp down: the whole move takes range / speed + ramp.
        max_speed_ = range / (real_fade - ramp);
        acceleration_ = ramp > 0.0 ? max_speed_ / ramp : 0.0;
    } else {
        // Too short to reach a cruise: accelerate for half the time, brake for the other half.
        max_speed_ = 2.0 * range / real_fade;
        acceleration_ = 4.0 * range / (real_fade * real_fade);
    }
}

void MotorAxis::reset(double position) {
    position_ = position;
    velocity_ = 0.0;
}

double MotorAxis::step(double target, double dt) {
    if (max_speed_ <= 0.0 || dt <= 0.0) {
        if (max_speed_ <= 0.0) {
            position_ = target;
            velocity_ = 0.0;
        }
        return position_;
    }
    const double error = target - position_;
    const double distance = std::fabs(error);
    const double direction = error < 0.0 ? -1.0 : 1.0;

    if (acceleration_ <= 0.0) {
        velocity_ = direction * max_speed_;
    } else {
        // The fastest speed from which the axis can still stop on the target, braking in steps
        // of this size. The continuous formula sqrt(2ad) would arrive with speed left over.
        const double half_step = 0.5 * acceleration_ * dt;
        const double stopping = std::sqrt(half_step * half_step + 2.0 * acceleration_ * distance) - half_step;
        const double wanted = direction * std::min(max_speed_, stopping);
        const double change = wanted - velocity_;
        const double limit = acceleration_ * dt;
        velocity_ += change < -limit ? -limit : (change > limit ? limit : change);
    }

    const double travel = velocity_ * dt;
    if (travel * direction >= distance) {
        position_ = target;
        velocity_ = 0.0;
    } else {
        position_ += travel;
    }
    return position_;
}

}  // namespace viz

namespace viz {

double strobe_level(StrobeShape shape, double phase, double chance) {
    phase = phase - std::floor(phase);
    const bool random = shape == StrobeShape::Random || shape == StrobeShape::RandomPulse || shape == StrobeShape::RandomRampDown ||
                        shape == StrobeShape::RandomRampUp;
    if (random && chance >= 0.5) return 0.0;    // this cycle stays dark
    switch (shape) {
        case StrobeShape::Square:
        case StrobeShape::Random:
            return phase < 0.5 ? 1.0 : 0.0;
        case StrobeShape::Pulse:
        case StrobeShape::RandomPulse:
            return phase < 0.2 ? 1.0 : 0.0;
        case StrobeShape::RampDown:
        case StrobeShape::RandomRampDown:
            return 1.0 - phase;    // snaps open, fades shut
        case StrobeShape::RampUp:
        case StrobeShape::RandomRampUp:
            return phase;          // fades up, snaps shut
    }
    return 1.0;
}

ColorRGB wheel_color_at(const Wheel& wheel, double turns) {
    const size_t count = wheel.slots.size();
    if (count == 0 || !std::isfinite(turns)) return ColorRGB{};
    auto glass = [&wheel](size_t slot) {
        const ColorRGB color = to_linear_srgb(wheel.slots[slot].color);
        return ColorRGB{clamp01(color.r), clamp01(color.g), clamp01(color.b)};
    };
    const double place = (turns - std::floor(turns)) * static_cast<double>(count);
    const size_t slot = std::min(static_cast<size_t>(place), count - 1);
    const double within = place - static_cast<double>(slot);
    const ColorRGB here = glass(slot);
    if (within <= 0.9) return here;
    const ColorRGB next = glass((slot + 1) % count);
    const double share = (within - 0.9) / 0.1;    // 0 to 1 across the last tenth
    return ColorRGB{here.r + (next.r - here.r) * share, here.g + (next.g - here.g) * share, here.b + (next.b - here.b) * share};
}

bool BeamState::gate_open() const {
    for (const GateLayer& layer : layers) {
        if (!layer.wheel) continue;
        if (layer.slot == 0) return false;    // a turning wheel: something is passing through
        if (static_cast<size_t>(layer.slot) <= layer.wheel->slots.size() && !layer.wheel->slots[static_cast<size_t>(layer.slot - 1)].media_file.empty()) {
            return false;
        }
    }
    for (const PrismState& prism : prisms) {
        if (prism.slot) return false;
    }
    if (iris < 0.999 || iris_hz > 0.0 || frost > 0.001 || frost_hz > 0.0 || defocus > 0.001) return false;
    for (const BladeState& blade : blades) {
        if (blade.present && (blade.a > 0.0 || (blade.two_ends && blade.b > 0.0))) return false;
    }
    return true;
}

WheelPlace wheel_place_at(const Wheel& wheel, double turns) {
    WheelPlace place;
    const size_t count = wheel.slots.size();
    if (count == 0 || !std::isfinite(turns)) return place;
    const double along = (turns - std::floor(turns)) * static_cast<double>(count);
    const double nearest = std::floor(along + 0.5);
    place.slot = static_cast<int>(static_cast<size_t>(nearest) % count) + 1;
    place.offset = along - nearest;
    return place;
}

std::vector<PrismImage> prism_images(const WheelSlot& slot) {
    std::vector<PrismImage> images;
    for (const PrismFacet& facet : slot.facets) {
        const auto& m = facet.rotation;
        PrismImage image;
        const bool in_row = m[2][0] != 0.0 || m[2][1] != 0.0;
        image.x = in_row ? m[2][0] : m[0][2];
        image.y = in_row ? m[2][1] : m[1][2];
        image.scale_x = std::hypot(m[0][0], m[0][1]);
        image.scale_y = std::hypot(m[1][0], m[1][1]);
        if (!std::isfinite(image.x) || !std::isfinite(image.y) || !std::isfinite(image.scale_x) || !std::isfinite(image.scale_y)) continue;
        image.scale_x = image.scale_x > 1e-3 ? std::min(image.scale_x, 20.0) : 1.0;
        image.scale_y = image.scale_y > 1e-3 ? std::min(image.scale_y, 20.0) : 1.0;
        ColorRGB tint = to_linear_srgb(facet.color);
        if (normalise(tint) > 0.0) image.color = tint;
        images.push_back(image);
    }
    if (images.empty()) {
        for (int k = 0; k < 3; ++k) {
            const double angle = (90.0 + 120.0 * k) * 3.14159265358979323846 / 180.0;
            PrismImage image;
            image.x = 1.1 * std::cos(angle);
            image.y = 1.1 * std::sin(angle);
            images.push_back(image);
        }
    }
    return images;
}

void apply_barn_doors(FixtureState& state, const BarnDoors& doors) {
    if (doors.empty()) return;
    for (BeamState& beam : state.beams) {
        bool framed = false;
        for (const BladeState& blade : beam.blades) framed = framed || blade.present;
        if (framed) continue;
        for (int leaf = 0; leaf < 4; ++leaf) {
            beam.blades[leaf].present = doors.cut[leaf] > 0.0;
            beam.blades[leaf].two_ends = false;
            beam.blades[leaf].a = std::clamp(doors.cut[leaf], 0.0, 1.0);
            beam.blades[leaf].degrees = 0.0;
        }
        beam.shaper_degrees = doors.degrees;
    }
}

BladeEdge blade_edge(int blade, const BladeState& state, double shaper_degrees) {
    static const double outward[4][2] = {{0.0, 1.0}, {1.0, 0.0}, {0.0, -1.0}, {-1.0, 0.0}};
    const double ox = outward[blade & 3][0];
    const double oy = outward[blade & 3][1];
    const double lx = oy;    // along the blade's edge
    const double ly = -ox;
    double nx = ox;
    double ny = oy;
    double distance = 2.0;    // well clear of the beam
    const double a = state.a;
    const double b = state.two_ends ? state.b : state.a;
    if (state.present && (a > 0.0 || b > 0.0)) {
        if (state.two_ends) {
            // The edge runs from one end of the blade, a in, to the other, b in.
            const double height_a = 1.0 - 2.0 * a;
            const double delta = (1.0 - 2.0 * b) - height_a;
            nx = 2.0 * ox - delta * lx;
            ny = 2.0 * oy - delta * ly;
            const double length = std::hypot(nx, ny);
            nx /= length;
            ny /= length;
            distance = nx * (-lx + height_a * ox) + ny * (-ly + height_a * oy);
        } else {
            // The edge passes a in on the blade's own line, turned about that point.
            const double turn = state.degrees * 3.14159265358979323846 / 180.0;
            nx = ox * std::cos(turn) - oy * std::sin(turn);
            ny = ox * std::sin(turn) + oy * std::cos(turn);
            distance = (1.0 - 2.0 * a) * std::cos(turn);
        }
    }
    const double all = shaper_degrees * 3.14159265358979323846 / 180.0;
    BladeEdge edge;
    edge.nx = nx * std::cos(all) - ny * std::sin(all);
    edge.ny = nx * std::sin(all) + ny * std::cos(all);
    edge.distance = distance;
    return edge;
}

}  // namespace viz
