#include "vizcore/plot_lines.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <unordered_map>
#include <unordered_set>

namespace viz {

namespace {

struct Flat {    // a place as the view has it: along, up, and how near
    double x = 0, y = 0, z = 0;
};

// Two faces that meet at less than this are one rounded surface: its edge is only drawn where it is the outline.
const double kCreaseCosine = std::cos(38.0 * 3.14159265358979323846 / 180.0);
const double kNearly = 6.0;       // millimetres of depth that still count as the same surface
const double kShortestRun = 3.0;  // pixels: a shorter piece of a longer line is an accident of the raster

struct Edge {
    uint32_t a = 0, b = 0;
    // Which way each of its two faces lies from it, square to it, in the view's terms (all lengths
    // in millimetres). Told by that and not by the faces' normals, because files list the corners of
    // neighbouring faces either way round.
    double first[3] = {0, 0, 0}, second[3] = {0, 0, 0};
    double sides[2] = {0, 0};    // and on which side of it each lies on the drawing
    int faces = 0;
};

double dot(const double a[3], const double b[3]) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }

// Whether a line belongs there at all, seen or not: where one face ends, where two meet at an angle,
// and where a rounded surface turns away.
bool is_line(const Edge& edge) {
    if (edge.faces != 2) return true;
    if (edge.sides[0] * edge.sides[1] > 0.0) return true;
    return -dot(edge.first, edge.second) < kCreaseCosine;
}

struct Canvas {
    int width = 0, height = 0;
    std::vector<float> depth;
    std::vector<uint8_t> tone;
};

// The places of a mesh, those that fall together made one.
void weld(const Mesh& mesh, std::vector<uint32_t>& which, std::vector<uint32_t>& kept) {
    const size_t count = mesh.vertex_count();
    which.resize(count);
    struct Key {
        int64_t x, y, z;
        bool operator==(const Key& other) const { return x == other.x && y == other.y && z == other.z; }
    };
    struct Hash {
        size_t operator()(const Key& key) const {
            return static_cast<size_t>(key.x * 73856093LL) ^ static_cast<size_t>(key.y * 19349663LL) ^ static_cast<size_t>(key.z * 83492791LL);
        }
    };
    std::unordered_map<Key, uint32_t, Hash> seen;
    seen.reserve(count);
    for (size_t k = 0; k < count; ++k) {
        const auto round = [&](int axis) { return static_cast<int64_t>(std::llround(static_cast<double>(mesh.positions[k * 3 + static_cast<size_t>(axis)]) * 5000.0)); };    // a fifth of a millimetre
        const auto found = seen.emplace(Key{round(0), round(1), round(2)}, static_cast<uint32_t>(kept.size()));
        if (found.second) kept.push_back(static_cast<uint32_t>(k));
        which[k] = found.first->second;
    }
}

void fill(Canvas& canvas, const Flat corner[3], uint8_t tone) {
    const double area = (corner[1].x - corner[0].x) * (corner[2].y - corner[0].y) - (corner[2].x - corner[0].x) * (corner[1].y - corner[0].y);
    if (std::fabs(area) < 1e-9) return;    // seen from its edge
    const int left = std::max(0, static_cast<int>(std::ceil(std::min({corner[0].x, corner[1].x, corner[2].x}) - 0.5)));
    const int right = std::min(canvas.width - 1, static_cast<int>(std::floor(std::max({corner[0].x, corner[1].x, corner[2].x}) - 0.5)));
    const int low = std::max(0, static_cast<int>(std::ceil(std::min({corner[0].y, corner[1].y, corner[2].y}) - 0.5)));
    const int high = std::min(canvas.height - 1, static_cast<int>(std::floor(std::max({corner[0].y, corner[1].y, corner[2].y}) - 0.5)));
    for (int row = low; row <= high; ++row) {
        const double y = row + 0.5;
        // Where this row enters and leaves the triangle.
        double from = std::numeric_limits<double>::max(), to = -from;
        for (int k = 0; k < 3; ++k) {
            const Flat& p = corner[k];
            const Flat& q = corner[(k + 1) % 3];
            if ((p.y <= y) == (q.y <= y)) continue;
            const double x = p.x + (q.x - p.x) * (y - p.y) / (q.y - p.y);
            from = std::min(from, x);
            to = std::max(to, x);
        }
        if (from > to) continue;
        const int first = std::max(left, static_cast<int>(std::ceil(from - 0.5)));
        const int last = std::min(right, static_cast<int>(std::floor(to - 0.5)));
        for (int column = first; column <= last; ++column) {
            const double x = column + 0.5;
            const double b = ((x - corner[0].x) * (corner[2].y - corner[0].y) - (corner[2].x - corner[0].x) * (y - corner[0].y)) / area;
            const double c = ((corner[1].x - corner[0].x) * (y - corner[0].y) - (x - corner[0].x) * (corner[1].y - corner[0].y)) / area;
            const float z = static_cast<float>(corner[0].z + (corner[1].z - corner[0].z) * b + (corner[2].z - corner[0].z) * c);
            const size_t at = static_cast<size_t>(row) * static_cast<size_t>(canvas.width) + static_cast<size_t>(column);
            if (z > canvas.depth[at]) {
                canvas.depth[at] = z;
                canvas.tone[at] = tone;
            }
        }
    }
}

// Whether something nearer lies over this place: on all four pixels round it, so that an edge is
// not hidden by the raster's own steps beside it.
bool hidden(const Canvas& canvas, const Flat& place) {
    const int column = static_cast<int>(std::floor(place.x - 0.5)), row = static_cast<int>(std::floor(place.y - 0.5));
    for (int dy = 0; dy < 2; ++dy) {
        for (int dx = 0; dx < 2; ++dx) {
            const int c = column + dx, r = row + dy;
            if (c < 0 || r < 0 || c >= canvas.width || r >= canvas.height) continue;
            if (static_cast<double>(canvas.depth[static_cast<size_t>(r) * static_cast<size_t>(canvas.width) + static_cast<size_t>(c)]) <= place.z + kNearly) return false;
        }
    }
    return true;
}

// The part of a line inside the picture, as shares of it.
bool clip(const Flat& a, const Flat& b, double width, double height, double& from, double& to) {
    from = 0.0;
    to = 1.0;
    const double start[2] = {a.x, a.y}, way[2] = {b.x - a.x, b.y - a.y}, most[2] = {width, height};
    for (int axis = 0; axis < 2; ++axis) {
        if (std::fabs(way[axis]) < 1e-12) {
            if (start[axis] < 0.0 || start[axis] > most[axis]) return false;
            continue;
        }
        double enter = -start[axis] / way[axis], leave = (most[axis] - start[axis]) / way[axis];
        if (enter > leave) std::swap(enter, leave);
        from = std::max(from, enter);
        to = std::min(to, leave);
    }
    return from < to;
}

}  // namespace

