#include "vizcore/stage.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <map>
#include <tuple>
#include <unordered_map>

#include "vizcore/evaluate.h"

namespace viz {

namespace {

constexpr double kPi = 3.14159265358979323846;

void add_triangle(Mesh& mesh, uint32_t a, uint32_t b, uint32_t c, uint32_t material) {
    mesh.triangles.insert(mesh.triangles.end(), {a, b, c});
    mesh.triangle_material.push_back(material);
}

uint32_t add_point(Mesh& mesh, double x, double y, double z) {
    mesh.positions.insert(mesh.positions.end(), {static_cast<float>(x), static_cast<float>(y), static_cast<float>(z)});
    return static_cast<uint32_t>(mesh.positions.size() / 3 - 1);
}

void measure(Mesh& mesh) {
    for (size_t v = 0; v < mesh.vertex_count(); ++v) {
        for (size_t k = 0; k < 3; ++k) {
            const float value = mesh.positions[v * 3 + k];
            if (v == 0 || value < mesh.min[k]) mesh.min[k] = value;
            if (v == 0 || value > mesh.max[k]) mesh.max[k] = value;
        }
    }
}

// The plain shape a Model states where it has no file: a box, or a cylinder or ball as one of twelve sides.
Mesh plain_shape(const Model& model, bool turns) {
    Mesh mesh;
    if (!(model.length > 0.0) || !(model.width > 0.0) || !(model.height > 0.0)) return mesh;
    const bool centred = turns || model.primitive_type == "Cube" || model.primitive_type == "Cylinder" || model.primitive_type == "Sphere";
    const double low = centred ? -model.height / 2.0 : -model.height, high = low + model.height;
    MeshMaterial grey;
    grey.color[0] = grey.color[1] = grey.color[2] = 0.05f;
    mesh.materials.push_back(grey);
    if (model.primitive_type == "Cylinder" || model.primitive_type == "Sphere") {
        const int sides = 12;
        const uint32_t bottom = add_point(mesh, 0, 0, low), top = add_point(mesh, 0, 0, high);
        for (int s = 0; s < sides; ++s) {
            const double angle = 2.0 * kPi * s / sides, x = std::cos(angle) * model.length / 2.0, y = std::sin(angle) * model.width / 2.0;
            add_point(mesh, x, y, low);
            add_point(mesh, x, y, high);
        }
        for (uint32_t s = 0; s < static_cast<uint32_t>(sides); ++s) {
            const uint32_t a = 2 + s * 2, b = 2 + ((s + 1) % static_cast<uint32_t>(sides)) * 2;
            add_triangle(mesh, a, b, b + 1, 0);
            add_triangle(mesh, a, b + 1, a + 1, 0);
            add_triangle(mesh, bottom, b, a, 0);
            add_triangle(mesh, top, a + 1, b + 1, 0);
        }
    } else {
        for (int corner = 0; corner < 8; ++corner) {
            add_point(mesh, corner & 1 ? model.length / 2.0 : -model.length / 2.0, corner & 2 ? model.width / 2.0 : -model.width / 2.0, corner & 4 ? high : low);
        }
        static const uint32_t faces[6][4] = {{0, 2, 3, 1}, {4, 5, 7, 6}, {0, 1, 5, 4}, {2, 6, 7, 3}, {0, 4, 6, 2}, {1, 3, 7, 5}};
        for (const auto& face : faces) {
            add_triangle(mesh, face[0], face[1], face[2], 0);
            add_triangle(mesh, face[0], face[2], face[3], 0);
        }
    }
    measure(mesh);
    return mesh;
}

// Adds a shape to another, placed by a matrix in metres; its materials with it, the lens's by that name.
void add_mesh(Mesh& into, const Mesh& mesh, const Matrix4& at, bool light, bool many) {
    const bool large = many || std::max(mesh.max[0] - mesh.min[0], mesh.max[1] - mesh.min[1]) > 0.3f;
    const std::string lit = light ? (large ? "face" : "lens") : "";
    const uint32_t first = static_cast<uint32_t>(into.vertex_count());
    const uint32_t materials = static_cast<uint32_t>(into.materials.size());
    for (const MeshMaterial& material : mesh.materials) {
        MeshMaterial plain;
        plain.name = light ? lit : material.name == "lens" || material.name == "face" ? std::string() : material.name;
        std::copy(material.color, material.color + 4, plain.color);
        into.materials.push_back(plain);
    }
    MeshMaterial bare;
    bare.name = lit;
    bare.color[0] = bare.color[1] = bare.color[2] = 0.05f;
    into.materials.push_back(bare);
    for (size_t v = 0; v < mesh.vertex_count(); ++v) {
        const double x = static_cast<double>(mesh.positions[v * 3]), y = static_cast<double>(mesh.positions[v * 3 + 1]), z = static_cast<double>(mesh.positions[v * 3 + 2]);
        double point[3];
        for (int k = 0; k < 3; ++k) {
            point[k] = at.m[k][0] * x + at.m[k][1] * y + at.m[k][2] * z + at.m[k][3];
            if (!std::isfinite(point[k])) point[k] = 0.0;
        }
        add_point(into, point[0], point[1], point[2]);
    }
    for (size_t t = 0; t < mesh.triangle_count(); ++t) {
        const uint32_t worn = t < mesh.triangle_material.size() ? mesh.triangle_material[t] : kNoMaterial;
        add_triangle(into, first + mesh.triangles[t * 3], first + mesh.triangles[t * 3 + 1], first + mesh.triangles[t * 3 + 2],
                     worn < mesh.materials.size() ? materials + worn : materials + static_cast<uint32_t>(mesh.materials.size()));
    }
}

uint8_t srgb(float linear) {
    const double value = std::min(1.0, std::max(0.0, static_cast<double>(linear)));
    const double shown = value <= 0.0031308 ? value * 12.92 : 1.055 * std::pow(value, 1.0 / 2.4) - 0.055;
    return static_cast<uint8_t>(shown * 255.0 + 0.5);
}

}  // namespace

Mesh simplified(const Mesh& mesh, size_t max_triangles) {
    if (mesh.triangle_count() <= max_triangles || max_triangles == 0) return mesh;
    double largest = 0.0;
    for (int k = 0; k < 3; ++k) largest = std::max(largest, static_cast<double>(mesh.max[k] - mesh.min[k]));
    if (!(largest > 0.0)) return mesh;
    Mesh out;
    // A cell of the finest grid is a five-hundredth of the shape; each try after that is a third coarser.
    for (double cells = 500.0; cells > 2.0; cells *= 0.75) {
        const double cell = largest / cells;
        out = Mesh();
        out.materials = mesh.materials;
        std::map<std::tuple<int, int, int, uint32_t>, uint32_t> numbers;    // a point is shared only by faces of one material: they keep their colours apart
        std::vector<double> sums;
        std::vector<int> counts;
        std::map<std::tuple<uint32_t, uint32_t, uint32_t>, bool> seen;
        for (size_t t = 0; t < mesh.triangle_count(); ++t) {
            const uint32_t worn = t < mesh.triangle_material.size() ? mesh.triangle_material[t] : kNoMaterial;
            uint32_t corner[3];
            for (size_t c = 0; c < 3; ++c) {
                const size_t v = mesh.triangles[t * 3 + c];
                const float* at = &mesh.positions[v * 3];
                const auto key = std::make_tuple(static_cast<int>(std::floor(static_cast<double>(at[0] - mesh.min[0]) / cell)), static_cast<int>(std::floor(static_cast<double>(at[1] - mesh.min[1]) / cell)),
                                                 static_cast<int>(std::floor(static_cast<double>(at[2] - mesh.min[2]) / cell)), worn);
                auto found = numbers.find(key);
                if (found == numbers.end()) {
                    found = numbers.emplace(key, static_cast<uint32_t>(counts.size())).first;
                    counts.push_back(0);
                    sums.insert(sums.end(), {0.0, 0.0, 0.0});
                }
                corner[c] = found->second;
                for (size_t k = 0; k < 3; ++k) sums[corner[c] * 3 + k] += static_cast<double>(at[k]);
                ++counts[corner[c]];
            }
            if (corner[0] == corner[1] || corner[1] == corner[2] || corner[0] == corner[2]) continue;
            uint32_t sorted[3] = {corner[0], corner[1], corner[2]};
            std::sort(sorted, sorted + 3);
            if (!seen.emplace(std::make_tuple(sorted[0], sorted[1], sorted[2]), true).second) continue;
            add_triangle(out, corner[0], corner[1], corner[2], worn);
        }
        for (size_t p = 0; p < counts.size(); ++p) {
            add_point(out, sums[p * 3] / counts[p], sums[p * 3 + 1] / counts[p], sums[p * 3 + 2] / counts[p]);
        }
        if (out.triangle_count() <= max_triangles) break;
    }
    measure(out);
    // Middles of points draw a shape in a little: it is put back to the size it has.
    for (size_t v = 0; v < out.vertex_count(); ++v) {
        for (size_t k = 0; k < 3; ++k) {
            const float was = mesh.max[k] - mesh.min[k], now = out.max[k] - out.min[k];
            if (now > 0.0f) out.positions[v * 3 + k] = mesh.min[k] + (out.positions[v * 3 + k] - out.min[k]) * was / now;
        }
    }
    for (int k = 0; k < 3; ++k) {
        out.min[k] = mesh.min[k];
        out.max[k] = mesh.max[k];
    }
    return out;
}

std::vector<Mesh> fixture_part_meshes(const FixtureType& fixture, std::string_view root_geometry, const Archive* gdtf, const std::vector<int>& moving, size_t max_part) {
    Diagnostics unused;
    const std::vector<GeometryInstance> tree = expand_geometry(fixture, root_geometry, unused);
    std::vector<Matrix4> placed(tree.size());    // each part in the coordinates of the group it is in
    std::vector<size_t> group(tree.size(), 0);
    std::map<std::string, Mesh> shapes;    // each model's, once
    std::vector<Mesh> out(moving.size() + 1);
    size_t lights = 0;
    for (const GeometryInstance& instance : tree) lights += instance.geometry->type == GeometryType::Beam ? 1 : 0;
    const bool many = lights > 24;    // cells of an LED panel or a pixel batten, not lenses
    for (size_t index = 0; index < tree.size(); ++index) {
        const GeometryInstance& instance = tree[index];
        placed[index] = instance.parent >= 0 ? multiply(placed[static_cast<size_t>(instance.parent)], instance.local) : instance.local;
        group[index] = instance.parent >= 0 ? group[static_cast<size_t>(instance.parent)] : 0;
        for (size_t m = 0; m < moving.size(); ++m) {
            if (moving[m] != static_cast<int>(index)) continue;
            placed[index] = Matrix4();
            group[index] = m + 1;
        }
        const Model* model = nullptr;
        for (const Model& candidate : fixture.models) {
            if (candidate.name == instance.geometry->model) model = &candidate;
        }
        const bool lens = instance.geometry->type == GeometryType::Beam;
        bool drawn = false;
        if (model) {
            const bool turns = instance.geometry->type == GeometryType::Axis;
            const std::string key = model->name + (turns ? "|centred" : "");
            auto found = shapes.find(key);
            if (found == shapes.end()) {
                Mesh shape;
                if (gdtf && !model->file.empty()) {
                    MeshResult read = load_model_mesh(*gdtf, *model);
                    if (read.ok && read.mesh.triangle_count() > 0) shape = simplified(read.mesh, max_part);
                }
                if (shape.triangle_count() == 0) shape = plain_shape(*model, turns);
                found = shapes.emplace(key, std::move(shape)).first;
            }
            drawn = found->second.triangle_count() > 0;
            if (drawn) add_mesh(out[group[index]], found->second, placed[index], lens, many);
        }
        if (lens && !drawn && instance.geometry->beam && instance.geometry->beam->beam_radius > 0.0) {
            // A disc facing the way the light goes, a millimetre out of whatever it sits in.
            Mesh disc;
            const double radius = std::min(1.0, instance.geometry->beam->beam_radius);
            const uint32_t middle = add_point(disc, 0, 0, -0.001);
            for (int s = 0; s < 12; ++s) add_point(disc, radius * std::cos(kPi * s / 6.0), radius * std::sin(kPi * s / 6.0), -0.001);
            for (uint32_t s = 0; s < 12; ++s) add_triangle(disc, middle, 1 + (s + 1) % 12, 1 + s, kNoMaterial);
            measure(disc);
            add_mesh(out[group[index]], disc, placed[index], true, many);
        }
    }
    for (Mesh& mesh : out) measure(mesh);
    return out;
}

Mesh fixture_mesh(const FixtureType& fixture, std::string_view root_geometry, const Archive* gdtf, size_t max_part) {
    return fixture_part_meshes(fixture, root_geometry, gdtf, {}, max_part)[0];
}

std::vector<int> moving_parts(const FixtureModel& model) {
    std::vector<int> out;
    if (!model.valid()) return out;
    const std::vector<uint8_t> frame = model.evaluator().default_frame();
    std::vector<ChannelValue> values;
    model.evaluator().evaluate(frame.data(), frame.size(), values);
    FixtureState state;
    model.resolve(values, state);
    for (const AxisState& axis : state.axes) {
        if (axis.geometry >= 0 && std::find(out.begin(), out.end(), axis.geometry) == out.end()) out.push_back(axis.geometry);
    }
    std::sort(out.begin(), out.end());    // parents come before their children in the tree
    return out;
}

FixtureLook fixture_look(const FixtureModel& model, const std::vector<int>& moving, const uint8_t* dmx, size_t size, const LookOptions& options) {
    FixtureLook out;
    if (!model.valid()) return out;
    std::vector<uint8_t> frame = model.evaluator().default_frame();
    if (!dmx || size == 0) model.set_dark(frame);
    for (size_t slot = 0; dmx && slot < size && slot < frame.size(); ++slot) frame[slot] = dmx[slot];
    std::vector<ChannelValue> values;
    model.evaluator().evaluate(frame.data(), frame.size(), values);
    FixtureState state;
    model.resolve(values, state, options.curve);

    // Every part's place, as rest_beams has it, with the show's corrections on pan and tilt as the visualizer applies them.
    const std::vector<GeometryInstance>& tree = model.geometry();
    std::vector<Matrix4> placed(tree.size());
    for (size_t i = 0; i < tree.size(); ++i) {
        Matrix4 own = tree[i].local;
        for (int pass = 0; pass < 2; ++pass) {
            for (const AxisState& axis : state.axes) {
                if (axis.geometry != static_cast<int>(i) || (axis.motion == Motion::Slide) != (pass == 0)) continue;
                double target = axis.target;
                if ((axis.motion == Motion::Pan && options.invert_pan) || (axis.motion == Motion::Tilt && options.invert_tilt)) target = 2.0 * axis.center - target;
                if (axis.motion == Motion::Pan) target += options.pan_offset;
                if (axis.motion == Motion::Tilt) target += options.tilt_offset;
                own = multiply(own, axis_matrix(axis, target));
            }
        }
        placed[i] = tree[i].parent >= 0 ? multiply(placed[static_cast<size_t>(tree[i].parent)], own) : own;
    }
    for (int index : moving) out.parts.push_back(index >= 0 && static_cast<size_t>(index) < placed.size() ? placed[static_cast<size_t>(index)] : Matrix4());

    double weight = 0.0;
    std::vector<double> weights;
    for (const BeamState& beam : state.beams) {
        if (beam.geometry < 0 || static_cast<size_t>(beam.geometry) >= tree.size() || !tree[static_cast<size_t>(beam.geometry)].geometry->beam) continue;
        const BeamProperties& properties = *tree[static_cast<size_t>(beam.geometry)].geometry->beam;
        const Matrix4& at = placed[static_cast<size_t>(beam.geometry)];
        double color[3] = {beam.color.r, beam.color.g, beam.color.b};
        if (beam.wheel) {
            const ColorRGB glass = wheel_color_at(*beam.wheel, beam.wheel_degrees / 360.0);
            color[0] *= glass.r;
            color[1] *= glass.g;
            color[2] *= glass.b;
        }
        weight += 1.0;
        for (size_t k = 0; k < 3; ++k) out.glow[k] += color[k] * beam.intensity;
        if (!(beam.intensity > 0.001) || properties.beam_type == BeamType::None) continue;
        const double frost = 20.0 * beam.frost;    // as the visualizer spreads it (kFrostDegrees)
        const double field = std::min(170.0, std::hypot(std::max(1.0, beam.field_angle * beam.iris), frost)), inner = std::min(field, std::hypot(beam.beam_angle * beam.iris, frost));
        const double solid = 2.0 * kPi * (1.0 - std::cos(field * kPi / 360.0));
        const double candela = properties.luminous_flux * beam.intensity * beam.iris * beam.iris / solid;
        if (!(candela > 0.0) || !std::isfinite(candela)) continue;
        double from[3], way[3];
        for (size_t k = 0; k < 3; ++k) {
            from[k] = at.m[k][3];
            way[k] = -at.m[k][2];
        }
        // Lenses that point the same way are one light.
        size_t found = 0;
        for (; found < out.lights.size(); ++found) {
            const LookLight& other = out.lights[found];
            if (way[0] * other.way[0] + way[1] * other.way[1] + way[2] * other.way[2] > 0.9994 && std::fabs(other.field_angle - field) < 5.0) break;
        }
        if (found == out.lights.size()) {
            out.lights.emplace_back();
            weights.push_back(0.0);
            std::copy(way, way + 3, out.lights.back().way);
            std::fill(out.lights.back().color, out.lights.back().color + 3, 0.0);
        }
        LookLight& light = out.lights[found];
        const double before = weights[found], share = candela / (before + candela);
        double away = 0.0;
        for (size_t k = 0; k < 3; ++k) {
            away += (from[k] - light.at[k]) * (from[k] - light.at[k]);
            light.at[k] = before > 0.0 ? light.at[k] + (from[k] - light.at[k]) * share : from[k];
            light.color[k] += (color[k] - light.color[k]) * share;
        }
        light.radius = std::max(light.radius, before > 0.0 ? std::sqrt(away) / 2.0 + light.radius / 2.0 + properties.beam_radius / 2.0 : properties.beam_radius);
        light.beam_angle = std::max(light.beam_angle, inner);
        light.field_angle = std::max(light.field_angle, field);
        light.candela += candela;
        weights[found] += candela;
    }
    for (double& part : out.glow) part = weight > 0.0 ? std::min(1.0, part / weight) : 0.0;
    for (LookLight& light : out.lights) {
        const double most = std::max(light.color[0], std::max(light.color[1], light.color[2]));
        for (double& part : light.color) part = most > 0.0 ? part / most : 1.0;
        light.candela *= most > 0.0 ? most : 0.0;
    }
    return out;
}

Surface surface_of(const Mesh& mesh, const Matrix4& at) {
    Surface out;
    out.corners.reserve(mesh.triangles.size() * 3);
    for (uint32_t v : mesh.triangles) {
        for (size_t k = 0; k < 3; ++k) {
            const float value = static_cast<float>(at.m[k][0] * static_cast<double>(mesh.positions[v * 3]) + at.m[k][1] * static_cast<double>(mesh.positions[v * 3 + 1]) +
                                                   at.m[k][2] * static_cast<double>(mesh.positions[v * 3 + 2]) + at.m[k][3]);
            if (out.corners.size() < 3) out.low[k] = out.high[k] = value;
            out.low[k] = std::min(out.low[k], value);
            out.high[k] = std::max(out.high[k], value);
            out.corners.push_back(value);
        }
    }
    return out;
}

Landing land(const std::vector<Surface>& surfaces, const double from[3], const double way[3], double most) {
    Landing out;
    out.distance = most;
    for (const Surface& surface : surfaces) {
        // Does it pass the box at all, nearer than what is found so far?
        double enter = 0.0, leave = out.distance;
        for (size_t k = 0; k < 3; ++k) {
            const double low = static_cast<double>(surface.low[k]) - 1e-6, high = static_cast<double>(surface.high[k]) + 1e-6;
            if (std::fabs(way[k]) < 1e-12) {
                if (from[k] < low || from[k] > high) enter = leave + 1.0;
                continue;
            }
            const double a = (low - from[k]) / way[k], b = (high - from[k]) / way[k];
            enter = std::max(enter, std::min(a, b));
            leave = std::min(leave, std::max(a, b));
        }
        if (enter > leave) continue;
        for (size_t t = 0; t + 9 <= surface.corners.size(); t += 9) {
            const float* c = &surface.corners[t];
            double e1[3], e2[3], s[3];
            for (size_t k = 0; k < 3; ++k) {
                e1[k] = static_cast<double>(c[3 + k] - c[k]);
                e2[k] = static_cast<double>(c[6 + k] - c[k]);
                s[k] = from[k] - static_cast<double>(c[k]);
            }
            const double p[3] = {way[1] * e2[2] - way[2] * e2[1], way[2] * e2[0] - way[0] * e2[2], way[0] * e2[1] - way[1] * e2[0]};
            const double determinant = e1[0] * p[0] + e1[1] * p[1] + e1[2] * p[2];
            if (std::fabs(determinant) < 1e-12) continue;
            const double u = (s[0] * p[0] + s[1] * p[1] + s[2] * p[2]) / determinant;
            if (u < -1e-9 || u > 1.0 + 1e-9) continue;
            const double q[3] = {s[1] * e1[2] - s[2] * e1[1], s[2] * e1[0] - s[0] * e1[2], s[0] * e1[1] - s[1] * e1[0]};
            const double v = (way[0] * q[0] + way[1] * q[1] + way[2] * q[2]) / determinant;
            if (v < -1e-9 || u + v > 1.0 + 1e-9) continue;
            const double distance = (e2[0] * q[0] + e2[1] * q[1] + e2[2] * q[2]) / determinant;
            if (distance < 1e-4 || distance >= out.distance) continue;
            out.distance = distance;
            double n[3] = {e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]};
            const double length = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
            const double toward = n[0] * way[0] + n[1] * way[1] + n[2] * way[2];
            for (size_t k = 0; k < 3; ++k) out.side[k] = length > 0.0 ? n[k] / length * (toward > 0.0 ? -1.0 : 1.0) : 0.0;
        }
    }
    return out;
}

