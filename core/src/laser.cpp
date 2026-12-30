#include "vizcore/laser.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string>

namespace viz {

namespace {

constexpr double kPi = 3.14159265358979323846;

struct Point {
    double x, y;
};

const char* const kNames[kLaserPatterns] = {"Beam", "Fan", "Sheet", "Circle", "Square", "Triangle", "Star", "Cross", "Wave", "Spiral", "Grid", "Rain"};

// A pattern as lines, each corner to corner within -1 to 1 both ways; none for those that are only beams.
std::vector<std::vector<Point>> lines_of(LaserPattern pattern, double phase, bool& closed) {
    closed = false;
    std::vector<Point> line;
    switch (pattern) {
        case LaserPattern::Fan:
        case LaserPattern::Sheet:
            return {{{-1, 0}, {1, 0}}};
        case LaserPattern::Circle:
            closed = true;
            for (int k = 0; k <= 72; ++k) line.push_back({std::cos(2 * kPi * k / 72), std::sin(2 * kPi * k / 72)});
            return {line};
        case LaserPattern::Square:
            closed = true;
            return {{{-1, -1}, {1, -1}, {1, 1}, {-1, 1}, {-1, -1}}};
        case LaserPattern::Triangle:
            closed = true;
            for (int k = 0; k <= 3; ++k) line.push_back({std::sin(2 * kPi * k / 3), std::cos(2 * kPi * k / 3)});
            return {line};
        case LaserPattern::Star:
            closed = true;
            for (int k = 0; k <= 10; ++k) {
                const double out = k % 2 ? 0.42 : 1.0;
                line.push_back({out * std::sin(2 * kPi * k / 10), out * std::cos(2 * kPi * k / 10)});
            }
            return {line};
        case LaserPattern::Cross:
            return {{{-1, 0}, {1, 0}}, {{0, -1}, {0, 1}}};
        case LaserPattern::Wave:
            for (int k = 0; k <= 64; ++k) {
                const double x = -1.0 + 2.0 * k / 64;
                line.push_back({x, std::sin(2 * kPi * (0.75 * x - phase))});
            }
            return {line};
        case LaserPattern::Spiral:
            for (int k = 0; k <= 120; ++k) {
                const double t = k / 120.0;
                line.push_back({t * std::cos(2 * kPi * 2.5 * t), t * std::sin(2 * kPi * 2.5 * t)});
            }
            return {line};
        default:
            return {};
    }
}

// The same number, from 0 to 1, every time it is asked for the same two.
double chance(int one, int other) {
    uint32_t h = static_cast<uint32_t>(one) * 0x9E3779B1u ^ static_cast<uint32_t>(other) * 0x85EBCA77u;
    h ^= h >> 15;
    h *= 0x2C1B3C6Du;
    h ^= h >> 12;
    h *= 0x297A2D39u;
    h ^= h >> 15;
    return static_cast<double>(h & 0xFFFFFF) / static_cast<double>(0x1000000);
}

ColorRGB rainbow(double turn) {
    turn -= std::floor(turn);
    auto part = [turn](double at) { return std::clamp(std::fabs(std::fmod(turn + at, 1.0) * 6.0 - 3.0) - 1.0, 0.0, 1.0); };
    return ColorRGB{part(0.0), part(2.0 / 3.0), part(1.0 / 3.0)};
}

}  // namespace

const char* to_string(LaserPattern pattern) { return kNames[static_cast<int>(pattern)]; }

LaserPattern laser_pattern(std::string_view name) {
    std::string low;
    for (const char c : name) low += static_cast<char>(c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c);
    struct Word {
        const char* text;
        LaserPattern pattern;
    };
    static const Word words[] = {
        {"liquid sky", LaserPattern::Sheet}, {"sheet", LaserPattern::Sheet},   {"line", LaserPattern::Sheet},       {"circle", LaserPattern::Circle},
        {"cone", LaserPattern::Circle},      {"tunnel", LaserPattern::Circle}, {"square", LaserPattern::Square},    {"rectangle", LaserPattern::Square},
        {"triangle", LaserPattern::Triangle}, {"star", LaserPattern::Star},    {"cross", LaserPattern::Cross},      {"wave", LaserPattern::Wave},
        {"sine", LaserPattern::Wave},        {"spiral", LaserPattern::Spiral}, {"grid", LaserPattern::Grid},        {"dots", LaserPattern::Grid},
        {"matrix", LaserPattern::Grid},      {"rain", LaserPattern::Rain},     {"starfield", LaserPattern::Rain},   {"fan", LaserPattern::Fan},
    };
    // The longest word that is in it: "starfield" is no star.
    const Word* best = nullptr;
    for (const Word& word : words) {
        if (low.find(word.text) != std::string::npos && (!best || std::string_view(word.text).size() > std::string_view(best->text).size())) best = &word;
    }
    return best ? best->pattern : LaserPattern::Beam;
}

double laser_lumens(const LaserProperties& laser) {
    if (laser.rgb) return laser.watts * 230.0;
    // The eye's sensitivity by daylight, as one bell: within a tenth of the standard's between 480 and 650 nm.
    const double off = laser.wavelength / 1000.0 - 0.559;
    return laser.watts * 683.0 * std::min(1.0, 1.019 * std::exp(-285.4 * off * off));
}

ColorRGB wavelength_rgb(double nm) {
    // The CIE 1931 colour matching functions as a few bells (Wyman, Sloan and Shirley, 2013).
    auto bell = [nm](double middle, double left, double right) {
        const double t = (nm - middle) * (nm < middle ? left : right);
        return std::exp(-0.5 * t * t);
    };
    const double X = 0.362 * bell(442.0, 0.0624, 0.0374) + 1.056 * bell(599.8, 0.0264, 0.0323) - 0.065 * bell(501.1, 0.0490, 0.0382);
    const double Y = 0.821 * bell(568.8, 0.0213, 0.0247) + 0.286 * bell(530.9, 0.0613, 0.0322);
    const double Z = 1.217 * bell(437.0, 0.0845, 0.0278) + 0.681 * bell(459.0, 0.0385, 0.0725);
    const double sum = X + Y + Z;
    if (sum < 1e-9) return ColorRGB();
    ColorCIE at;
    at.x = X / sum;
    at.y = Y / sum;
    at.Y = 100.0;
    ColorRGB rgb = to_linear_srgb(at);
    rgb = ColorRGB{std::max(rgb.r, 0.0), std::max(rgb.g, 0.0), std::max(rgb.b, 0.0)};    // no screen shows a pure colour: the nearest it can
    const double most = std::max({rgb.r, rgb.g, rgb.b});
    return most > 0.0 ? ColorRGB{rgb.r / most, rgb.g / most, rgb.b / most} : ColorRGB();
}

LaserLook laser_look(const BeamState& beam, const LaserProperties& laser, double turned, double phase, double rainbow_phase) {
    LaserLook look;
    const GateLayer& layer = beam.layers[0];
    if (layer.wheel && layer.slot >= 1 && static_cast<size_t>(layer.slot) <= layer.wheel->slots.size()) {
        look.pattern = laser_pattern(layer.wheel->slots[static_cast<size_t>(layer.slot - 1)].name);
    }
    // The zoom is the pattern's size across, within what the scanners reach; up it is less where they reach less.
    const double size = std::min(beam.beam_angle, std::max(laser.scan_pan, 0.5));
    const double upright = laser.scan_pan > 0.0 ? std::min(laser.scan_tilt / laser.scan_pan, 1.0) : 1.0;
    look.half_x = size * 0.5 * beam.laser.width;
    look.half_y = size * 0.5 * beam.laser.height * upright;
    look.x = beam.laser.x;
    look.y = beam.laser.y;
    look.degrees = layer.degrees + turned;
    look.beams = std::clamp(static_cast<int>(std::lround(beam.laser.beams)), 0, 64);
    if (look.pattern == LaserPattern::Fan && look.beams == 0) look.beams = 8;
    look.phase = phase;
    look.rainbow = beam.laser.color_effect > 0.5;
    look.rainbow_phase = rainbow_phase;
    look.draw = std::clamp(beam.laser.draw, 0.0, 1.0);
    look.color = beam.color;
    if (!laser.rgb) {
        const ColorRGB own = wavelength_rgb(laser.wavelength);
        look.color = ColorRGB{beam.color.r * own.r, beam.color.g * own.g, beam.color.b * own.b};
    }
    return look;
}

std::vector<LaserStroke> laser_strokes(const LaserLook& look, double step) {
    std::vector<LaserStroke> out;
    step = std::max(step, 0.05);
    const double c = std::cos(look.degrees * kPi / 180.0), s = std::sin(look.degrees * kPi / 180.0);
    auto place = [&](Point p) {
        const double x = p.x * look.half_x, y = p.y * look.half_y;
        return Point{x * c - y * s + look.x, x * s + y * c + look.y};
    };
    auto colour = [&](double along) {
        if (!look.rainbow) return look.color;
        const ColorRGB part = rainbow(along - look.rainbow_phase);
        const double level = std::max({look.color.r, look.color.g, look.color.b});
        return ColorRGB{part.r * level, part.g * level, part.b * level};
    };
    auto dots = [&](const std::vector<Point>& points) {
        // Drawn in part: the first of them.
        const size_t count = std::min(points.size(), static_cast<size_t>(std::ceil(look.draw * static_cast<double>(points.size()) - 1e-9)));
        for (size_t k = 0; k < count; ++k) {
            LaserStroke dot;
            dot.dot = true;
            const Point at = place(points[k]);
            dot.x0 = dot.x1 = at.x;
            dot.y0 = dot.y1 = at.y;
            dot.share = 1.0 / static_cast<double>(count);
            dot.color = colour(points.size() > 1 ? static_cast<double>(k) / static_cast<double>(points.size()) : 0.0);
            out.push_back(dot);
        }
    };

    if (look.pattern == LaserPattern::Beam) {
        dots({{0, 0}});
        return out;
    }
    if (look.pattern == LaserPattern::Grid) {
        const int side = look.beams > 0 ? std::clamp(look.beams, 2, 12) : 5;
        std::vector<Point> points;
        for (int row = 0; row < side; ++row) {
            for (int k = 0; k < side; ++k) points.push_back({-1.0 + 2.0 * k / (side - 1), 1.0 - 2.0 * row / (side - 1)});
        }
        dots(points);
        return out;
    }
    if (look.pattern == LaserPattern::Rain) {
        // Beams that each stand a while in one place and then in another, not all at once.
        const int count = look.beams > 0 ? look.beams : 24;
        std::vector<Point> points;
        for (int k = 0; k < count; ++k) {
            const int stay = static_cast<int>(std::floor(look.phase + chance(k, -1)));
            points.push_back({chance(k, 2 * stay) * 2.0 - 1.0, chance(k, 2 * stay + 1) * 2.0 - 1.0});
        }
        dots(points);
        return out;
    }

    bool closed = false;
    const std::vector<std::vector<Point>> lines = lines_of(look.pattern, look.phase, closed);
    // As it lies: every line's corners in degrees, and how long it all is.
    std::vector<std::vector<Point>> placed;
    double total = 0.0;
    for (const std::vector<Point>& line : lines) {
        std::vector<Point> corners;
        for (const Point& corner : line) corners.push_back(place(corner));
        for (size_t k = 1; k < corners.size(); ++k) total += std::hypot(corners[k].x - corners[k - 1].x, corners[k].y - corners[k - 1].y);
        placed.push_back(std::move(corners));
    }
    if (total < 0.05) {    // drawn so small that it is a beam
        dots({{0, 0}});
        return out;
    }
    if (look.beams > 0) {
        // Single beams evenly along it: a line has one at each end, a ring none twice.
        const int count = look.beams;
        const double gap = count > 1 ? total / (closed ? count : count - 1) : 0.0;
        const int shown = std::min(count, static_cast<int>(std::ceil(look.draw * count - 1e-9)));
        for (int k = 0; k < shown; ++k) {
            double left = count > 1 ? gap * k : total * 0.5;
            Point at = placed.back().back();
            bool found = false;
            for (const std::vector<Point>& line : placed) {
                for (size_t n = 1; n < line.size() && !found; ++n) {
                    const double length = std::hypot(line[n].x - line[n - 1].x, line[n].y - line[n - 1].y);
                    if (left <= length + 1e-9) {
                        const double t = length > 0.0 ? left / length : 0.0;
                        at = {line[n - 1].x + (line[n].x - line[n - 1].x) * t, line[n - 1].y + (line[n].y - line[n - 1].y) * t};
                        found = true;
                    }
                    left -= length;
                }
                if (found) break;
            }
            LaserStroke dot;
            dot.dot = true;
            dot.x0 = dot.x1 = at.x;
            dot.y0 = dot.y1 = at.y;
            dot.share = 1.0 / shown;
            dot.color = colour(static_cast<double>(k) / count);
            out.push_back(dot);
        }
        return out;
    }
    const double wanted = total * look.draw;
    if (wanted < 1e-6) return out;
    if (look.rainbow) step = std::min(step, total / 36.0);
    double done = 0.0;
    for (const std::vector<Point>& line : placed) {
        for (size_t n = 1; n < line.size() && done < wanted - 1e-9; ++n) {
            const double length = std::hypot(line[n].x - line[n - 1].x, line[n].y - line[n - 1].y);
            if (length <= 0.0) continue;
            const double use = std::min(length, wanted - done);
            const int cuts = std::max(1, static_cast<int>(std::ceil(use / step - 1e-9)));
            for (int k = 0; k < cuts; ++k) {
                const double from = use * k / cuts / length, to = use * (k + 1) / cuts / length;
                LaserStroke stroke;
                stroke.x0 = line[n - 1].x + (line[n].x - line[n - 1].x) * from;
                stroke.y0 = line[n - 1].y + (line[n].y - line[n - 1].y) * from;
                stroke.x1 = line[n - 1].x + (line[n].x - line[n - 1].x) * to;
                stroke.y1 = line[n - 1].y + (line[n].y - line[n - 1].y) * to;
                stroke.share = use / cuts / wanted;
                stroke.color = colour((done + use * (k + 0.5) / cuts) / total);
                out.push_back(stroke);
            }
            done += use;
        }
    }
    return out;
}

}  // namespace viz
