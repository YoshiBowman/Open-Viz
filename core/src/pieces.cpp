#include "vizcore/pieces.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iterator>

#include "gear.h"
#include "json.h"
#include "text.h"
#include "vizcore/files.h"

namespace viz {

namespace {

struct Vec {
    double x, y, z;
};
Vec operator+(Vec a, Vec b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
Vec operator-(Vec a, Vec b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
Vec operator*(Vec a, double s) { return {a.x * s, a.y * s, a.z * s}; }
Vec cross(Vec a, Vec b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
double length(Vec a) { return std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z); }
Vec unit(Vec a) {
    const double l = length(a);
    return l > 1e-12 ? a * (1.0 / l) : Vec{0, 0, 1};
}

// One flat face of four corners, anticlockwise seen from outside: its own four vertices, so that its edges stay sharp.
void face(Mesh& mesh, Vec a, Vec b, Vec c, Vec d) {
    const Vec normal = unit(cross(c - a, d - b));    // from its diagonals: right also where one edge has shrunk to nothing
    const uint32_t first = static_cast<uint32_t>(mesh.vertex_count());
    for (const Vec& corner : {a, b, c, d}) {
        mesh.positions.insert(mesh.positions.end(), {static_cast<float>(corner.x), static_cast<float>(corner.y), static_cast<float>(corner.z)});
        mesh.normals.insert(mesh.normals.end(), {static_cast<float>(normal.x), static_cast<float>(normal.y), static_cast<float>(normal.z)});
    }
    mesh.triangles.insert(mesh.triangles.end(), {first, first + 1, first + 2, first, first + 2, first + 3});
}

// A prism between two quadrilaterals that face each other: `near` anticlockwise seen from outside
// (from in front of it), `far` the same corners moved along. Six faces.
void prism(Mesh& mesh, const Vec near[4], const Vec far[4]) {
    face(mesh, near[0], near[1], near[2], near[3]);
    face(mesh, far[3], far[2], far[1], far[0]);
    for (int k = 0; k < 4; ++k) {
        const int next = (k + 1) % 4;
        face(mesh, near[next], near[k], far[k], far[next]);
    }
}

// A box from `low` to `high`.
void box(Mesh& mesh, Vec low, Vec high) {
    const Vec near[4] = {{low.x, low.y, low.z}, {high.x, low.y, low.z}, {high.x, low.y, high.z}, {low.x, low.y, high.z}};    // the side toward -Y
    const Vec far[4] = {{low.x, high.y, low.z}, {high.x, high.y, low.z}, {high.x, high.y, high.z}, {low.x, high.y, high.z}};
    prism(mesh, near, far);
}

// A square tube of that thickness from one point to another.
void tube(Mesh& mesh, Vec from, Vec to, double thickness) {
    const Vec along = unit(to - from);
    const Vec aside = unit(cross(along, std::fabs(along.z) > 0.9 ? Vec{1, 0, 0} : Vec{0, 0, 1}));
    const Vec up = cross(aside, along);
    const double h = thickness * 0.5;
    // Anticlockwise for whoever stands before `from` and looks along the tube: that end's face then faces back at them.
    const Vec ring[4] = {aside * -h + up * -h, aside * h + up * -h, aside * h + up * h, aside * -h + up * h};
    Vec near[4], far[4];
    for (int k = 0; k < 4; ++k) {
        near[k] = from + ring[k];
        far[k] = to + ring[k];
    }
    prism(mesh, near, far);
}

// A round tube of that diameter from one point to another, as many sided as a pipe needs to look round at stage distances.
void rod(Mesh& mesh, Vec from, Vec to, double diameter, int sides = 12) {
    const Vec along = unit(to - from);
    const Vec aside = unit(cross(along, std::fabs(along.z) > 0.9 ? Vec{1, 0, 0} : Vec{0, 0, 1}));
    const Vec up = cross(aside, along);
    const double r = diameter * 0.5;
    const double step = 2.0 * 3.14159265358979323846 / sides;
    for (int k = 0; k < sides; ++k) {
        // Each side a flat strip: anticlockwise seen from outside.
        const Vec a = aside * (r * std::cos(step * k)) + up * (r * std::sin(step * k));
        const Vec b = aside * (r * std::cos(step * (k + 1))) + up * (r * std::sin(step * (k + 1)));
        face(mesh, from + b, from + a, to + a, to + b);
    }
    // The two ends, as fans about their middles.
    for (int end = 0; end < 2; ++end) {
        const Vec middle = end == 0 ? from : to;
        const Vec normal = end == 0 ? along * -1.0 : along;
        const uint32_t first = static_cast<uint32_t>(mesh.vertex_count());
        for (int k = 0; k < sides; ++k) {
            const Vec at = middle + aside * (r * std::cos(step * k)) + up * (r * std::sin(step * k));
            mesh.positions.insert(mesh.positions.end(), {static_cast<float>(at.x), static_cast<float>(at.y), static_cast<float>(at.z)});
            mesh.normals.insert(mesh.normals.end(), {static_cast<float>(normal.x), static_cast<float>(normal.y), static_cast<float>(normal.z)});
        }
        for (int k = 1; k + 1 < sides; ++k) {
            // The ring runs anticlockwise seen from before `from`: so the near end in its order, the far end against it.
            if (end == 0) {
                mesh.triangles.insert(mesh.triangles.end(), {first, first + static_cast<uint32_t>(k), first + static_cast<uint32_t>(k + 1)});
            } else {
                mesh.triangles.insert(mesh.triangles.end(), {first, first + static_cast<uint32_t>(k + 1), first + static_cast<uint32_t>(k)});
            }
        }
    }
}

double held(double value, double low, double high, double otherwise) {
    if (!(value == value)) return otherwise;    // not a number
    return std::min(std::max(value, low), high);
}

// A cloth hung in folds: a wave along its width, a little uneven as cloth is, deeper at the foot than at
// the top, where it is tied. Its two sides are a few millimetres apart, each with the wave's own normals, so
// that light rolls over the folds.
void folds(Mesh& mesh, double width, double height, double fullness) {
    constexpr double pi = 3.14159265358979323846, period = 0.3;
    const double depth = 2.1 * std::sqrt(fullness) * period / (2.0 * pi);
    const int columns = std::clamp(static_cast<int>(std::ceil(width / period * 8.0)), 8, 3200);
    auto wave = [&](double x) {
        const double phase = x / period + 0.35 * std::sin(1.7 * x) + 0.25 * std::sin(0.53 * x + 1.0);
        return depth * (0.82 + 0.18 * std::sin(0.9 * x + 0.5)) * std::sin(2.0 * pi * phase);
    };
    for (int side = 0; side < 2; ++side) {
        const uint32_t first = static_cast<uint32_t>(mesh.vertex_count());
        const double out = side == 0 ? -1.0 : 1.0;    // first the side toward its own -Y
        for (int k = 0; k <= columns; ++k) {
            const double x = -width * 0.5 + width * k / columns;
            const double slope = (wave(x + 0.002) - wave(x - 0.002)) / 0.004;
            for (const double share : {1.15, 0.8}) {    // the foot, then the top
                const Vec normal = unit(Vec{-slope * share, 1.0, 0.0}) * out;
                mesh.positions.insert(mesh.positions.end(), {static_cast<float>(x), static_cast<float>(wave(x) * share + out * 0.003), static_cast<float>(share > 1.0 ? 0.0 : height)});
                mesh.normals.insert(mesh.normals.end(), {static_cast<float>(normal.x), static_cast<float>(normal.y), static_cast<float>(normal.z)});
            }
        }
        for (int k = 0; k < columns; ++k) {
            const uint32_t foot = first + static_cast<uint32_t>(k) * 2, top = foot + 1, next = foot + 2, above = foot + 3;
            if (side == 0) mesh.triangles.insert(mesh.triangles.end(), {foot, next, above, foot, above, top});
            else mesh.triangles.insert(mesh.triangles.end(), {next, foot, top, next, top, above});
        }
    }
}

// A deck on legs: a platform 12 cm thick on 48 mm pipes, a pair for every 2.5 m across and 1.3 m deep, as stage decks stand.
void deck_on_legs(Mesh& mesh, double width, double depth, double height) {
    const double slab = std::min(0.12, height * 0.6), leg = std::min({0.048, width * 0.2, depth * 0.2});
    box(mesh, {-width * 0.5, -depth * 0.5, height - slab}, {width * 0.5, depth * 0.5, height});
    const int across = std::clamp(static_cast<int>(std::ceil(width / 2.5)), 1, 60), deep = std::clamp(static_cast<int>(std::ceil(depth / 1.3)), 1, 60);
    const double inset = std::min({0.06, width * 0.25, depth * 0.25});
    for (int i = 0; i <= across; ++i) {
        for (int j = 0; j <= deep; ++j) {
            const double x = -width * 0.5 + inset + (width - 2.0 * inset) * i / across, y = -depth * 0.5 + inset + (depth - 2.0 * inset) * j / deep;
            rod(mesh, {x, y, 0}, {x, y, height - slab}, leg, 8);
        }
    }
}

// A guard rail: posts no more than a metre and a half apart, one rail along their tops and one half way up.
void rail(Mesh& mesh, double length, double across, double height) {
    const double end = std::max(length * 0.5 - across * 0.5, 0.0), top = std::max(height - across * 0.5, across * 0.5);
    const int gaps = std::clamp(static_cast<int>(std::ceil(length / 1.5)), 1, 100);
    for (int i = 0; i <= gaps; ++i) {
        const double x = -end + 2.0 * end * i / gaps;
        rod(mesh, {x, 0, 0}, {x, 0, top}, across, 8);
    }
    for (const double z : {top, top * 0.5}) rod(mesh, {-length * 0.5, 0, z}, {length * 0.5, 0, z}, across, 8);
}

void finish(Mesh& mesh, const SetPiece& piece) {
    MeshMaterial material;
    material.name = piece.kind;
    for (int k = 0; k < 3; ++k) material.color[k] = std::min(std::max(piece.color[k], 0.0f), 1.0f);
    if (piece.kind == "mirror" || piece.kind == "ball") {    // glass over silver
        material.metallic = 1.0f;
        material.roughness = 0.1f;
    }
    if (piece.finish == "matte") material.roughness = 0.95f, material.metallic = 0.0f;
    else if (piece.finish == "satin") material.roughness = 0.45f, material.metallic = 0.0f;
    else if (piece.finish == "gloss") material.roughness = 0.12f, material.metallic = 0.0f;
    else if (piece.finish == "metal") material.roughness = 0.3f, material.metallic = 1.0f;
    mesh.materials.push_back(material);
    mesh.triangle_material.assign(mesh.triangle_count(), 0);
    if (mesh.vertex_count() == 0) return;
    for (int k = 0; k < 3; ++k) mesh.min[k] = mesh.max[k] = mesh.positions[static_cast<size_t>(k)];
    for (size_t v = 0; v < mesh.vertex_count(); ++v) {
        for (int k = 0; k < 3; ++k) {
            mesh.min[k] = std::min(mesh.min[k], mesh.positions[v * 3 + static_cast<size_t>(k)]);
            mesh.max[k] = std::max(mesh.max[k], mesh.positions[v * 3 + static_cast<size_t>(k)]);
        }
    }
}

// Box truss along X: four chords, a square frame at every bay's end and one diagonal a side in
// every bay, leaning the other way from bay to bay. Its side is measured over the outside of the chords.
void truss(Mesh& mesh, double length_m, double side) {
    const double chord = std::min(std::max(side * 0.17, 0.02), 0.06);    // 5 cm tube on 29 cm truss
    const double brace = chord * 0.45;
    const double reach = (side - chord) * 0.5;    // from the middle to a chord's own middle
    const Vec corners[4] = {{0, -reach, chord * 0.5}, {0, reach, chord * 0.5}, {0, reach, side - chord * 0.5}, {0, -reach, side - chord * 0.5}};
    const double half = length_m * 0.5;
    for (const Vec& corner : corners) tube(mesh, {-half, corner.y, corner.z}, {half, corner.y, corner.z}, chord);
    const int bays = std::max(1, std::min(static_cast<int>(std::lround(length_m / side)), 400));
    const double bay = (length_m - chord) / bays;
    for (int b = 0; b <= bays; ++b) {
        const double x = -half + chord * 0.5 + bay * b;
        for (int k = 0; k < 4; ++k) {
            const Vec a = corners[k], c = corners[(k + 1) % 4];
            tube(mesh, {x, a.y, a.z}, {x, c.y, c.z}, brace);    // the frame at the bay's end
            if (b < bays) {
                const bool lean = (b + k) % 2 == 0;
                tube(mesh, {lean ? x : x + bay, a.y, a.z}, {lean ? x + bay : x, c.y, c.z}, brace);
            }
        }
    }
}

// Triangle truss along X: two bottom chords and one at the apex, a triangular frame at every bay's
// end and a diagonal on each of its three sides. `side` is its width over the bottom chords.
void triangle(Mesh& mesh, double length_m, double side) {
    const double chord = std::min(std::max(side * 0.17, 0.02), 0.06);
    const double brace = chord * 0.45;
    const double reach = (side - chord) * 0.5;
    const double rise = reach * std::sqrt(3.0);    // an equilateral triangle between the chords' middles
    const Vec corners[3] = {{0, -reach, chord * 0.5}, {0, reach, chord * 0.5}, {0, 0, chord * 0.5 + rise}};
    const double half = length_m * 0.5;
    for (const Vec& corner : corners) rod(mesh, {-half, corner.y, corner.z}, {half, corner.y, corner.z}, chord, 8);
    const int bays = std::max(1, std::min(static_cast<int>(std::lround(length_m / side)), 400));
    const double bay = (length_m - chord) / bays;
    for (int b = 0; b <= bays; ++b) {
        const double x = -half + chord * 0.5 + bay * b;
        for (int k = 0; k < 3; ++k) {
            const Vec a = corners[k], c = corners[(k + 1) % 3];
            tube(mesh, {x, a.y, a.z}, {x, c.y, c.z}, brace);
            if (b < bays) {
                const bool lean = (b + k) % 2 == 0;
                tube(mesh, {lean ? x : x + bay, a.y, a.z}, {lean ? x + bay : x, c.y, c.z}, brace);
            }
        }
    }
}

// `part`, turned by `angle` about Z and moved by `offset`, added to `mesh`.
void append_turned(Mesh& mesh, const Mesh& part, double angle, Vec offset) {
    const double c = std::cos(angle), s = std::sin(angle);
    const uint32_t first = static_cast<uint32_t>(mesh.vertex_count());
    for (size_t v = 0; v < part.vertex_count(); ++v) {
        const double x = part.positions[v * 3], y = part.positions[v * 3 + 1], z = part.positions[v * 3 + 2];
        mesh.positions.insert(mesh.positions.end(), {static_cast<float>(c * x - s * y + offset.x), static_cast<float>(s * x + c * y + offset.y), static_cast<float>(z + offset.z)});
        const double nx = part.normals[v * 3], ny = part.normals[v * 3 + 1];
        mesh.normals.insert(mesh.normals.end(), {static_cast<float>(c * nx - s * ny), static_cast<float>(s * nx + c * ny), part.normals[v * 3 + 2]});
    }
    for (uint32_t index : part.triangles) mesh.triangles.push_back(first + index);
}

// A ring of straight lengths of truss, about a metre each, their middles on the circle.
void circle(Mesh& mesh, double diameter, double side) {
    const double radius = diameter * 0.5;
    const int pieces = std::max(8, std::min(static_cast<int>(std::lround(3.14159265358979323846 * diameter / 1.0)), 96));
    const double step = 2.0 * 3.14159265358979323846 / pieces;
    const double length = 2.0 * radius * std::sin(step * 0.5);
    Mesh part;
    truss(part, length, side);
    for (int k = 0; k < pieces; ++k) {
        const double middle = step * (k + 0.5);
        const double inner = radius * std::cos(step * 0.5);    // the chord's middle lies a little inside the circle
        append_turned(mesh, part, middle + 3.14159265358979323846 * 0.5, {inner * std::cos(middle), inner * std::sin(middle), 0});
    }
}

// Two arms along X and Y from a corner block at the origin.
void corner(Mesh& mesh, double arm, double side) {
    box(mesh, {-side * 0.5, -side * 0.5, 0}, {side * 0.5, side * 0.5, side});
    Mesh part;
    truss(part, arm, side);
    append_turned(mesh, part, 0.0, {side * 0.5 + arm * 0.5, 0, 0});
    append_turned(mesh, part, 3.14159265358979323846 * 0.5, {0, side * 0.5 + arm * 0.5, 0});
}

// A round body between level rings, from the lowest up: each an ellipse about its middle. Smooth all over, closed at both ends.
struct Ring {
    Vec middle;
    double across, deep;
};
void loft(Mesh& mesh, const std::vector<Ring>& rings, int sides) {
    constexpr double turn = 2.0 * 3.14159265358979323846;
    const uint32_t first = static_cast<uint32_t>(mesh.vertex_count()), count = static_cast<uint32_t>(sides);
    auto at = [&](size_t r, double angle) { return rings[r].middle + Vec{rings[r].across * std::cos(angle), rings[r].deep * std::sin(angle), 0.0}; };
    auto put = [&mesh](Vec p, Vec n) {
        mesh.positions.insert(mesh.positions.end(), {static_cast<float>(p.x), static_cast<float>(p.y), static_cast<float>(p.z)});
        mesh.normals.insert(mesh.normals.end(), {static_cast<float>(n.x), static_cast<float>(n.y), static_cast<float>(n.z)});
    };
    for (size_t r = 0; r < rings.size(); ++r) {
        for (int k = 0; k < sides; ++k) {
            const double angle = turn * k / sides;
            const Vec along = at(std::min(r + 1, rings.size() - 1), angle) - at(r > 0 ? r - 1 : 0, angle);
            const Vec round{-rings[r].across * std::sin(angle), rings[r].deep * std::cos(angle), 0.0};
            put(at(r, angle), unit(cross(round, along)));
        }
    }
    for (size_t r = 0; r + 1 < rings.size(); ++r) {
        for (uint32_t k = 0; k < count; ++k) {
            const uint32_t low = first + static_cast<uint32_t>(r) * count, a = low + k, b = low + (k + 1) % count;
            mesh.triangles.insert(mesh.triangles.end(), {a, b, b + count, a, b + count, a + count});
        }
    }
    for (int end = 0; end < 2; ++end) {
        const Ring& ring = end == 0 ? rings.front() : rings.back();
        const uint32_t middle = static_cast<uint32_t>(mesh.vertex_count());
        const Vec way{0.0, 0.0, end == 0 ? -1.0 : 1.0};
        put(ring.middle, way);
        for (int k = 0; k < sides; ++k) put(ring.middle + Vec{ring.across * std::cos(turn * k / sides), ring.deep * std::sin(turn * k / sides), 0.0}, way);
        for (uint32_t k = 0; k < count; ++k) {
            const uint32_t a = middle + 1 + k, b = middle + 1 + (k + 1) % count;
            if (end == 0) mesh.triangles.insert(mesh.triangles.end(), {middle, b, a});
            else mesh.triangles.insert(mesh.triangles.end(), {middle, a, b});
        }
    }
}

// A figure like a tailor's dummy, `h` tall, facing its own -Y: enough to be read as a person and to
// take the light as one. `sides` how round it is.
void person(Mesh& mesh, double h, int sides = 14, bool hands_up = false) {
    auto body = [&](std::vector<Ring> rings, double x) {
        for (Ring& ring : rings) ring = {{(ring.middle.x + x) * h, ring.middle.y * h, ring.middle.z * h}, ring.across * h, ring.deep * h};
        loft(mesh, rings, sides);
    };
    body({{{0, 0, 0.455}, 0.060, 0.045}, {{0, 0.004, 0.49}, 0.090, 0.060}, {{0, 0.006, 0.53}, 0.096, 0.066}, {{0, 0, 0.60}, 0.076, 0.055}, {{0, -0.004, 0.67}, 0.088, 0.062},
          {{0, -0.006, 0.735}, 0.103, 0.070}, {{0, 0, 0.79}, 0.112, 0.060}, {{0, 0.002, 0.815}, 0.090, 0.046}, {{0, 0.002, 0.832}, 0.045, 0.036}, {{0, 0, 0.88}, 0.030, 0.032}}, 0.0);
    std::vector<Ring> head;
    for (const double share : {-0.97, -0.75, -0.4, 0.0, 0.4, 0.72, 0.92, 1.0}) {    // an egg, narrower at the chin
        const double wide = std::sqrt(std::max(0.02, 1.0 - share * share)) * (share < 0.0 ? 1.0 + 0.18 * share : 1.0);
        head.push_back({{0, -0.010 - 0.006 * (1.0 - share), 0.932 + 0.068 * share}, 0.045 * wide, 0.056 * wide});
    }
    body(head, 0.0);
    for (const double side : {-1.0, 1.0}) {
        body({{{0, 0.004, 0.02}, 0.021, 0.026}, {{0, 0.004, 0.06}, 0.021, 0.025}, {{0, 0.008, 0.19}, 0.034, 0.038}, {{0, 0.0, 0.275}, 0.031, 0.033}, {{0, -0.002, 0.38}, 0.043, 0.046}, {{0, 0, 0.485}, 0.050, 0.055}}, side * 0.052);
        // A shoe.
        body({{{side * 0.004, -0.030, 0.0}, 0.029, 0.072}, {{side * 0.004, -0.030, 0.015}, 0.028, 0.071}, {{side * 0.003, -0.018, 0.034}, 0.022, 0.048}, {{0, 0.002, 0.05}, 0.018, 0.024}}, side * 0.052);
        if (hands_up) {
            body({{{0, 0, 0.77}, 0.026, 0.028}, {{side * 0.030, -0.01, 0.83}, 0.027, 0.029}, {{side * 0.045, -0.02, 0.93}, 0.021, 0.022}, {{side * 0.030, -0.03, 1.05}, 0.015, 0.016}, {{side * 0.025, -0.03, 1.09}, 0.020, 0.012}, {{side * 0.022, -0.03, 1.13}, 0.008, 0.006}}, side * 0.108);
        } else {
            body({{{side * 0.040, -0.035, 0.415}, 0.006, 0.012}, {{side * 0.040, -0.034, 0.445}, 0.012, 0.021}, {{side * 0.040, -0.028, 0.485}, 0.015, 0.018}, {{side * 0.034, -0.008, 0.60}, 0.021, 0.023}, {{side * 0.024, 0.004, 0.70}, 0.025, 0.028},
                  {{side * 0.010, 0.002, 0.775}, 0.028, 0.032}, {{0, 0.001, 0.808}, 0.014, 0.018}}, side * 0.108);
        }
    }
}

// The same from few faces, some 130: for a crowd of thousands, and for one on a page.
void plain_person(Mesh& mesh, double h, bool hands_up) {
    auto body = [&](std::vector<Ring> rings, int sides) {
        for (Ring& ring : rings) ring = {ring.middle * h, ring.across * h, ring.deep * h};
        loft(mesh, rings, sides);
    };
    body({{{0, 0, 0}, 0.075, 0.055}, {{0, 0, 0.47}, 0.090, 0.058}, {{0, 0, 0.60}, 0.076, 0.052}, {{0, 0, 0.78}, 0.115, 0.062}, {{0, 0, 0.84}, 0.040, 0.034}}, 6);
    body({{{0, 0, 0.84}, 0.030, 0.034}, {{0, -0.01, 0.93}, 0.050, 0.060}, {{0, -0.01, 1.0}, 0.018, 0.020}}, 6);
    for (const double side : {-1.0, 1.0}) {
        if (hands_up) body({{{side * 0.112, 0, 0.77}, 0.028, 0.028}, {{side * 0.140, -0.03, 1.13}, 0.014, 0.012}}, 4);
        else body({{{side * 0.150, -0.03, 0.43}, 0.014, 0.018}, {{side * 0.118, 0, 0.80}, 0.030, 0.032}}, 4);
    }
}

// An audience standing in a field `width` across and `depth` deep, about one and a half people to a
// square metre, set out in rows with a little give, each as tall as `tall` give or take a tenth,
// some with their hands up. The same field always gives the same crowd.
void crowd(Mesh& mesh, double width, double depth, double tall, bool plain) {
    uint32_t seed = 0x9E3779B9u;
    auto next = [&seed]() {
        seed ^= seed << 13;
        seed ^= seed >> 17;
        seed ^= seed << 5;
        return static_cast<double>(seed & 0xFFFFFF) / static_cast<double>(0x1000000);
    };
    const double spacing = 0.8;    // about 1.5 to a square metre
    const int across = std::max(1, std::min(static_cast<int>(width / spacing), 200));
    const int rows = std::max(1, std::min(static_cast<int>(depth / spacing), 200));
    for (int row = 0; row < rows; ++row) {
        for (int k = 0; k < across; ++k) {
            const double x = -width * 0.5 + (k + 0.5 + (next() - 0.5) * 0.6 + (row % 2) * 0.5) * width / (across + 0.5);
            const double y = -depth * 0.5 + (row + 0.5 + (next() - 0.5) * 0.5) * depth / rows;
            const double h = tall * (0.9 + 0.2 * next());
            Mesh one;
            const bool hands_up = next() < 0.25;    // a quarter with their hands in the air
            if (plain || across * rows > 1500) plain_person(one, h, hands_up);
            else person(one, h, 7, hands_up);
            // Facing the stage, which is upstage of them (+Y), more or less.
            append_turned(mesh, one, 3.14159265358979323846 + (next() - 0.5) * 0.6, {x, y, 0});
        }
    }
}

constexpr double kPi = 3.14159265358979323846;
constexpr int kBallRows = 24;    // rows of tiles from pole to pole: about 730 tiles, each some two centimetres on a 50 cm ball

// A panel with its glass at the mirror's face and two centimetres of back behind it.
void mirror(Mesh& mesh, const MirrorFace& glass) {
    const Vec middle{glass.middle[0], glass.middle[1], glass.middle[2]};
    const Vec across = Vec{glass.across[0], glass.across[1], glass.across[2]} * glass.half_width;
    const Vec up = Vec{glass.up[0], glass.up[1], glass.up[2]} * glass.half_height;
    const Vec back = Vec{glass.normal[0], glass.normal[1], glass.normal[2]} * -0.02;
    const Vec near[4] = {middle - across - up, middle + across - up, middle + across + up, middle - across + up};
    const Vec far[4] = {near[0] + back, near[1] + back, near[2] + back, near[3] + back};
    prism(mesh, near, far);
}

// Flat tiles in rows round a sphere standing on its foot, and a plain ball just inside them that closes the joints.
void ball(Mesh& mesh, double radius) {
    const Vec middle{0, 0, radius};
    for (int inside = 1; inside >= 0; --inside) {
        const double r = inside ? radius * 0.985 : radius;
        for (int row = 0; row < kBallRows; ++row) {
            const double low = -kPi * 0.5 + kPi * row / kBallRows, high = low + kPi / kBallRows;
            const int count = std::max(4, static_cast<int>(std::lround(2.0 * kBallRows * std::cos((low + high) * 0.5))));
            for (int k = 0; k < count; ++k) {
                const double from = 2.0 * kPi * k / count, to = 2.0 * kPi * (k + 1) / count;
                auto at = [&](double lat, double turn) { return middle + Vec{std::cos(lat) * std::cos(turn), std::cos(lat) * std::sin(turn), std::sin(lat)} * r; };
                face(mesh, at(low, from), at(low, to), at(high, to), at(high, from));
            }
        }
    }
}

}  // namespace

MirrorFace mirror_face(const SetPiece& piece) {
    MirrorFace glass;
    glass.half_width = held(piece.width, 0.001, 100.0, 1.0) * 0.5;
    glass.half_height = held(piece.height, 0.001, 100.0, 1.0) * 0.5;
    const double lean = held(piece.tilt, -90.0, 90.0, 0.0) * kPi / 180.0;
    // Leaning back, its top goes upstage (+Y) and its glass, toward the house, comes to look up.
    glass.normal[1] = -std::cos(lean);
    glass.normal[2] = std::sin(lean);
    glass.up[1] = std::sin(lean);
    glass.up[2] = std::cos(lean);
    // On its lowest corner: of the glass or of the back two centimetres behind it.
    const double lowest = -glass.half_height * std::cos(lean) + std::min(0.0, -0.02 * std::sin(lean));
    glass.middle[2] = -lowest;
    return glass;
}

double mirror_ball_radius(const SetPiece& piece) { return held(piece.width, 0.05, 10.0, 0.5) * 0.5; }

std::vector<MirrorTile> mirror_tiles(const SetPiece& piece) {
    std::vector<MirrorTile> tiles;
    const double radius = mirror_ball_radius(piece);
    for (int row = 0; row < kBallRows; ++row) {
        const double lat = -kPi * 0.5 + kPi * (row + 0.5) / kBallRows;
        const int count = std::max(4, static_cast<int>(std::lround(2.0 * kBallRows * std::cos(lat))));
        for (int k = 0; k < count; ++k) {
            const double turn = 2.0 * kPi * (k + 0.5) / count;
            MirrorTile tile;
            tile.normal[0] = std::cos(lat) * std::cos(turn);
            tile.normal[1] = std::cos(lat) * std::sin(turn);
            tile.normal[2] = std::sin(lat);
            tile.width = 2.0 * kPi * radius * std::cos(lat) / count;
            tile.height = kPi * radius / kBallRows;
            tiles.push_back(tile);
        }
    }
    return tiles;
}

double stride_length(double height) { return gear::kStep * 4.0 * std::clamp(height, 0.3, 3.0); }

bool is_piece_pose(std::string_view pose) { return gear::is_pose(pose); }

bool is_piece_kind(std::string_view kind) {
    return gear::is_kind(kind) || kind == "deck" || kind == "drape" || kind == "truss" || kind == "box" || kind == "person" || kind == "circle" || kind == "corner" || kind == "model" ||
           kind == "triangle" || kind == "pipe" || kind == "boom" || kind == "crowd" || kind == "stairs" || kind == "rail" || kind == "mirror" || kind == "ball";
}

SetPiece default_piece(std::string_view kind) {
    SetPiece piece;
    piece.kind = std::string(is_piece_kind(kind) ? kind : std::string_view("box"));
    auto shade = [&piece](float grey) { piece.color[0] = piece.color[1] = piece.color[2] = grey; };
    if (gear::usual(piece.kind, piece)) return piece;
    if (piece.kind == "deck") {    // a riser of two decks, 2.44 m by 2.44 m, 60 cm up
        piece.width = 2.44, piece.depth = 2.44, piece.height = 0.6;
        shade(0.03f);
    } else if (piece.kind == "drape") {    // a black backdrop
        piece.width = 12.0, piece.depth = 0.04, piece.height = 7.0;
        piece.fullness = 0.5;
        shade(0.012f);
    } else if (piece.kind == "truss") {    // twelve metres of 29 cm box truss
        piece.width = 12.0, piece.depth = 0.29, piece.height = 0.29;
        shade(0.45f);
    } else if (piece.kind == "person") {
        piece.width = 0.5, piece.depth = 0.3, piece.height = 1.75;
        shade(0.25f);
    } else if (piece.kind == "circle") {    // a ring of 29 cm box truss, eight metres across
        piece.width = 8.0, piece.depth = 0.29, piece.height = 0.29;
        shade(0.45f);
    } else if (piece.kind == "corner") {    // a corner of 29 cm box truss, two metre arms
        piece.width = 2.0, piece.depth = 0.29, piece.height = 0.29;
        shade(0.45f);
    } else if (piece.kind == "triangle") {    // eight metres of 29 cm triangle truss
        piece.width = 8.0, piece.depth = 0.29, piece.height = 0.29;
        shade(0.45f);
    } else if (piece.kind == "pipe") {    // a ten metre bar of 48 mm pipe, as theatres fly
        piece.width = 10.0, piece.depth = 0.048, piece.height = 0.048;
        shade(0.04f);
    } else if (piece.kind == "boom") {    // a 3 m upright of 48 mm pipe on a base plate 45 cm square
        piece.width = 0.45, piece.depth = 0.048, piece.height = 3.0;
        shade(0.04f);
    } else if (piece.kind == "crowd") {    // an audience twelve metres across and eight deep
        piece.width = 12.0, piece.depth = 8.0, piece.height = 1.75;
        shade(0.12f);
    } else if (piece.kind == "stairs") {    // up onto a 60 cm riser: a metre and twenty wide, four steps
        piece.width = 1.2, piece.depth = 1.2, piece.height = 0.6;
        shade(0.03f);
    } else if (piece.kind == "rail") {    // along one side of an eight foot deck, 42 inches high
        piece.width = 2.44, piece.depth = 0.048, piece.height = 1.07;
        shade(0.03f);
    } else if (piece.kind == "mirror") {    // a dressing mirror's size, upright
        piece.width = 1.0, piece.depth = 0.02, piece.height = 2.0;
        shade(0.9f);
    } else if (piece.kind == "ball") {    // a 50 cm ball turning once in forty seconds
        piece.width = 0.5, piece.depth = 0.5, piece.height = 0.5;
        piece.spin = 1.5;
        shade(0.9f);
    } else {
        piece.width = 1.0, piece.depth = 1.0, piece.height = 1.0;
        shade(0.08f);
    }
    return piece;
}

Mesh piece_mesh(const SetPiece& piece) {
    Mesh mesh;
    if (piece.kind == "model") return mesh;    // its file is its shape: placed_piece_mesh
    if (gear::is_kind(piece.kind)) return gear::shape(piece);
    if (piece.kind == "person" && piece.skin > 0) return gear::dressed_person(piece);
    const double width = held(piece.width, 0.001, 100.0, 1.0);
    const double depth = held(piece.depth, 0.001, 100.0, 1.0);
    const double height = held(piece.height, 0.001, 100.0, 1.0);
    if (piece.kind == "truss") {
        truss(mesh, width, std::min(depth, 2.0));
    } else if (piece.kind == "person") {
        person(mesh, std::min(height, 3.0));
    } else if (piece.kind == "circle") {
        circle(mesh, std::max(width, 1.0), std::min(depth, 2.0));
    } else if (piece.kind == "corner") {
        corner(mesh, width, std::min(depth, 2.0));
    } else if (piece.kind == "crowd") {
        crowd(mesh, std::min(width, 160.0), std::min(depth, 160.0), std::min(height, 2.5), piece.plain);
    } else if (piece.kind == "triangle") {
        triangle(mesh, width, std::min(depth, 2.0));
    } else if (piece.kind == "pipe") {
        // Lying along X with its underside at its foot: what hangs on it hangs from there.
        const double across = std::min(depth, 0.5);
        rod(mesh, {-width * 0.5, 0, across * 0.5}, {width * 0.5, 0, across * 0.5}, across, 12);
    } else if (piece.kind == "boom") {
        // Standing on a base plate `width` square, one centimetre thick.
        const double plate = std::min(width, 3.0);
        box(mesh, {-plate * 0.5, -plate * 0.5, 0}, {plate * 0.5, plate * 0.5, 0.01});
        rod(mesh, {0, 0, 0.01}, {0, 0, std::max(height, 0.02)}, std::min(depth, 0.5), 12);
    } else if (piece.kind == "rail") {
        rail(mesh, width, std::min(depth, 0.2), height);
    } else if (piece.kind == "drape") {
        const double fullness = held(piece.fullness, 0.0, 1.0, 0.0);
        if (fullness < 0.01 || !piece.picture.empty()) box(mesh, {-width * 0.5, -0.02, 0}, {width * 0.5, 0.02, height});    // a printed cloth hangs flat
        else folds(mesh, width, height, fullness);
    } else if (piece.kind == "deck" && piece.legs && height > 0.1) {
        deck_on_legs(mesh, width, depth, height);
    } else if (piece.kind == "mirror") {
        mirror(mesh, mirror_face(piece));
    } else if (piece.kind == "ball") {
        ball(mesh, mirror_ball_radius(piece));
    } else if (piece.kind == "stairs") {
        // Solid steps from the floor, each a little higher, the top one at `height` and at its +Y end:
        // set in front of a deck as tall, they climb onto it.
        const int steps = std::clamp(static_cast<int>(std::lround(height / 0.18)), 1, 60);
        const double tread = depth / steps;
        for (int k = 0; k < steps; ++k) {
            box(mesh, {-width * 0.5, -depth * 0.5 + k * tread, 0}, {width * 0.5, -depth * 0.5 + (k + 1) * tread, height * (k + 1) / steps});
        }
    } else {
        box(mesh, {-width * 0.5, -depth * 0.5, 0}, {width * 0.5, depth * 0.5, height});
    }
    finish(mesh, piece);
    return mesh;
}

void piece_bounds(const SetPiece& piece, double low[3], double high[3]) {
    const Mesh mesh = piece_mesh(piece);
    for (int k = 0; k < 3; ++k) {
        low[k] = mesh.min[k];
        high[k] = mesh.max[k];
    }
}

bool usable_walk(const WalkPath& walk) {
    if (walk.points.empty() || walk.points.size() > 50 || !(walk.speed >= 50.0 && walk.speed <= 10000.0) || !(walk.rest >= 0.0 && walk.rest <= 3600.0)) return false;
    return std::all_of(walk.points.begin(), walk.points.end(), [](const auto& point) { return std::fabs(point[0]) <= 500000.0 && std::fabs(point[1]) <= 500000.0; });
}

std::vector<PlacedPiece> parse_pieces(std::string_view text) {
    std::vector<PlacedPiece> out;
    json::Value root;
    if (!json::parse(text, root)) return out;
    const json::Value* list = root.get("pieces");
    if (!list) return out;
    for (const json::Value& entry : list->array) {
        const json::Value* id = entry.get("id");
        const json::Value* kind = entry.get("kind");
        if (!id || id->type != json::Value::Type::String || id->string.empty() || !kind || !is_piece_kind(kind->string)) continue;
        if (kind->string == "model") {
            // A model: its file (a plain name), what its numbers are and which way up; it is as big as it is.
            const json::Value* file = entry.get("file");
            const json::Value* units = entry.get("units");
            const json::Value* up = entry.get("up");
            const std::string name = file ? file->string : std::string();
            std::string lower = name;
            for (char& c : lower) c = static_cast<char>(c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c);
            auto ends = [&lower](const char* ending) { const size_t n = std::strlen(ending); return lower.size() > n && lower.compare(lower.size() - n, n, ending) == 0; };
            const bool plain = !name.empty() && name.find_first_of("/\\") == std::string::npos && name != "." && name != ".." &&
                               (ends(".glb") || ends(".gltf") || ends(".fbx") || ends(".dxf") || ends(".3ds") || ends(".obj"));    // what load_model_file reads
            const std::string unit = units ? units->string : std::string();
            const std::string axis = up ? up->string : std::string();
            if (!plain || !(unit.empty() || unit == "mm" || unit == "cm" || unit == "m" || unit == "in" || unit == "ft") || !(axis.empty() || axis == "y" || axis == "z")) continue;
        }
        bool seen = false;
        for (const PlacedPiece& earlier : out) seen = seen || earlier.id == id->string;
        if (seen) continue;
        PlacedPiece placed;
        placed.id = id->string;
        if (const json::Value* name = entry.get("name")) placed.name = name->string;
        placed.piece = default_piece(kind->string);
        if (const json::Value* picture = entry.get("picture")) {
            if (picture->type == json::Value::Type::String && (placed.piece.kind == "drape" || placed.piece.kind == "box" || placed.piece.kind == "deck")) {
                placed.piece.picture = picture->string;
            }
        }
        if (placed.piece.kind == "model") {
            placed.piece.file = entry.get("file")->string;
            if (const json::Value* units = entry.get("units")) placed.piece.units = units->string;
            if (const json::Value* up = entry.get("up")) placed.piece.up = up->string;
        }
        // A number in bounds, or what the kind usually has; out of bounds and the entry is not used.
        bool usable = true;
        auto number = [&](const char* key, double otherwise, double low, double high) {
            const json::Value* value = entry.get(key);
            if (!value) return otherwise;
            if (value->type != json::Value::Type::Number || !std::isfinite(value->number) || value->number < low || value->number > high) {
                usable = false;
                return otherwise;
            }
            return value->number;
        };
        placed.piece.width = number("width", placed.piece.width * 1000.0, 1.0, 100000.0) / 1000.0;
        placed.piece.depth = number("depth", placed.piece.depth * 1000.0, 1.0, 100000.0) / 1000.0;
        placed.piece.height = number("height", placed.piece.height * 1000.0, 1.0, 100000.0) / 1000.0;
        if (placed.piece.kind == "drape") placed.piece.fullness = number("fullness", placed.piece.fullness, 0.0, 1.0);
        if (const json::Value* legs = entry.get("legs")) placed.piece.legs = placed.piece.kind == "deck" && legs->type == json::Value::Type::Bool && legs->boolean;
        if (const json::Value* finish = entry.get("finish")) {
            if (finish->type == json::Value::Type::String) placed.piece.finish = finish->string;
        }
        if (placed.piece.kind == "person") {
            placed.piece.skin = static_cast<int>(number("skin", 0.0, 0.0, 6.0));
            if (const json::Value* pose = entry.get("pose")) {
                if (pose->type == json::Value::Type::String && is_piece_pose(pose->string)) placed.piece.pose = pose->string;    // one not known: standing
            }
            if (const json::Value* trousers = entry.get("lower"); trousers && trousers->size() == 3) {
                for (size_t k = 0; k < 3; ++k) placed.piece.lower[k] = static_cast<float>(std::min(std::max(trousers->array[k].num(0.0), 0.0), 1.0));
            }
        }
        if (placed.piece.kind == "mirror") placed.piece.tilt = number("tilt", placed.piece.tilt, -90.0, 90.0);
        if (placed.piece.kind == "ball") placed.piece.spin = number("spin", placed.piece.spin, -60.0, 60.0);
        const double x = number("x", 0.0, -500000.0, 500000.0);
        const double y = number("y", 0.0, -500000.0, 500000.0);
        const double z = number("z", 0.0, -500000.0, 500000.0);
        const double turn = number("turn", 0.0, -360.0, 360.0);
        const double rx = number("rx", 0.0, -360.0, 360.0);
        const double ry = number("ry", 0.0, -360.0, 360.0);
        if (const json::Value* colour = entry.get("colour")) {
            if (colour->size() == 3) {
                for (size_t k = 0; k < 3; ++k) {
                    const double part = colour->array[k].num(-1.0);
                    if (part < 0.0 || part > 1.0) usable = false;
                    else placed.piece.color[k] = static_cast<float>(part);
                }
            } else {
                usable = false;
            }
        }
        placed.tracker = static_cast<int>(number("tracker", 0.0, 0.0, 65535.0));
        if (const json::Value* follow = entry.get("follow_height")) placed.follow_height = follow->type == json::Value::Type::Bool && follow->boolean;
        if (!usable) continue;
        if (const json::Value* walk = entry.get("walk")) {
            const json::Value* points = walk->get("points");
            WalkPath way;
            for (size_t k = 0; points && k < points->array.size(); ++k) {
                const json::Value& point = points->array[k];
                way.points.push_back({point.size() == 2 ? point.array[0].num(1e12) : 1e12, point.size() == 2 ? point.array[1].num(1e12) : 1e12});
            }
            if (const json::Value* speed = walk->get("speed")) way.speed = speed->num(-1.0);
            if (const json::Value* rest = walk->get("rest")) way.rest = rest->num(-1.0);
            if (const json::Value* round = walk->get("round")) way.round = round->type == json::Value::Type::Bool && round->boolean;
            if (usable_walk(way)) placed.walk = way;    // otherwise it stands where it is put
        }
        placed.world = piece_place(x, y, z, turn, rx, ry);
        out.push_back(std::move(placed));
    }
    return out;
}

std::string pieces_path(std::string_view mvr_path) {
    std::string path(mvr_path);
    if (path.size() >= 4 && text::iequals(std::string_view(path).substr(path.size() - 4), ".mvr")) path.resize(path.size() - 4);
    return path + ".pieces.json";
}

Transform piece_place(double x, double y, double z, double turn_degrees, double rx, double ry) {
    Transform place;
    const double degrees[3] = {rx, ry, turn_degrees};
    set_turn_angles(place, degrees);
    for (double* axis : {place.u, place.v, place.w}) {
        for (int k = 0; k < 3; ++k) axis[k] += 0.0;    // never a negative zero in a written matrix
    }
    place.o[0] = x;
    place.o[1] = y;
    place.o[2] = z;
    return place;
}

void resolve_models(std::vector<PlacedPiece>& pieces, const std::string& models_dir) {
    for (PlacedPiece& placed : pieces) {
        if (placed.piece.kind == "model" && !models_dir.empty()) placed.model_path = models_dir + "/" + placed.piece.file;
    }
}

std::string models_folder(const std::string& fixture_library) {
    std::string folder = fixture_library;
    while (!folder.empty() && (folder.back() == '/' || folder.back() == '\\')) folder.pop_back();
    const size_t cut = folder.find_last_of("/\\");
    return (cut == std::string::npos ? std::string(".") : folder.substr(0, cut)) + "/models";
}

Mesh placed_piece_mesh(const PlacedPiece& placed) {
    if (placed.piece.kind != "model") return dressed_piece_mesh(placed.piece);
    if (placed.model_path.empty()) return Mesh();
    MeshResult loaded = load_model_file(placed.model_path, placed.piece.units, placed.piece.up);
    return loaded.ok ? std::move(loaded.mesh) : Mesh();
}

Mesh dressed_piece_mesh(const SetPiece& piece) {
    Mesh mesh = piece_mesh(piece);
    if (piece.picture.empty() || (piece.kind != "drape" && piece.kind != "box" && piece.kind != "deck") || mesh.vertex_count() < 4) return mesh;
    std::ifstream file = read_stream(piece.picture);
    if (!file) return mesh;
    std::vector<uint8_t> bytes((std::istreambuf_iterator<char>(file)), std::istreambuf_iterator<char>());
    if (bytes.empty() || bytes.size() > (size_t(64) << 20)) return mesh;
    // The first face a box is made with is the side toward its own -Y, the house's side: corners
    // low left, low right, high right, high left, as one looks at it. The picture's top left is high left.
    mesh.uvs.assign(mesh.vertex_count() * 2, 0.0f);
    const float corners[8] = {0, 1, 1, 1, 1, 0, 0, 0};
    for (int k = 0; k < 8; ++k) mesh.uvs[static_cast<size_t>(k)] = corners[k];
    MeshMaterial picture;
    picture.name = "picture";
    std::string lower = piece.picture;
    for (char& c : lower) c = static_cast<char>(c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c);
    auto ends = [&lower](const char* ending) { const size_t n = std::strlen(ending); return lower.size() >= n && lower.compare(lower.size() - n, n, ending) == 0; };
    picture.image_type = ends(".png") ? "image/png" : ends(".jpg") || ends(".jpeg") ? "image/jpeg" : ends(".bmp") ? "image/bmp" : "";
    picture.image = std::move(bytes);
    mesh.materials.push_back(picture);
    mesh.triangle_material[0] = mesh.triangle_material[1] = static_cast<uint32_t>(mesh.materials.size() - 1);
    return mesh;
}

}  // namespace viz
