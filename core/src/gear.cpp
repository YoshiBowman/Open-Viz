#include "gear.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

namespace viz {
namespace gear {

namespace {

constexpr double kTurn = 6.28318530717958647692;

struct P {
    double x = 0, y = 0, z = 0;
};
P operator+(P a, P b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
P operator-(P a, P b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
P operator*(P a, double k) { return {a.x * k, a.y * k, a.z * k}; }
double dotted(P a, P b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
P crossed(P a, P b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
double long_(P a) { return std::sqrt(dotted(a, a)); }
P one(P a, P otherwise = {0, 0, 1}) {
    const double l = long_(a);
    return l > 1e-12 ? a * (1.0 / l) : otherwise;
}

// Where a part sits: its origin and its three axes, square to each other.
struct Spot {
    P o;
    P x{1, 0, 0}, y{0, 1, 0}, z{0, 0, 1};
    P at(double a, double b, double c) const { return o + x * a + y * b + z * c; }
    P way(double a, double b, double c) const { return x * a + y * b + z * c; }
    Spot moved(double a, double b, double c) const {
        Spot s = *this;
        s.o = at(a, b, c);
        return s;
    }
    // Turned about one of its own axes, degrees, by the right-hand rule.
    Spot turned(char axis, double degrees) const {
        const double c = std::cos(degrees * kTurn / 360.0), s = std::sin(degrees * kTurn / 360.0);
        Spot t = *this;
        if (axis == 'x') t.y = y * c + z * s, t.z = z * c - y * s;
        if (axis == 'y') t.z = z * c + x * s, t.x = x * c - z * s;
        if (axis == 'z') t.x = x * c + y * s, t.y = y * c - x * s;
        return t;
    }
};

// A mesh being made, in whatever material is in hand.
struct Maker {
    Mesh mesh;
    uint32_t wearing = 0;

    uint32_t material(const char* name, float r, float g, float b, float rough = 0.65f, float metal = 0.0f) {
        MeshMaterial made;
        made.name = name;
        made.color[0] = r, made.color[1] = g, made.color[2] = b;
        made.roughness = rough;
        made.metallic = metal;
        mesh.materials.push_back(made);
        return wearing = static_cast<uint32_t>(mesh.materials.size() - 1);
    }
    uint32_t material(const char* name, const float c[3], float rough = 0.65f, float metal = 0.0f) { return material(name, c[0], c[1], c[2], rough, metal); }

    uint32_t point(P p, P n) {
        n = one(n);
        mesh.positions.insert(mesh.positions.end(), {static_cast<float>(p.x), static_cast<float>(p.y), static_cast<float>(p.z)});
        mesh.normals.insert(mesh.normals.end(), {static_cast<float>(n.x), static_cast<float>(n.y), static_cast<float>(n.z)});
        return static_cast<uint32_t>(mesh.vertex_count() - 1);
    }
    void triangle(uint32_t a, uint32_t b, uint32_t c) {
        mesh.triangles.insert(mesh.triangles.end(), {a, b, c});
        mesh.triangle_material.push_back(wearing);
    }
    // Four corners, anticlockwise seen from outside.
    void face(P a, P b, P c, P d) {
        const P n = crossed(c - a, d - b);
        const uint32_t k = point(a, n);
        point(b, n), point(c, n), point(d, n);
        triangle(k, k + 1, k + 2);
        triangle(k, k + 2, k + 3);
    }
    // `width` by `depth` about the spot's origin and `height` up from it; the top may be of another size and set back.
    void block(const Spot& s, double width, double depth, double height, double top_width = -1, double top_depth = -1, double back = 0.0) {
        const double w = width / 2, d = depth / 2, tw = (top_width < 0 ? width : top_width) / 2, td = (top_depth < 0 ? depth : top_depth) / 2;
        const P a[4] = {s.at(-w, -d, 0), s.at(w, -d, 0), s.at(w, d, 0), s.at(-w, d, 0)};
        const P b[4] = {s.at(-tw, back - td, height), s.at(tw, back - td, height), s.at(tw, back + td, height), s.at(-tw, back + td, height)};
        for (int k = 0; k < 4; ++k) face(a[k], a[(k + 1) % 4], b[(k + 1) % 4], b[k]);
        face(b[0], b[1], b[2], b[3]);
        face(a[3], a[2], a[1], a[0]);
    }
    // A round thing about the spot's Z: rings of (radius, height), smooth between those less than a sharp angle apart, closed at both ends.
    void turned(const Spot& s, const std::vector<std::pair<double, double>>& rings, int sides = 24) {
        for (size_t r = 0; r + 1 < rings.size(); ++r) {
            const double dr = rings[r + 1].first - rings[r].first, dz = rings[r + 1].second - rings[r].second;
            if (std::hypot(dr, dz) < 1e-9) continue;
            uint32_t first = 0;
            for (int end = 0; end < 2; ++end) {
                // The normal of this band, or shared with its neighbour where the two run on smoothly.
                double nr = dz, nz = -dr;
                const size_t other = end == 0 ? r - 1 : r + 1;
                if ((end == 0 && r > 0) || (end == 1 && r + 2 < rings.size())) {
                    const double or_ = rings[other + 1].first - rings[other].first, oz = rings[other + 1].second - rings[other].second;
                    const double l = std::hypot(dr, dz), ol = std::hypot(or_, oz);
                    if (ol > 1e-9 && (dr * or_ + dz * oz) / (l * ol) > 0.76) nr = dz / l + oz / ol, nz = -(dr / l + or_ / ol);
                }
                const auto& ring = rings[r + static_cast<size_t>(end)];
                for (int k = 0; k <= sides; ++k) {
                    const double c = std::cos(kTurn * k / sides), i = std::sin(kTurn * k / sides);
                    const uint32_t made = point(s.at(ring.first * c, ring.first * i, ring.second), s.way(nr * c, nr * i, nz));
                    if (end == 0 && k == 0) first = made;
                }
            }
            const uint32_t row = static_cast<uint32_t>(sides) + 1;
            for (uint32_t k = 0; k + 1 < row; ++k) {
                if (rings[r].first > 1e-9) triangle(first + k, first + k + 1, first + row + k + 1);
                if (rings[r + 1].first > 1e-9) triangle(first + k, first + row + k + 1, first + row + k);
            }
        }
        for (int end = 0; end < 2; ++end) {
            const auto& ring = end == 0 ? rings.front() : rings.back();
            if (ring.first <= 1e-9) continue;
            const P n = s.way(0, 0, end == 0 ? -1 : 1);
            const uint32_t middle = point(s.at(0, 0, ring.second), n);
            for (int k = 0; k <= sides; ++k) point(s.at(ring.first * std::cos(kTurn * k / sides), ring.first * std::sin(kTurn * k / sides), ring.second), n);
            for (uint32_t k = 1; k <= static_cast<uint32_t>(sides); ++k) {
                if (end == 0) triangle(middle, middle + k + 1, middle + k);
                else triangle(middle, middle + k, middle + k + 1);
            }
        }
    }
    void rod(P from, P to, double diameter, int sides = 10) { turned(along(from, to), {{diameter / 2, 0}, {diameter / 2, long_(to - from)}}, sides); }

    // The spot at `from` whose Z looks at `to`.
    static Spot along(P from, P to) {
        Spot s;
        s.o = from;
        s.z = one(to - from);
        s.x = one(crossed(std::fabs(s.z.z) > 0.9 ? P{0, 1, 0} : P{0, 0, 1}, s.z), {1, 0, 0});
        s.y = crossed(s.z, s.x);
        return s;
    }

    // A limb: a round body through places, each with a radius across and one deep (the second along `deep` as nearly as it
    // goes square to the limb), its ends rounded.
    struct Joint {
        P at;
        double across = 0.02, deep = 0.02;
    };
    void limb(const std::vector<Joint>& joints, P deep = {0, 1, 0}, int sides = 14, bool round_ends = true) {
        struct Ring {
            P at, a, b;    // its middle and its two half axes
            P run;         // the way the limb runs there
        };
        std::vector<Ring> rings;
        const size_t n = joints.size();
        for (size_t k = 0; k < n; ++k) {
            const P run = one((k + 1 < n ? one(joints[k + 1].at - joints[k].at) : P{0, 0, 0}) + (k > 0 ? one(joints[k].at - joints[k - 1].at) : P{0, 0, 0}));
            P b = deep - run * dotted(deep, run);
            if (long_(b) < 0.05) b = P{1, 0, 0} - run * run.x;
            b = one(b);
            const P a = crossed(b, run);
            const auto put = [&](double shift, double share) { rings.push_back({joints[k].at + run * shift, a * (joints[k].across * share), b * (joints[k].deep * share), run}); };
            const double bulge = std::min(joints[k].across, joints[k].deep);
            if (k == 0 && round_ends) put(-bulge * 0.95, 0.3), put(-bulge * 0.7, 0.71);
            put(0, 1);
            if (k + 1 == n && round_ends) put(bulge * 0.7, 0.71), put(bulge * 0.95, 0.3);
        }
        const uint32_t first = static_cast<uint32_t>(mesh.vertex_count()), row = static_cast<uint32_t>(sides);
        for (size_t r = 0; r < rings.size(); ++r) {
            const Ring &before = rings[r > 0 ? r - 1 : 0], &after = rings[std::min(r + 1, rings.size() - 1)];
            for (int k = 0; k < sides; ++k) {
                const double c = std::cos(kTurn * k / sides), s = std::sin(kTurn * k / sides);
                const P length = (after.at + after.a * c + after.b * s) - (before.at + before.a * c + before.b * s);
                const P round = rings[r].a * -s + rings[r].b * c;
                P normal = crossed(round, length);
                const P out = rings[r].a * c + rings[r].b * s;
                if (dotted(normal, out) < 0.0) normal = out;    // a tight bend's inner side
                point(rings[r].at + out, normal);
            }
        }
        for (uint32_t r = 0; r + 1 < rings.size(); ++r) {
            for (uint32_t k = 0; k < row; ++k) {
                const uint32_t a = first + r * row + k, b = first + r * row + (k + 1) % row;
                triangle(a, b, b + row);
                triangle(a, b + row, a + row);
            }
        }
        for (int end = 0; end < 2; ++end) {
            const Ring& ring = end == 0 ? rings.front() : rings.back();
            const P way = end == 0 ? ring.run * -1.0 : ring.run;
            const uint32_t middle = point(ring.at, way);
            for (int k = 0; k < sides; ++k) point(ring.at + ring.a * std::cos(kTurn * k / sides) + ring.b * std::sin(kTurn * k / sides), way);
            for (uint32_t k = 0; k < row; ++k) {
                if (end == 0) triangle(middle, middle + 1 + (k + 1) % row, middle + 1 + k);
                else triangle(middle, middle + 1 + k, middle + 1 + (k + 1) % row);
            }
        }
    }
    // An egg: half its size along each of the spot's axes.
    void egg(const Spot& s, double rx, double ry, double rz, int sides = 16, int rows = 10, double from = -1.0, double to = 1.0) {
        const uint32_t first = static_cast<uint32_t>(mesh.vertex_count()), row = static_cast<uint32_t>(sides) + 1;
        const double low = std::asin(from), high = std::asin(to);
        for (int r = 0; r <= rows; ++r) {
            const double lat = low + (high - low) * r / rows;
            for (int k = 0; k <= sides; ++k) {
                const double c = std::cos(lat) * std::cos(kTurn * k / sides), i = std::cos(lat) * std::sin(kTurn * k / sides), u = std::sin(lat);
                point(s.at(rx * c, ry * i, rz * u), s.way(c / rx, i / ry, u / rz));
            }
        }
        for (uint32_t r = 0; r < static_cast<uint32_t>(rows); ++r) {
            for (uint32_t k = 0; k + 1 < row; ++k) {
                const uint32_t a = first + r * row + k;
                triangle(a, a + 1, a + row + 1);
                triangle(a, a + row + 1, a + row);
            }
        }
    }
    // A flat plate of any outline (anticlockwise seen from the spot's +Z), from its Z 0 to `thick`.
    void plate(const Spot& s, const std::vector<std::array<double, 2>>& outline, double thick) {
        const int n = static_cast<int>(outline.size());
        const auto turn = [&](int a, int b, int c) {
            const auto &p = outline[static_cast<size_t>(a)], &q = outline[static_cast<size_t>(b)], &r = outline[static_cast<size_t>(c)];
            return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
        };
        std::vector<int> left(static_cast<size_t>(n));
        for (int k = 0; k < n; ++k) left[static_cast<size_t>(k)] = k;
        std::vector<std::array<int, 3>> pieces;
        for (int guard = 0; left.size() > 2 && guard < n * n; ++guard) {
            const size_t m = left.size(), k = static_cast<size_t>(guard) % m;
            const int a = left[(k + m - 1) % m], b = left[k], c = left[(k + 1) % m];
            if (m > 3 && turn(a, b, c) <= 1e-12) continue;
            const bool clear = std::none_of(left.begin(), left.end(), [&](int p) { return p != a && p != b && p != c && turn(a, b, p) >= 0 && turn(b, c, p) >= 0 && turn(c, a, p) >= 0; });
            if (!clear) continue;
            pieces.push_back({a, b, c});
            left.erase(left.begin() + static_cast<std::ptrdiff_t>(k));
            guard = -1;
        }
        for (int side = 0; side < 2; ++side) {
            const uint32_t first = static_cast<uint32_t>(mesh.vertex_count());
            for (const auto& p : outline) point(s.at(p[0], p[1], side ? thick : 0), s.way(0, 0, side ? 1 : -1));
            for (const auto& t : pieces) {
                const uint32_t a = first + static_cast<uint32_t>(t[0]), b = first + static_cast<uint32_t>(t[1]), c = first + static_cast<uint32_t>(t[2]);
                if (side) triangle(a, b, c);
                else triangle(a, c, b);
            }
        }
        for (int k = 0; k < n; ++k) {
            const auto &p = outline[static_cast<size_t>(k)], &q = outline[static_cast<size_t>((k + 1) % n)];
            face(s.at(p[0], p[1], 0), s.at(q[0], q[1], 0), s.at(q[0], q[1], thick), s.at(p[0], p[1], thick));
        }
    }

    // Three feet round an upright.
    void tripod(P foot, double height, double reach, double thick = 0.02) {
        rod(foot + P{0, 0, 0.12}, foot + P{0, 0, height}, thick);
        for (int k = 0; k < 3; ++k) {
            const double a = kTurn * (k + 0.25) / 3;
            rod(foot + P{0, 0, 0.32}, foot + P{reach * std::cos(a), reach * std::sin(a), 0.01}, thick * 0.8, 8);
        }
    }
    void cymbal(P at, double diameter, double lean_x, double lean_y) {
        Spot s;
        s.o = at;
        s = s.turned('x', lean_x).turned('y', lean_y);
        turned(s, {{diameter / 2, 0.0}, {diameter * 0.12, 0.018}, {diameter * 0.09, 0.034}, {0.0, 0.042}}, 32);
    }
};

float soften(const SetPiece& piece, float otherwise) {
    return piece.finish == "matte" ? 0.9f : piece.finish == "satin" ? 0.45f : piece.finish == "gloss" ? 0.12f : piece.finish == "metal" ? 0.3f : otherwise;
}

struct Usual {
    const char* kind;
    double width, depth, height;
    float color[3];
};
const Usual kUsual[] = {
    {"drums", 2.0, 1.8, 1.45, {0.30f, 0.02f, 0.02f}},      {"piano", 2.65, 1.5, 1.75, {0.008f, 0.008f, 0.009f}}, {"keys", 1.3, 0.55, 0.98, {0.02f, 0.02f, 0.022f}},
    {"amp", 0.66, 0.28, 0.56, {0.015f, 0.015f, 0.015f}},   {"stack", 0.76, 0.36, 1.06, {0.015f, 0.015f, 0.015f}}, {"mic", 0.27, 0.3, 1.6, {0.02f, 0.02f, 0.02f}},
    {"musicstand", 0.5, 0.45, 1.2, {0.015f, 0.015f, 0.015f}}, {"lectern", 0.65, 0.5, 1.18, {0.09f, 0.045f, 0.02f}}, {"wedge", 0.62, 0.48, 0.38, {0.015f, 0.015f, 0.015f}},
    {"linearray", 1.12, 0.75, 2.6, {0.015f, 0.015f, 0.015f}}, {"sub", 1.2, 0.85, 1.1, {0.015f, 0.015f, 0.015f}}, {"mixdesk", 1.7, 0.95, 1.2, {0.02f, 0.02f, 0.022f}},
    {"tv", 1.24, 0.6, 1.85, {0.012f, 0.012f, 0.012f}},     {"table", 1.83, 0.76, 0.74, {0.02f, 0.02f, 0.022f}},   {"chair", 0.48, 0.54, 0.88, {0.05f, 0.05f, 0.055f}},
    {"stool", 0.4, 0.4, 0.76, {0.09f, 0.045f, 0.02f}},     {"case", 1.2, 0.6, 0.85, {0.012f, 0.012f, 0.014f}},    {"barrier", 6.0, 1.15, 1.2, {0.42f, 0.43f, 0.45f}},
    {"cross", 1.5, 0.12, 2.6, {0.14f, 0.07f, 0.03f}},
};
const Usual* usual_of(std::string_view kind) {
    for (const Usual& entry : kUsual) {
        if (kind == entry.kind) return &entry;
    }
    return nullptr;
}

const float kChrome[3] = {0.6f, 0.6f, 0.62f}, kBrass[3] = {0.62f, 0.42f, 0.12f}, kIron[3] = {0.02f, 0.02f, 0.02f}, kGrille[3] = {0.03f, 0.03f, 0.03f};

// ---- the kit: whoever plays it sits upstage of it (+Y) and looks at the house

void drums(Maker& m, const SetPiece& piece) {
    m.material("rug", 0.05f, 0.012f, 0.012f, 0.95f);
    m.block(Spot(), 2.0, 1.8, 0.008);
    const uint32_t shell = m.material("shell", piece.color, soften(piece, 0.2f));
    const uint32_t chrome = m.material("chrome", kChrome, 0.25f, 1.0f);
    const uint32_t skin = m.material("head", 0.75f, 0.74f, 0.7f, 0.6f);
    const uint32_t brass = m.material("cymbal", kBrass, 0.3f, 1.0f);
    const uint32_t dark = m.material("black", kIron, 0.6f);
    // A drum standing on its lower rim: shell, two hoops, a head on top.
    const auto drum = [&](const Spot& s, double diameter, double deep) {
        m.wearing = shell;
        m.turned(s, {{diameter / 2, 0.0}, {diameter / 2, deep}}, 32);
        m.wearing = chrome;
        for (const double at : {0.0, deep - 0.012}) m.turned(s, {{diameter / 2 + 0.006, at}, {diameter / 2 + 0.006, at + 0.018}}, 32);
        for (int k = 0; k < 8; ++k) {
            const double a = kTurn * (k + 0.5) / 8, r = diameter / 2 + 0.008;
            m.rod(s.at(r * std::cos(a), r * std::sin(a), 0.01), s.at(r * std::cos(a), r * std::sin(a), deep), 0.012, 6);
        }
        m.wearing = skin;
        m.turned(s, {{diameter / 2 - 0.004, deep + 0.004}, {diameter / 2 - 0.004, deep + 0.009}}, 32);
    };
    Spot kick;
    kick.o = {0, 0.0, 0.29};
    kick = kick.turned('x', 90);    // its Z toward -Y, the house
    drum(kick.moved(0, 0, 0.0), 0.56, 0.44);
    m.wearing = dark;
    for (const double side : {-1.0, 1.0}) m.rod({side * 0.24, -0.36, 0.2}, {side * 0.36, -0.44, 0.01}, 0.014, 6);
    m.rod({0, 0.03, 0.02}, {0, 0.03, 0.26}, 0.012, 6);    // the pedal
    m.block(Spot().moved(0, 0.16, 0.012), 0.09, 0.28, 0.014);
    Spot tom;
    tom.o = {0.17, -0.12, 0.66};
    drum(tom.turned('x', 14).turned('y', 7), 0.255, 0.19);
    tom.o = {-0.17, -0.12, 0.66};
    drum(tom.turned('x', 14).turned('y', -7), 0.305, 0.21);
    Spot low;
    low.o = {-0.56, 0.22, 0.24};
    drum(low, 0.4, 0.38);
    Spot snare;
    snare.o = {0.3, 0.3, 0.54};
    drum(snare.turned('x', -4), 0.355, 0.14);
    m.wearing = chrome;
    for (int k = 0; k < 3; ++k) {
        const double a = kTurn * (k + 0.1) / 3;
        m.rod(low.at(0.206 * std::cos(a), 0.206 * std::sin(a), 0.22), low.at(0.23 * std::cos(a), 0.23 * std::sin(a), -0.23), 0.014, 6);
    }
    m.rod({0, -0.14, 0.55}, {0, -0.12, 0.76}, 0.025, 8);
    for (const double side : {-1.0, 1.0}) m.rod({0, -0.12, 0.74}, {side * 0.1, -0.12, 0.75}, 0.02, 6);
    m.tripod({0.3, 0.3, 0}, 0.54, 0.24);
    m.tripod({0.68, 0.2, 0}, 0.92, 0.24);
    m.tripod({0.62, -0.38, 0}, 1.26, 0.32);
    m.tripod({-0.5, -0.48, 0}, 1.34, 0.32);
    m.tripod({-0.78, -0.1, 0}, 0.98, 0.32);
    m.wearing = brass;
    m.cymbal({0.68, 0.2, 0.86}, 0.355, 0, 0);
    m.cymbal({0.68, 0.2, 0.835}, 0.355, 180, 0);
    m.cymbal({0.62, -0.38, 1.25}, 0.42, 16, 10);
    m.cymbal({-0.5, -0.48, 1.33}, 0.46, 16, -8);
    m.cymbal({-0.78, -0.1, 0.97}, 0.53, 10, -14);
    m.wearing = dark;    // the throne
    m.turned(Spot().moved(0.02, 0.68, 0.44), {{0.15, 0.0}, {0.17, 0.02}, {0.17, 0.06}, {0.14, 0.085}}, 24);
    m.wearing = chrome;
    m.tripod({0.02, 0.68, 0}, 0.45, 0.24, 0.026);
}

void keyboard(Maker& m, P left_front, double length, double deep, double top, bool toward_y) {
    // White keys and black ones over them, along X from `left_front`; the player on the +Y side, or not.
    const uint32_t ivory = m.material("ivory", 0.72f, 0.7f, 0.64f, 0.35f);
    const int whites = std::max(7, static_cast<int>(std::lround(length / 0.0235)));
    const double step = length / whites, sign = toward_y ? -1.0 : 1.0;
    for (int k = 0; k < whites; ++k) m.block(Spot().moved(left_front.x + (k + 0.5) * step, left_front.y + sign * deep / 2, top), step * 0.94, deep, 0.012);
    m.material("ebony", 0.006f, 0.006f, 0.006f, 0.3f);
    for (int k = 0; k + 1 < whites; ++k) {
        const int note = (toward_y ? whites - 1 - k - 1 : k) % 7;
        if (note == 2 || note == 6) continue;
        m.block(Spot().moved(left_front.x + (k + 1) * step, left_front.y + sign * deep * 0.68, top + 0.01), step * 0.55, deep * 0.6, 0.012);
    }
    m.wearing = ivory;
}

void keys(Maker& m, const SetPiece& piece) {
    m.material("body", piece.color, soften(piece, 0.45f));
    m.block(Spot().moved(0, 0, 0.86), 1.3, 0.36, 0.09);
    m.block(Spot().moved(0, -0.13, 0.95), 1.3, 0.1, 0.03);
    const uint32_t iron = m.material("stand", kIron, 0.5f, 0.4f);
    for (const double at : {-0.33, 0.33}) {
        m.rod({at, -0.26, 0.02}, {at, 0.17, 0.86}, 0.032, 8);
        m.rod({at, 0.26, 0.02}, {at, -0.17, 0.86}, 0.032, 8);
    }
    for (const double y : {-0.26, 0.26}) m.rod({-0.42, y, 0.018}, {0.42, y, 0.018}, 0.032, 8);
    for (const double y : {-0.17, 0.17}) m.rod({-0.38, y, 0.85}, {0.38, y, 0.85}, 0.026, 8);
    m.rod({-0.33, 0, 0.44}, {0.33, 0, 0.44}, 0.024, 8);
    m.material("display", 0.02f, 0.10f, 0.16f, 0.2f);
    m.block(Spot().moved(0, -0.055, 0.951), 0.2, 0.05, 0.002);
    m.wearing = iron;
    keyboard(m, {-0.61, 0.175, 0}, 1.22, 0.15, 0.95, true);
}

// A grand: its player at its -X end looking along +X, so its curve and its open lid are toward the house.
void piano(Maker& m, const SetPiece& piece) {
    const float rough = soften(piece, 0.1f);
    const uint32_t black = m.material("case", piece.color, rough);
    const double front = -0.72, long_side = 0.74;
    // From above, anticlockwise: along the house side from the keyboard, round the tail, back along the straight side.
    std::vector<std::array<double, 2>> outline = {{front, -0.74}, {front + 0.62, -0.74}};
    for (int k = 1; k <= 12; ++k) {    // the bent side: in, then out round the tail
        const double t = k / 12.0;
        outline.push_back({front + 0.62 + 1.10 * t, -0.74 + 0.78 * (0.5 - 0.5 * std::cos(t * kTurn / 2))});
    }
    for (int k = 1; k <= 8; ++k) {
        const double a = -kTurn / 4 + kTurn / 2 * k / 8;
        outline.push_back({front + 1.72 + 0.35 * std::cos(a), 0.39 + 0.35 * std::sin(a)});
    }
    outline.push_back({front, long_side});
    m.plate(Spot().moved(0, 0, 0.62), outline, 0.36);
    // The keyboard stands before it.
    m.block(Spot().moved(front - 0.13, 0, 0.62), 0.28, 1.48, 0.1);
    for (const double y : {-0.7, 0.7}) m.block(Spot().moved(front - 0.13, y, 0.72), 0.28, 0.08, 0.14);
    for (const P leg : {P{front - 0.02, -0.62, 0}, P{front - 0.02, 0.62, 0}, P{front + 1.72, 0.38, 0}}) {
        m.block(Spot().moved(leg.x, leg.y, 0.08), 0.07, 0.07, 0.54, 0.13, 0.13);
    }
    // The lid, hinged on the straight side and propped open toward the house.
    Spot lid;
    lid.o = {0, long_side, 0.985};
    lid = lid.turned('x', -38);
    std::vector<std::array<double, 2>> leaf;
    for (const auto& p : outline) leaf.push_back({p[0], p[1] - long_side});
    m.plate(lid, leaf, 0.02);
    m.rod({front + 0.75, -0.6, 0.97}, lid.at(front + 0.75, -1.16, 0), 0.014, 8);
    // Its music desk.
    Spot desk;
    desk.o = {front + 0.22, 0, 0.98};
    desk = desk.turned('y', 18);
    m.block(desk, 0.015, 0.7, 0.22);
    // The bench.
    const uint32_t seat = m.material("seat", 0.02f, 0.018f, 0.018f, 0.7f);
    m.block(Spot().moved(front - 0.6, 0, 0.44), 0.34, 0.76, 0.07, 0.31, 0.73);
    m.wearing = black;
    for (const double x : {-0.13, 0.13}) {
        for (const double y : {-0.33, 0.33}) m.block(Spot().moved(front - 0.6 + x, y, 0), 0.04, 0.04, 0.44);
    }
    // Strings and frame, to be seen under the lid.
    m.material("frame", 0.42f, 0.27f, 0.07f, 0.4f, 0.7f);
    std::vector<std::array<double, 2>> inside;
    for (const auto& p : outline) inside.push_back({(p[0] - 0.3) * 0.93 + 0.32, p[1] * 0.93});
    m.plate(Spot().moved(0, 0, 0.982), inside, 0.004);
    m.material("casters", kBrass, 0.35f, 1.0f);
    for (const P leg : {P{front - 0.02, -0.62, 0}, P{front - 0.02, 0.62, 0}, P{front + 1.72, 0.38, 0}}) m.block(Spot().moved(leg.x, leg.y, 0), 0.05, 0.05, 0.08);
    // The keys run along Y: made along X and turned.
    Maker own;
    own.mesh.materials = {};
    keyboard(own, {-0.61, 0, 0}, 1.22, 0.15, 0, false);
    const uint32_t shift = static_cast<uint32_t>(m.mesh.materials.size()), base = static_cast<uint32_t>(m.mesh.vertex_count());
    m.mesh.materials.insert(m.mesh.materials.end(), own.mesh.materials.begin(), own.mesh.materials.end());
    // Whoever plays looks along +X with the low notes to their left, +Y: the keys' X becomes -Y, their Y becomes X.
    for (size_t v = 0; v < own.mesh.vertex_count(); ++v) {
        const float *p = &own.mesh.positions[v * 3], *n = &own.mesh.normals[v * 3];
        m.mesh.positions.insert(m.mesh.positions.end(), {static_cast<float>(front - 0.24) + p[1], -p[0], p[2] + 0.73f});
        m.mesh.normals.insert(m.mesh.normals.end(), {n[1], -n[0], n[2]});
    }
    for (const uint32_t index : own.mesh.triangles) m.mesh.triangles.push_back(base + index);
    for (const uint32_t worn : own.mesh.triangle_material) m.mesh.triangle_material.push_back(shift + worn);
    m.wearing = seat;
}

// A loudspeaker's or an amplifier's cloth with its cones behind it, on the side toward -Y.
void cones(Maker& m, double width, double height, double low, double front, int across, int down) {
    m.material("cloth", kGrille, 0.95f);
    m.block(Spot().moved(0, front - 0.004, low), width, 0.012, height);
    m.material("cone", 0.075f, 0.075f, 0.078f, 0.7f);
    const double size = std::min(width / across, height / down) * 0.82;
    for (int r = 0; r < down; ++r) {
        for (int c = 0; c < across; ++c) {
            Spot s;
            s.o = {-width / 2 + width * (c + 0.5) / across, front - 0.0105, low + height * (r + 0.5) / down};
            m.turned(s.turned('x', 90), {{size / 2, 0}, {size / 2, 0.003}, {size * 0.44, 0.0035}}, 24);
        }
    }
}

void amp(Maker& m, const SetPiece& piece) {
    m.material("case", piece.color, soften(piece, 0.75f));
    m.block(Spot().moved(0, 0.01, 0.02), 0.66, 0.26, 0.54);
    for (const double x : {-0.27, 0.27}) m.block(Spot().moved(x, 0, 0), 0.05, 0.2, 0.02);
    m.block(Spot().moved(0, 0.01, 0.56), 0.2, 0.03, 0.02);
    cones(m, 0.6, 0.36, 0.05, -0.12, 1, 1);
    m.material("panel", 0.35f, 0.35f, 0.36f, 0.35f, 0.8f);
    m.block(Spot().moved(0, -0.121, 0.445), 0.6, 0.006, 0.07);
    m.material("knob", kIron, 0.5f);
    for (int k = 0; k < 8; ++k) {
        Spot s;
        s.o = {-0.22 + k * 0.063, -0.124, 0.48};
        m.turned(s.turned('x', 90), {{0.012, 0}, {0.010, 0.012}}, 12);
    }
}

void stack(Maker& m, const SetPiece& piece) {
    const uint32_t skin = m.material("case", piece.color, soften(piece, 0.75f));
    m.block(Spot().moved(0, 0.01, 0.03), 0.76, 0.34, 0.75);
    m.block(Spot().moved(0, 0.03, 0.79), 0.74, 0.27, 0.26);
    for (const double x : {-0.31, 0.31}) m.block(Spot().moved(x, 0, 0), 0.05, 0.26, 0.03);
    cones(m, 0.7, 0.69, 0.06, -0.16, 2, 2);
    m.material("panel", kBrass, 0.35f, 0.9f);
    m.block(Spot().moved(0, -0.107, 0.82), 0.66, 0.006, 0.07);
    m.material("knob", kIron, 0.5f);
    for (int k = 0; k < 8; ++k) {
        Spot s;
        s.o = {-0.24 + k * 0.069, -0.11, 0.855};
        m.turned(s.turned('x', 90), {{0.013, 0}, {0.011, 0.012}}, 12);
    }
    m.wearing = skin;
}

void microphone(Maker& m, P grip, P mouth) {    // held or clipped at `grip`, its head toward `mouth`
    const P way = one(mouth - grip);
    m.material("handle", 0.015f, 0.015f, 0.016f, 0.5f, 0.3f);
    m.turned(Maker::along(grip - way * 0.06, mouth), {{0.010, 0}, {0.016, 0.12}, {0.017, 0.135}}, 12);
    m.material("basket", 0.3f, 0.3f, 0.31f, 0.5f, 0.9f);
    m.egg(Maker::along(grip + way * 0.095, mouth), 0.026, 0.026, 0.028, 12, 8);
}

void mic(Maker& m, const SetPiece& piece) {
    m.material("stand", piece.color, soften(piece, 0.45f), 0.4f);
    m.turned(Spot(), {{0.135, 0}, {0.135, 0.012}, {0.12, 0.022}, {0.02, 0.028}}, 28);
    m.rod({0, 0, 0.02}, {0, 0, 1.02}, 0.022);
    m.rod({0, 0, 0.98}, {0, 0, 1.5}, 0.016);
    m.turned(Spot().moved(0, 0, 0.97), {{0.02, 0}, {0.02, 0.06}}, 12);
    m.rod({0, 0, 1.5}, {0, 0.03, 1.52}, 0.018, 8);
    microphone(m, {0, 0.05, 1.525}, {0, 0.3, 1.6});    // whoever sings stands upstage of it
}

void musicstand(Maker& m, const SetPiece& piece) {
    m.material("stand", piece.color, soften(piece, 0.5f), 0.3f);
    m.tripod({0, 0, 0}, 0.95, 0.24, 0.022);
    Spot desk;
    desk.o = {0, 0.03, 0.9};
    desk = desk.turned('x', 25);    // its face toward whoever reads it, upstage
    m.block(desk, 0.5, 0.01, 0.34);
    m.block(desk.moved(0, 0.025, 0), 0.5, 0.05, 0.01);
    m.material("paper", 0.75f, 0.75f, 0.72f, 0.9f);
    for (const double x : {-0.108, 0.108}) m.block(desk.moved(x, 0.008, 0.015), 0.21, 0.002, 0.297);
}

void lectern(Maker& m, const SetPiece& piece) {
    m.material("wood", piece.color, soften(piece, 0.35f));
    m.block(Spot(), 0.56, 0.42, 0.05);
    m.block(Spot().moved(0, -0.02, 0.05), 0.34, 0.3, 0.92, 0.46, 0.34);
    Spot top;
    top.o = {0, 0, 1.0};
    top = top.turned('x', -16);    // sloping down toward whoever speaks, upstage
    m.block(top, 0.64, 0.46, 0.03);
    m.block(top.moved(0, 0.22, 0.03), 0.64, 0.02, 0.025);
    m.material("panel", piece.color[0] * 0.45f, piece.color[1] * 0.45f, piece.color[2] * 0.45f, 0.4f);
    Spot front;
    front.o = {0, -0.173, 0.18};
    front = front.turned('x', 1.3);
    m.block(front, 0.24, 0.012, 0.62, 0.32, 0.012);
    m.material("paper", 0.75f, 0.75f, 0.72f, 0.9f);
    m.block(top.moved(0, 0.02, 0.031), 0.3, 0.21, 0.002);
    m.material("goose", kIron, 0.5f, 0.3f);
    m.limb({{top.at(0.2, -0.18, 0.02), 0.004, 0.004}, {top.at(0.2, -0.16, 0.2), 0.004, 0.004}, {top.at(0.17, -0.06, 0.3), 0.004, 0.004}}, {0, 1, 0}, 8);
    m.limb({{top.at(0.17, -0.06, 0.3), 0.009, 0.009}, {top.at(0.155, -0.02, 0.31), 0.009, 0.009}}, {0, 1, 0}, 8);
}

void wedge(Maker& m, const SetPiece& piece) {
    // Seen from its side: low toward the performer upstage, its baffle leaning back toward the house.
    const double w = 0.31;
    const uint32_t skin = m.material("case", piece.color, soften(piece, 0.75f));
    const std::vector<std::array<double, 2>> side = {{0.24, 0.0}, {0.24, 0.07}, {-0.10, 0.38}, {-0.24, 0.30}, {-0.24, 0.0}};    // y, z
    Spot s;    // the plate's x is the stage's Y, its y the stage's Z, so it is thick along X
    s.x = {0, 1, 0};
    s.y = {0, 0, 1};
    s.z = {1, 0, 0};
    s.o = {-w, 0, 0};
    m.plate(s, side, 2 * w);
    Spot baffle;
    baffle.o = {0, 0.07, 0.225};
    baffle.z = one({0, 0.31, 0.34});
    baffle.x = {1, 0, 0};
    baffle.y = crossed(baffle.z, baffle.x);
    m.material("grille", kGrille, 0.6f, 0.5f);
    m.block(baffle, 0.56, 0.41, 0.008);
    m.wearing = skin;
}

void linearray(Maker& m, const SetPiece& piece) {
    const double width = piece.width, height = std::max(piece.height, 0.4), deep = piece.depth;
    const int count = std::clamp(static_cast<int>(std::lround((height - 0.14) / 0.3)), 1, 30);
    const uint32_t skin = m.material("case", piece.color, soften(piece, 0.75f));
    const uint32_t cloth = m.material("grille", kGrille, 0.6f, 0.5f);
    const uint32_t steel = m.material("steel", 0.25f, 0.25f, 0.26f, 0.5f, 0.9f);
    const double each = (height - 0.14) / count, box_deep = deep * 0.62;
    // From the top down, each box hung from the last and turned a little further down.
    std::vector<Spot> boxes;
    Spot next;
    next.o = {0, 0, 0};
    for (int k = 0; k < count; ++k) {
        const double lean = std::min(24.0, 1.2 * k + 0.12 * k * k);    // degrees from level: the array's J
        Spot s = next;
        s = Spot();
        s.o = next.o;
        s = s.turned('x', lean);
        s.o = s.at(0, 0, -each);
        boxes.push_back(s);
        next.o = s.o;
    }
    double lowest = 0.0, back = 0.0, near = 0.0;
    for (const Spot& s : boxes) {
        for (const double y : {-box_deep / 2, box_deep / 2}) {
            lowest = std::min(lowest, s.at(0, y, 0).z);
            near = std::min(near, s.at(0, y, 0).y);
            back = std::max(back, s.at(0, y, 0).y);
        }
    }
    const double lift = -lowest, across = -(near + back) / 2;
    for (Spot s : boxes) {
        s.o = s.o + P{0, across, lift};
        m.wearing = skin;
        const double w = width / 2, d = box_deep / 2, top = each * 0.965;
        // Narrower at the back.
        const P a[4] = {s.at(-w, -d, 0), s.at(w, -d, 0), s.at(w * 0.8, d, each * 0.08), s.at(-w * 0.8, d, each * 0.08)};
        const P b[4] = {s.at(-w, -d, top), s.at(w, -d, top), s.at(w * 0.8, d, top * 0.94), s.at(-w * 0.8, d, top * 0.94)};
        for (int k = 0; k < 4; ++k) m.face(a[k], a[(k + 1) % 4], b[(k + 1) % 4], b[k]);
        m.face(b[0], b[1], b[2], b[3]);
        m.face(a[3], a[2], a[1], a[0]);
        m.wearing = cloth;
        m.block(s.moved(0, -d - 0.004, each * 0.06), width * 0.95, 0.012, each * 0.85);
        m.wearing = steel;
        for (const double side : {-1.0, 1.0}) m.block(s.moved(side * width * 0.505, -d * 0.6, 0), 0.02, 0.05, each);
    }
    m.wearing = steel;    // the frame it flies from
    m.block(Spot().moved(0, across, lift + 0.01), width * 0.9, box_deep * 0.9, 0.05);
    for (const double x : {-0.3, 0.3}) m.block(Spot().moved(x * width, across, lift + 0.06), 0.03, box_deep * 0.8, 0.05);
    m.rod({0, across, lift + 0.05}, {0, across, lift + 0.13}, 0.03, 8);
}

void sub(Maker& m, const SetPiece& piece) {
    const int count = std::clamp(static_cast<int>(std::lround(piece.height / 0.55)), 1, 12);
    const double each = piece.height / count;
    for (int k = 0; k < count; ++k) {
        m.material("case", piece.color, soften(piece, 0.75f));
        m.block(Spot().moved(0, 0, k * each + 0.004), piece.width, piece.depth * 0.98, each - 0.008);
        cones(m, piece.width * 0.94, each * 0.88, k * each + each * 0.06, -piece.depth * 0.49, std::max(1, static_cast<int>(std::lround(piece.width / 0.6))), 1);
    }
}

// Whoever works it stands on the house side of it (-Y) and looks at the stage.
void mixdesk(Maker& m, const SetPiece& piece) {
    m.material("case", 0.012f, 0.012f, 0.014f, 0.6f);
    m.block(Spot(), 1.6, 0.7, 0.76);
    m.block(Spot().moved(0, 0, 0.76), 1.7, 0.9, 0.03);
    m.material("desk", piece.color, soften(piece, 0.45f), 0.3f);
    Spot top;
    top.o = {0, -0.02, 0.8};
    top = top.turned('x', 9);
    m.block(top, 1.5, 0.66, 0.09);
    m.material("fader", 0.55f, 0.55f, 0.56f, 0.4f);
    for (int k = 0; k < 24; ++k) {
        const double x = -0.62 + k * 0.054 + (k >= 16 ? 0.04 : 0.0) + (k >= 8 ? 0.04 : 0.0);
        m.block(top.moved(x, -0.2 + 0.05 * std::sin(k * 1.7), 0.09), 0.014, 0.03, 0.012);
    }
    m.material("slot", 0.004f, 0.004f, 0.004f, 0.8f);
    for (int k = 0; k < 24; ++k) m.block(top.moved(-0.62 + k * 0.054 + (k >= 16 ? 0.04 : 0.0) + (k >= 8 ? 0.04 : 0.0), -0.2, 0.09), 0.004, 0.15, 0.001);
    m.material("knobs", 0.05f, 0.05f, 0.055f, 0.4f);
    for (int r = 0; r < 3; ++r) {
        for (int k = 0; k < 24; ++k) m.turned(top.moved(-0.62 + k * 0.054 + (k >= 16 ? 0.04 : 0.0) + (k >= 8 ? 0.04 : 0.0), -0.07 + r * 0.05, 0.09), {{0.010, 0}, {0.008, 0.014}}, 8);
    }
    for (const double x : {-0.36, 0.36}) {
        Spot screen;
        screen.o = {x, 0.32, 0.93};
        screen = screen.turned('x', -14);
        m.material("bezel", 0.01f, 0.01f, 0.01f, 0.4f);
        m.block(screen, 0.6, 0.03, 0.27);
        m.material("screen", 0.02f, 0.035f, 0.05f, 0.15f);
        m.block(screen.moved(0, -0.016, 0.012), 0.57, 0.004, 0.245);
    }
}

void tv(Maker& m, const SetPiece& piece) {
    m.material("stand", kIron, 0.5f, 0.3f);
    m.block(Spot(), 0.9, 0.55, 0.02);
    for (const double x : {-0.12, 0.12}) m.rod({x, 0.04, 0.02}, {x, 0.04, 1.6}, 0.045);
    m.material("frame", piece.color, soften(piece, 0.4f));
    m.block(Spot().moved(0, -0.01, 1.13), 1.24, 0.05, 0.72);
    m.material("screen", 0.006f, 0.008f, 0.012f, 0.08f);
    m.block(Spot().moved(0, -0.037, 1.145), 1.21, 0.004, 0.69);
}

void table(Maker& m, const SetPiece& piece) {
    m.material("top", piece.color, soften(piece, 0.5f));
    m.block(Spot().moved(0, 0, 0.71), 1.83, 0.76, 0.03);
    m.material("legs", 0.18f, 0.18f, 0.19f, 0.4f, 0.8f);
    for (const double x : {-0.78, 0.78}) {
        for (const double y : {-0.3, 0.3}) m.rod({x, y, 0}, {x, y, 0.71}, 0.03, 8);
        m.rod({x, -0.3, 0.12}, {x, 0.3, 0.12}, 0.02, 8);
    }
}

void chair(Maker& m, const SetPiece& piece) {
    m.material("seat", piece.color, soften(piece, 0.8f));
    m.block(Spot().moved(0, -0.02, 0.43), 0.44, 0.44, 0.05, 0.42, 0.42);
    Spot back;
    back.o = {0, 0.2, 0.52};
    m.block(back.turned('x', -8), 0.42, 0.035, 0.35);
    m.material("frame", 0.2f, 0.2f, 0.21f, 0.35f, 0.9f);
    for (const double x : {-0.2, 0.2}) {
        m.rod({x, -0.21, 0}, {x, -0.2, 0.43}, 0.022, 8);
        m.rod({x, 0.25, 0}, {x, 0.19, 0.45}, 0.022, 8);
        m.rod({x, 0.19, 0.45}, {x, 0.255, 0.86}, 0.022, 8);
    }
}

void stool(Maker& m, const SetPiece& piece) {
    m.material("seat", piece.color, soften(piece, 0.4f));
    m.turned(Spot().moved(0, 0, 0.72), {{0.155, 0}, {0.165, 0.012}, {0.16, 0.035}, {0.12, 0.04}}, 28);
    m.material("legs", piece.color[0] * 0.8f, piece.color[1] * 0.8f, piece.color[2] * 0.8f, 0.45f);
    for (int k = 0; k < 4; ++k) {
        const double a = kTurn * (k + 0.5) / 4;
        m.rod({0.19 * std::cos(a), 0.19 * std::sin(a), 0}, {0.11 * std::cos(a), 0.11 * std::sin(a), 0.72}, 0.03, 8);
        const double b = kTurn * (k + 1.5) / 4;
        m.rod({0.165 * std::cos(a), 0.165 * std::sin(a), 0.24}, {0.165 * std::cos(b), 0.165 * std::sin(b), 0.24}, 0.018, 8);
    }
}

void flightcase(Maker& m, const SetPiece& piece) {
    const double w = piece.width, d = piece.depth, h = piece.height, wheels = std::min(0.11, h * 0.2);
    m.material("panel", piece.color, soften(piece, 0.55f));
    m.block(Spot().moved(0, 0, wheels), w - 0.01, d - 0.01, h - wheels - 0.003);
    m.material("edges", 0.5f, 0.5f, 0.52f, 0.35f, 0.95f);
    const double e = 0.03;
    for (const double x : {-1.0, 1.0}) {
        for (const double y : {-1.0, 1.0}) m.block(Spot().moved(x * (w - e) / 2, y * (d - e) / 2, wheels), e, e, h - wheels);
        for (const double z : {wheels, h - e, wheels + (h - wheels) * 0.62}) {
            m.block(Spot().moved(x * (w - e) / 2, 0, z), e, d, e);
            m.block(Spot().moved(0, x * (d - e) / 2, z), w, e, e);
        }
    }
    for (const double x : {-0.25, 0.25}) m.block(Spot().moved(x * w, -d / 2, wheels + (h - wheels) * 0.57), 0.1, 0.012, 0.11);    // the latches
    m.material("wheels", kIron, 0.7f);
    for (const double x : {-1.0, 1.0}) {
        for (const double y : {-1.0, 1.0}) {
            Spot s;
            s.o = {x * (w / 2 - 0.1), y * (d / 2 - 0.1) - 0.018, wheels / 2};
            m.turned(s.turned('x', -90), {{wheels / 2, 0}, {wheels / 2, 0.036}}, 16);
        }
    }
}

// Crowd barrier: units about a metre wide side by side, their upright on the house side, the plate people stand on before it.
void barrier(Maker& m, const SetPiece& piece) {
    const int count = std::clamp(static_cast<int>(std::lround(piece.width)), 1, 100);
    const double each = piece.width / count, deep = piece.depth, h = piece.height, upright = deep / 2 - 0.45 * deep;
    m.material("aluminium", piece.color, soften(piece, 0.45f), 0.8f);
    for (int k = 0; k < count; ++k) {
        const double x = -piece.width / 2 + each * (k + 0.5), w = each - 0.012;
        m.block(Spot().moved(x, -deep / 2 + (deep / 2 + upright) / 2, 0), w, deep / 2 + upright, 0.03);    // the plate, toward the house
        m.block(Spot().moved(x, upright - 0.02, 0.03), w, 0.02, h * 0.42);    // its lower panel
        for (const double side : {-1.0, 1.0}) {
            m.rod({x + side * (w / 2 - 0.03), upright, 0.02}, {x + side * (w / 2 - 0.03), upright, h - 0.03}, 0.05, 10);
            m.rod({x + side * (w / 2 - 0.03), upright, h * 0.75}, {x + side * (w / 2 - 0.03), deep / 2 - 0.03, 0.03}, 0.04, 8);
        }
        for (const double z : {h * 0.6, h * 0.8, h - 0.03}) m.rod({x - w / 2 + 0.02, upright, z}, {x + w / 2 - 0.02, upright, z}, z > h * 0.9 ? 0.06 : 0.035, 10);
        m.rod({x - w / 2 + 0.03, deep / 2 - 0.03, 0.02}, {x + w / 2 - 0.03, deep / 2 - 0.03, 0.02}, 0.04, 8);
    }
}

void cross(Maker& m, const SetPiece& piece) {
    m.material("wood", piece.color, soften(piece, 0.6f));
    const double beam = piece.width * 0.14;
    m.block(Spot(), beam, piece.depth, piece.height);
    m.block(Spot().moved(0, 0, piece.height * 0.66), piece.width, piece.depth * 0.98, beam);
}

// What is built in its own measures from the start, rather than made as usual and stretched.
bool measured(std::string_view kind) { return kind == "linearray" || kind == "sub" || kind == "case" || kind == "barrier" || kind == "cross"; }

void bounds_of(Mesh& mesh) {
    for (int k = 0; k < 3; ++k) mesh.min[k] = mesh.max[k] = mesh.positions.empty() ? 0.0f : mesh.positions[static_cast<size_t>(k)];
    for (size_t v = 0; v < mesh.vertex_count(); ++v) {
        for (size_t k = 0; k < 3; ++k) {
            mesh.min[k] = std::min(mesh.min[k], mesh.positions[v * 3 + k]);
            mesh.max[k] = std::max(mesh.max[k], mesh.positions[v * 3 + k]);
        }
    }
}

// ---- people

const float kSkins[6][3] = {{0.72f, 0.46f, 0.34f}, {0.60f, 0.35f, 0.22f}, {0.44f, 0.24f, 0.13f}, {0.28f, 0.14f, 0.07f}, {0.15f, 0.07f, 0.035f}, {0.07f, 0.033f, 0.018f}};
const float kHairs[6][3] = {{0.32f, 0.19f, 0.07f}, {0.10f, 0.045f, 0.018f}, {0.03f, 0.015f, 0.008f}, {0.012f, 0.008f, 0.006f}, {0.008f, 0.006f, 0.005f}, {0.006f, 0.005f, 0.005f}};

// Where a joint between two bones comes: from `from` to `to` with bones of these lengths, bent toward `bend`.
P joint(P from, P& to, double upper, double lower, P bend) {
    P way = to - from;
    double reach = long_(way);
    const double most = (upper + lower) * 0.998;
    if (reach > most) {
        to = from + one(way) * most;
        way = to - from;
        reach = most;
    }
    const P along = one(way);
    const double before = (upper * upper - lower * lower + reach * reach) / (2.0 * std::max(reach, 1e-6));
    const double aside = std::sqrt(std::max(0.0, upper * upper - before * before));
    return from + along * before + one(bend - along * dotted(bend, along), {0, 0, 1}) * aside;
}

}  // namespace

bool is_kind(std::string_view kind) { return usual_of(kind) != nullptr; }

bool usual(std::string_view kind, SetPiece& piece) {
    const Usual* entry = usual_of(kind);
    if (!entry) return false;
    piece.width = entry->width;
    piece.depth = entry->depth;
    piece.height = entry->height;
    std::copy(entry->color, entry->color + 3, piece.color);
    return true;
}

Mesh shape(const SetPiece& asked) {
    Maker m;
    SetPiece piece = asked;
    const Usual* entry = usual_of(piece.kind);
    if (!entry) return m.mesh;
    piece.width = std::clamp(piece.width, 0.02, 100.0);
    piece.depth = std::clamp(piece.depth, 0.02, 100.0);
    piece.height = std::clamp(piece.height, 0.02, 100.0);
    const std::string_view kind = piece.kind;
    if (kind == "drums") drums(m, piece);
    else if (kind == "piano") piano(m, piece);
    else if (kind == "keys") keys(m, piece);
    else if (kind == "amp") amp(m, piece);
    else if (kind == "stack") stack(m, piece);
    else if (kind == "mic") mic(m, piece);
    else if (kind == "musicstand") musicstand(m, piece);
    else if (kind == "lectern") lectern(m, piece);
    else if (kind == "wedge") wedge(m, piece);
    else if (kind == "linearray") linearray(m, piece);
    else if (kind == "sub") sub(m, piece);
    else if (kind == "mixdesk") mixdesk(m, piece);
    else if (kind == "tv") tv(m, piece);
    else if (kind == "table") table(m, piece);
    else if (kind == "chair") chair(m, piece);
    else if (kind == "stool") stool(m, piece);
    else if (kind == "case") flightcase(m, piece);
    else if (kind == "barrier") barrier(m, piece);
    else cross(m, piece);
    bounds_of(m.mesh);
    if (!measured(kind)) {
        // Made as big as they usually are; asked for in other measures, stretched to those.
        const double by[3] = {piece.width / entry->width, piece.depth / entry->depth, piece.height / entry->height};
        for (size_t v = 0; v < m.mesh.vertex_count(); ++v) {
            double n[3], l = 0.0;
            for (size_t k = 0; k < 3; ++k) {
                m.mesh.positions[v * 3 + k] = static_cast<float>(static_cast<double>(m.mesh.positions[v * 3 + k]) * by[k]);
                n[k] = static_cast<double>(m.mesh.normals[v * 3 + k]) / by[k];
                l += n[k] * n[k];
            }
            l = std::sqrt(std::max(l, 1e-18));
            for (size_t k = 0; k < 3; ++k) m.mesh.normals[v * 3 + k] = static_cast<float>(n[k] / l);
        }
        bounds_of(m.mesh);
    }
    return std::move(m.mesh);
}

bool is_pose(std::string_view pose) {
    for (const char* known : {"", "stand", "speak", "sing", "guitar", "keys", "piano", "drums", "sit", "praise"}) {
        if (pose == known) return true;
    }
    return false;
}

Mesh dressed_person(const SetPiece& piece) {
    Maker m;
    const std::string_view pose = piece.pose;
    const double h = std::clamp(piece.height, 0.3, 3.0);
    const int tone = std::clamp(piece.skin, 1, 6) - 1;
    const uint32_t skin = m.material("skin", kSkins[tone], 0.55f);
    const uint32_t hair = m.material("hair", kHairs[tone], 0.7f);
    const uint32_t top = m.material("top", piece.color, soften(piece, 0.85f));
    const uint32_t lower = m.material("trousers", piece.lower, 0.85f);
    const uint32_t shoes = m.material("shoes", 0.012f, 0.012f, 0.012f, 0.4f);
    const bool sits = pose == "sit" || pose == "drums" || pose == "piano";
    // Everything in shares of the height, as the plain figure has it. Whoever sits, sits on a chair 27% of it high.
    const bool walks = !sits && piece.stride >= 0.0;
    const double drop = sits ? 0.185 : walks ? 0.028 : 0.0;    // walking, the hips come down as far as the legs apart ask for
    const auto at = [&](double x, double y, double z) { return P{x * h, y * h, z * h}; };
    using Joints = std::vector<Maker::Joint>;
    const auto body = [&](const std::vector<std::array<double, 5>>& rings, double down) {    // x, y, z, across, deep
        Joints joints;
        for (const auto& r : rings) joints.push_back({at(r[0], r[1], r[2] - down), r[3] * h, r[4] * h});
        m.limb(joints, {0, 1, 0}, 20, false);
    };
    m.wearing = lower;
    body({{0, 0.002, 0.468, 0.062, 0.048}, {0, 0.004, 0.485, 0.088, 0.060}, {0, 0.006, 0.525, 0.097, 0.068}, {0, 0.002, 0.572, 0.083, 0.060}}, drop);
    m.wearing = top;
    body({{0, 0.004, 0.548, 0.093, 0.068}, {0, 0.001, 0.60, 0.083, 0.061}, {0, -0.004, 0.67, 0.092, 0.066}, {0, -0.006, 0.735, 0.107, 0.073}, {0, 0, 0.785, 0.112, 0.063}, {0, 0.002, 0.812, 0.092, 0.050}, {0, 0.003, 0.830, 0.052, 0.042},
          {0, 0.003, 0.838, 0.040, 0.037}}, drop);
    m.wearing = skin;
    body({{0, 0.004, 0.825, 0.032, 0.033}, {0, 0.0, 0.86, 0.029, 0.031}, {0, -0.006, 0.89, 0.030, 0.034}}, drop);
    Spot head;
    head.o = at(0, -0.012, 0.930 - drop);
    m.egg(head, 0.044 * h, 0.054 * h, 0.069 * h, 20, 14);
    m.egg(head.moved(0, -0.012 * h, -0.030 * h), 0.034 * h, 0.040 * h, 0.036 * h, 16, 10);    // the jaw
    m.egg(head.moved(0, -0.055 * h, -0.008 * h), 0.007 * h, 0.010 * h, 0.013 * h, 8, 6);      // a nose
    for (const double side : {-1.0, 1.0}) m.egg(head.moved(side * 0.044 * h, 0.004 * h, -0.006 * h), 0.005 * h, 0.010 * h, 0.015 * h, 8, 6);
    m.wearing = hair;
    m.egg(head.moved(0, 0.010 * h, 0.010 * h).turned('x', -22), 0.0475 * h, 0.054 * h, 0.066 * h, 20, 8, -0.12, 1.0);

    // Legs: hip, knee, ankle.
    for (const double side : {-1.0, 1.0}) {
        const P hip = at(side * 0.050, 0.002, 0.49 - drop);
        P ankle = at(side * 0.056, 0.004, 0.045), knee;
        if (sits) {
            ankle = at(side * (pose == "drums" ? 0.115 : 0.065), pose == "drums" ? -0.235 : -0.215, 0.045);
            knee = joint(hip, ankle, 0.225 * h, 0.235 * h, {side * (pose == "drums" ? 0.5 : 0.05), -1, 0.9});
        } else {
            if (pose == "guitar" || pose == "sing") ankle.x += side * 0.022 * h;    // a wider stand
            if (side > 0 && (pose == "guitar" || pose == "speak" || pose == "sing")) ankle.y -= 0.05 * h;
            if (walks) {
                // Half of the time the foot stands and the body passes over it, half it swings forward, off the floor.
                const double share = piece.stride + (side > 0 ? 0.5 : 0.0), at_ = share - std::floor(share), swing = (at_ - 0.5) * 2.0;
                ankle = at_ < 0.5 ? at(side * 0.045, -kStep + 4.0 * kStep * at_, 0.045) : at(side * 0.045, kStep - 2.0 * kStep * swing * swing * (3.0 - 2.0 * swing), 0.045 + 0.055 * std::sin(swing * kTurn / 2.0));
            }
            knee = joint(hip, ankle, 0.225 * h, 0.225 * h, {side * 0.1, -1, 0});
        }
        const P mid = (hip + knee) * 0.5, calf = knee + (ankle - knee) * 0.35;
        m.wearing = lower;
        m.limb({{hip, 0.050 * h, 0.056 * h}, {mid, 0.045 * h, 0.049 * h}, {knee, 0.034 * h, 0.036 * h}}, {0, 1, 0}, 16);
        m.limb({{knee, 0.034 * h, 0.036 * h}, {calf, 0.034 * h, 0.037 * h}, {ankle + P{0, 0, -0.012 * h}, 0.026 * h, 0.029 * h}}, {0, 1, 0}, 16);
        m.wearing = shoes;
        const P sole{ankle.x, ankle.y, ankle.z - 0.045 * h};
        m.limb({{sole + at(side * 0.001, 0.018, 0.024), 0.022 * h, 0.022 * h}, {sole + at(side * 0.003, -0.030, 0.021), 0.025 * h, 0.020 * h}, {sole + at(side * 0.005, -0.078, 0.015), 0.024 * h, 0.014 * h}}, {0, 0, 1}, 14);
    }

    // Arms: a hand's place and where the elbow points. Their right is -X.
    P hands[2] = {at(-0.150, -0.035, 0.475 - drop), at(0.150, -0.035, 0.475 - drop)};
    P bends[2] = {{-0.35, 1, 0}, {0.35, 1, 0}};
    P points[2] = {{0, -0.15, -1}, {0, -0.15, -1}};    // the way the fingers go on from the wrist
    if (walks) {    // arms that have nothing to do swing against the legs
        for (int k = 0; k < 2; ++k) hands[k].y += (k ? -1.0 : 1.0) * 0.12 * h * std::cos(piece.stride * kTurn);
    }
    if (pose == "sing") {
        hands[0] = at(-0.030, -0.125, 0.845);
        points[0] = {0.5, 0.05, 0.6};
        bends[0] = {-0.7, 0.1, -1};
        hands[1] = at(0.235, -0.15, 0.66);
        points[1] = {0.6, -0.8, 0.25};
        bends[1] = {0.3, 0.4, -1};
    } else if (pose == "speak") {
        hands[0] = at(-0.17, -0.19, 0.665);
        points[0] = {-0.2, -1, 0.35};
        bends[0] = {-0.4, 0.3, -1};
        hands[1] = at(0.075, -0.155, 0.60);
        points[1] = {-0.7, -0.7, 0.1};
        bends[1] = {0.8, 0.3, -1};
    } else if (pose == "guitar") {
        hands[0] = at(-0.045, -0.135, 0.575);
        points[0] = {0.8, -0.1, -0.6};
        bends[0] = {-1, 0.35, -0.3};
        hands[1] = at(0.245, -0.150, 0.700);
        points[1] = {-0.1, -0.6, 0.7};
        bends[1] = {0.5, 0.2, -1};
    } else if (pose == "keys") {
        for (int k = 0; k < 2; ++k) {
            hands[k] = at((k ? 1 : -1) * 0.13, -0.225, 0.575);
            points[k] = {0, -1, -0.12};
            bends[k] = {(k ? 1 : -1) * 0.5, 0.6, -1};
        }
    } else if (pose == "piano") {
        for (int k = 0; k < 2; ++k) {
            hands[k] = at((k ? 1 : -1) * 0.12, -0.235, 0.455);
            points[k] = {0, -1, -0.12};
            bends[k] = {(k ? 1 : -1) * 0.7, 0.6, -1};
        }
    } else if (pose == "drums") {
        hands[0] = at(-0.06, -0.21, 0.455);
        hands[1] = at(0.12, -0.20, 0.445);
        for (int k = 0; k < 2; ++k) {
            points[k] = {k ? 0.1 : 0.25, -1, 0.05};
            bends[k] = {(k ? 1 : -1) * 0.9, 0.5, -1};
        }
    } else if (pose == "sit") {
        for (int k = 0; k < 2; ++k) {
            hands[k] = at((k ? 1 : -1) * 0.07, -0.135, 0.385);
            points[k] = {(k ? -1 : 1) * 0.15, -1, -0.15};
            bends[k] = {(k ? 1 : -1) * 0.6, 0.8, -0.4};
        }
    } else if (pose == "praise") {
        for (int k = 0; k < 2; ++k) {
            hands[k] = at((k ? 1 : -1) * 0.215, -0.045, 1.055);
            points[k] = {(k ? 1 : -1) * 0.15, 0, 1};
            bends[k] = {k ? 1.0 : -1.0, -0.3, -0.6};
        }
    }
    for (int k = 0; k < 2; ++k) {
        const double side = k ? 1.0 : -1.0;
        const P shoulder = at(side * 0.108, 0.001, 0.788 - drop);
        P& wrist = hands[k];
        const P elbow = joint(shoulder, wrist, 0.172 * h, 0.150 * h, bends[k]);
        const P cuff = elbow + (wrist - elbow) * 0.9;
        m.wearing = top;
        // Two bones, each round at its ends: one body bent at the elbow would fold into itself there.
        m.limb({{shoulder + at(-side * 0.012, 0, 0.004), 0.030 * h, 0.036 * h}, {shoulder + (elbow - shoulder) * 0.3, 0.029 * h, 0.033 * h}, {elbow, 0.022 * h, 0.023 * h}}, {0, 1, 0}, 14);
        m.limb({{elbow, 0.022 * h, 0.023 * h}, {elbow + (wrist - elbow) * 0.4, 0.021 * h, 0.022 * h}, {cuff, 0.0165 * h, 0.0175 * h}}, {0, 1, 0}, 14);
        m.wearing = skin;
        const P way = one(points[k]);
        m.limb({{cuff, 0.0125 * h, 0.0145 * h}, {wrist, 0.013 * h, 0.014 * h}}, {0, 1, 0}, 12);
        m.limb({{wrist, 0.012 * h, 0.014 * h}, {wrist + way * (0.028 * h), 0.011 * h, 0.022 * h}, {wrist + way * (0.055 * h), 0.009 * h, 0.021 * h}, {wrist + way * (0.088 * h), 0.006 * h, 0.012 * h}}, {side * 0.2, 0, 1}, 12);
        const P thumb = one(crossed(way, {side, 0, 0}), {0, 0, 1});
        m.limb({{wrist + way * (0.015 * h), 0.007 * h, 0.007 * h}, {wrist + way * (0.038 * h) + thumb * (0.028 * h), 0.0055 * h, 0.0055 * h}}, {0, 1, 0}, 8);
    }
    if (pose == "sing") {
        const P grip = hands[0] + at(0.012, -0.004, 0.022);
        microphone(m, grip, at(0.0, -0.075, 0.900));
    } else if (pose == "drums") {
        m.material("sticks", 0.42f, 0.24f, 0.09f, 0.5f);
        for (int k = 0; k < 2; ++k) {
            const P grip = hands[k] + one(points[k]) * (0.05 * h), tip = grip + P{(k ? -0.03 : 0.05) * h, -0.225 * h, (k ? 0.03 : -0.02) * h};
            m.rod(grip - one(tip - grip) * 0.09, tip, 0.014, 6);
        }
    } else if (pose == "guitar") {
        // Its body before the hips, its neck up to their left; the plate's X along the neck.
        Spot s;
        s.o = at(-0.075, -0.082, 0.560);
        s.z = {0, -1, 0};                              // its front toward the house
        s.x = one(P{1, 0, 0.42});
        s.y = crossed(s.z, s.x);
        std::vector<std::array<double, 2>> outline;
        for (int k = 0; k < 40; ++k) {
            const double a = kTurn * k / 40, waist = 1.0 - 0.20 * std::exp(-std::pow((std::cos(a) - 0.10) / 0.30, 2.0));
            outline.push_back({0.235 * std::cos(a), (0.170 - 0.028 * std::cos(a)) * std::sin(a) * waist});
        }
        const float wood[3] = {0.35f, 0.035f, 0.02f};
        m.material("guitar", wood, 0.15f);
        m.plate(s, outline, 0.045);
        m.material("pickguard", 0.6f, 0.58f, 0.52f, 0.35f);
        m.block(s.moved(0.01, -0.03, 0.045), 0.17, 0.10, 0.003);
        m.material("neck", 0.16f, 0.08f, 0.03f, 0.4f);
        m.block(s.moved(0.42, 0, 0.032), 0.50, 0.052, 0.024, 0.50, 0.05);
        m.block(s.moved(0.73, 0.005, 0.028), 0.15, 0.075, 0.016);
        m.material("metal", kChrome, 0.3f, 1.0f);
        m.block(s.moved(-0.10, 0, 0.045), 0.035, 0.08, 0.012);
        for (const double x : {-0.04, 0.09}) m.block(s.moved(x, 0, 0.046), 0.035, 0.075, 0.008);
        // The strap, over their left shoulder and behind the back.
        m.material("strap", 0.015f, 0.012f, 0.01f, 0.8f);
        const P way[] = {s.at(-0.22, 0.0, 0.01), at(-0.112, 0.04, 0.60), at(-0.04, 0.078, 0.70), at(0.052, 0.056, 0.795), at(0.068, 0.006, 0.828), at(0.074, -0.062, 0.775), s.at(0.21, 0.09, 0.01)};
        for (size_t k = 0; k + 1 < sizeof(way) / sizeof(way[0]); ++k) m.rod(way[k], way[k + 1], 0.03, 8);
    }
    bounds_of(m.mesh);
    return std::move(m.mesh);
}

}  // namespace gear
}  // namespace viz