PackedMesh pack_mesh(const Mesh& mesh) {
    PackedMesh out;
    for (size_t k = 0; k < 3; ++k) {
        out.low[k] = mesh.min[k];
        out.size[k] = mesh.max[k] - mesh.min[k];
    }
    // A point worn by faces of two colours becomes two.
    std::unordered_map<uint64_t, uint32_t> numbers;
    for (size_t t = 0; t < mesh.triangle_count(); ++t) {
        const uint32_t worn = t < mesh.triangle_material.size() ? mesh.triangle_material[t] : kNoMaterial;
        uint8_t colour[4] = {150, 150, 150, 0};
        if (worn < mesh.materials.size()) {
            const MeshMaterial& material = mesh.materials[worn];
            for (int k = 0; k < 3; ++k) colour[k] = srgb(material.color[k]);
            colour[3] = material.name == "lens" ? 255 : material.name == "face" ? 128 : 0;
        }
        const uint32_t look = static_cast<uint32_t>(colour[0]) | static_cast<uint32_t>(colour[1]) << 8 | static_cast<uint32_t>(colour[2]) << 16 | static_cast<uint32_t>(colour[3]) << 24;
        for (size_t c = 0; c < 3; ++c) {
            const uint32_t v = mesh.triangles[t * 3 + c];
            const uint64_t key = static_cast<uint64_t>(v) << 32 | look;
            auto found = numbers.find(key);
            if (found == numbers.end()) {
                found = numbers.emplace(key, static_cast<uint32_t>(numbers.size())).first;
                for (size_t k = 0; k < 3; ++k) {
                    const double share = out.size[k] > 0.0f ? static_cast<double>(mesh.positions[v * 3 + k] - out.low[k]) / static_cast<double>(out.size[k]) : 0.0;
                    out.positions.push_back(static_cast<uint16_t>(std::min(1.0, std::max(0.0, share)) * 65535.0 + 0.5));
                }
                out.colours.insert(out.colours.end(), colour, colour + 4);
            }
            out.triangles.push_back(found->second);
        }
    }
    return out;
}

std::string base64(const uint8_t* data, size_t size) {
    static const char digits[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    out.reserve((size + 2) / 3 * 4);
    for (size_t i = 0; i < size; i += 3) {
        const uint32_t three = static_cast<uint32_t>(data[i]) << 16 | (i + 1 < size ? static_cast<uint32_t>(data[i + 1]) << 8 : 0u) | (i + 2 < size ? static_cast<uint32_t>(data[i + 2]) : 0u);
        out += digits[three >> 18];
        out += digits[three >> 12 & 63];
        out += i + 1 < size ? digits[three >> 6 & 63] : '=';
        out += i + 2 < size ? digits[three & 63] : '=';
    }
    return out;
}

}  // namespace viz