Drawing draw_view(const std::vector<DrawnThing>& things, const DrawnView& view) {
    Drawing drawing;
    drawing.lines.resize(things.size());
    const double wide = (view.right - view.left) / view.pixel, tall = (view.top - view.bottom) / view.pixel;
    if (!(view.pixel > 0.0) || !(wide >= 2.0) || !(tall >= 2.0) || wide * tall > 64e6) return drawing;
    Canvas canvas;
    canvas.width = (static_cast<int>(std::ceil(wide)) + 1) / 2 * 2;    // even: the tones take two by two
    canvas.height = (static_cast<int>(std::ceil(tall)) + 1) / 2 * 2;
    canvas.depth.assign(static_cast<size_t>(canvas.width) * static_cast<size_t>(canvas.height), std::numeric_limits<float>::lowest());
    canvas.tone.assign(canvas.depth.size(), 255);

    struct Shape {
        std::vector<Flat> places;
        std::vector<Edge> edges;
    };
    std::vector<Shape> shapes(things.size());
    for (size_t t = 0; t < things.size(); ++t) {
        const DrawnThing& thing = things[t];
        if (!thing.mesh || thing.mesh->triangle_count() == 0) continue;
        const Mesh& mesh = *thing.mesh;
        std::vector<uint32_t> which, kept;
        weld(mesh, which, kept);
        Shape& shape = shapes[t];
        shape.places.resize(kept.size());
        for (size_t k = 0; k < kept.size(); ++k) {
            const float* p = &mesh.positions[kept[k] * 3];
            double at[3];
            for (int axis = 0; axis < 3; ++axis) {
                at[axis] = thing.at.o[axis] + 1000.0 * (static_cast<double>(p[0]) * thing.at.u[axis] + static_cast<double>(p[1]) * thing.at.v[axis] + static_cast<double>(p[2]) * thing.at.w[axis]);
            }
            const auto along = [&](const double axis[3]) { return at[0] * axis[0] + at[1] * axis[1] + at[2] * axis[2]; };
            shape.places[k] = {(along(view.across) - view.left) / view.pixel, (along(view.up) - view.bottom) / view.pixel, along(view.toward)};
        }
        std::unordered_map<uint64_t, uint32_t> found;
        found.reserve(mesh.triangle_count() * 2);
        for (size_t k = 0; k < mesh.triangle_count(); ++k) {
            const uint32_t corner[3] = {which[mesh.triangles[k * 3]], which[mesh.triangles[k * 3 + 1]], which[mesh.triangles[k * 3 + 2]]};
            if (corner[0] == corner[1] || corner[1] == corner[2] || corner[2] == corner[0]) continue;
            const Flat flat[3] = {shape.places[corner[0]], shape.places[corner[1]], shape.places[corner[2]]};
            // The face's normal as the view has it: all three of its lengths in millimetres.
            const double e[3] = {(flat[1].x - flat[0].x) * view.pixel, (flat[1].y - flat[0].y) * view.pixel, flat[1].z - flat[0].z};
            const double f[3] = {(flat[2].x - flat[0].x) * view.pixel, (flat[2].y - flat[0].y) * view.pixel, flat[2].z - flat[0].z};
            double normal[3] = {e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0]};
            const double length = std::sqrt(normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]);
            if (length < 1e-9) continue;
            for (double& part : normal) part /= length;
            if (!thing.glass) {
                // Lightest square on; the more a face leans away, the darker, and a little darker still on the side away from the light, up on the left.
                const double facing = std::fabs(normal[2]), sign = normal[2] < 0.0 ? -1.0 : 1.0;
                const double shade = 0.14 * (1.0 - facing) - 0.05 * sign * (normal[1] - normal[0]) * (1.0 - facing);
                fill(canvas, flat, static_cast<uint8_t>(std::lround(std::clamp(static_cast<double>(thing.tone) - shade, 0.0, 1.0) * 254.0)));
            }
            for (int side = 0; side < 3; ++side) {
                const uint32_t a = std::min(corner[side], corner[(side + 1) % 3]), b = std::max(corner[side], corner[(side + 1) % 3]);
                const auto known = found.emplace(static_cast<uint64_t>(a) << 32 | b, static_cast<uint32_t>(shape.edges.size()));
                if (known.second) {
                    shape.edges.emplace_back();
                    shape.edges.back().a = a;
                    shape.edges.back().b = b;
                }
                Edge& edge = shape.edges[known.first->second];
                const Flat &p = shape.places[a], &q = shape.places[b], &r = shape.places[corner[(side + 2) % 3]];
                const double way[3] = {(q.x - p.x) * view.pixel, (q.y - p.y) * view.pixel, q.z - p.z};
                double lies[3] = {(r.x - p.x) * view.pixel, (r.y - p.y) * view.pixel, r.z - p.z};
                const double share = dot(lies, way) / dot(way, way);
                for (int axis = 0; axis < 3; ++axis) lies[axis] -= way[axis] * share;
                const double reach = std::sqrt(dot(lies, lies));
                if (!(reach > 0.0)) continue;
                for (double& part : lies) part /= reach;
                // The same face listed twice, as some files have it for both its sides, is one face.
                if ((edge.faces > 0 && dot(edge.first, lies) > 0.9999) || (edge.faces > 1 && dot(edge.second, lies) > 0.9999)) continue;
                if (edge.faces < 2) {
                    std::copy(lies, lies + 3, edge.faces == 0 ? edge.first : edge.second);
                    edge.sides[edge.faces] = (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x);
                }
                ++edge.faces;
            }
        }
    }

    std::unordered_set<uint64_t> drawn;    // lines already on the paper: the back edge of a box lies under its front one
    for (size_t t = 0; t < things.size(); ++t) {
        const Shape& shape = shapes[t];
        for (const Edge& edge : shape.edges) {
            if (!is_line(edge)) continue;
            const Flat &a = shape.places[edge.a], &b = shape.places[edge.b];
            double from, to;
            if (!clip(a, b, canvas.width, canvas.height, from, to)) continue;
            const double length = std::hypot(b.x - a.x, b.y - a.y);
            if (length * (to - from) < 0.75) continue;    // seen from its end
            const auto place = [&](double share) { return Flat{a.x + (b.x - a.x) * share, a.y + (b.y - a.y) * share, a.z + (b.z - a.z) * share}; };
            const int steps = std::max(1, static_cast<int>(std::ceil(length * (to - from))));
            const auto write = [&](double start, double end) {
                if (length * (end - start) < kShortestRun && end - start < 0.999 * (to - from)) return;
                const Flat p = place(start), q = place(end);
                const auto word = [](double value) { return static_cast<uint64_t>(std::llround(value * 2.0)) & 0xFFFF; };
                uint64_t one = word(p.x) << 16 | word(p.y), other = word(q.x) << 16 | word(q.y);
                if (one > other) std::swap(one, other);
                if (!drawn.insert(one << 32 | other).second) return;
                for (const Flat& end_of : {p, q}) {
                    drawing.lines[t].push_back(static_cast<float>(end_of.x * view.pixel + view.left));
                    drawing.lines[t].push_back(static_cast<float>(end_of.y * view.pixel + view.bottom));
                }
            };
            double began = -1.0;
            for (int k = 0; k < steps; ++k) {
                const double share = from + (to - from) * (k + 0.5) / steps;
                const bool seen = !hidden(canvas, place(share));
                const double start = from + (to - from) * k / steps;
                if (seen && began < 0.0) began = start;
                if (!seen && began >= 0.0) {
                    write(began, start);
                    began = -1.0;
                }
            }
            if (began >= 0.0) write(began, to);
        }
    }

    drawing.width = canvas.width / 2;
    drawing.height = canvas.height / 2;
    drawing.tones.resize(static_cast<size_t>(drawing.width) * static_cast<size_t>(drawing.height));
    for (int row = 0; row < drawing.height; ++row) {
        for (int column = 0; column < drawing.width; ++column) {
            const size_t at = static_cast<size_t>(canvas.height - 1 - row * 2) * static_cast<size_t>(canvas.width) + static_cast<size_t>(column) * 2, below = at - static_cast<size_t>(canvas.width);
            drawing.tones[static_cast<size_t>(row) * static_cast<size_t>(drawing.width) + static_cast<size_t>(column)] =
                static_cast<uint8_t>((canvas.tone[at] + canvas.tone[at + 1] + canvas.tone[below] + canvas.tone[below + 1] + 2) / 4);
        }
    }
    return drawing;
}

}  // namespace viz
