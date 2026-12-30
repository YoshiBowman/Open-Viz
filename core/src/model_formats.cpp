// Two more kinds of model file for set pieces and venues: binary FBX, as most 3D programs export,
// and DXF, the open text form of a CAD drawing. Both come out as the other readers' meshes do:
// through finish_mesh, with a material per FBX material or per DXF layer and colour.
#include "vizcore/mesh.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "mesh_raw.h"
#include "miniz.h"
#include "text.h"

namespace viz {

namespace {

using detail::Raw;

const size_t kMostVertices = 4000000;
const double kPi = 3.14159265358979323846;

// A placing: p' = m p, with p a column (x, y, z, 1).
struct Placing {
    double m[4][4] = {{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}, {0, 0, 0, 1}};
};

Placing times(const Placing& a, const Placing& b) {
    Placing out;
    for (int r = 0; r < 4; ++r) {
        for (int c = 0; c < 4; ++c) {
            double sum = 0.0;
            for (int k = 0; k < 4; ++k) sum += a.m[r][k] * b.m[k][c];
            out.m[r][c] = sum;
        }
    }
    return out;
}

Placing moved(double x, double y, double z) {
    Placing out;
    out.m[0][3] = x;
    out.m[1][3] = y;
    out.m[2][3] = z;
    return out;
}

Placing scaled(double x, double y, double z) {
    Placing out;
    out.m[0][0] = x;
    out.m[1][1] = y;
    out.m[2][2] = z;
    return out;
}

// Turned about one axis (0 X, 1 Y, 2 Z), right-handed, by degrees.
Placing turned(int axis, double degrees) {
    Placing out;
    const double c = std::cos(degrees * kPi / 180.0), s = std::sin(degrees * kPi / 180.0);
    const int a = (axis + 1) % 3, b = (axis + 2) % 3;
    out.m[a][a] = c;
    out.m[a][b] = -s;
    out.m[b][a] = s;
    out.m[b][b] = c;
    return out;
}

void place(const Placing& placing, const double in[3], double out[3]) {
    for (int r = 0; r < 3; ++r) out[r] = placing.m[r][0] * in[0] + placing.m[r][1] * in[1] + placing.m[r][2] * in[2] + placing.m[r][3];
}

uint32_t add_vertex(Raw& raw, const Placing& placing, double x, double y, double z) {
    const double in[3] = {x, y, z};
    double out[3];
    place(placing, in, out);
    raw.positions.insert(raw.positions.end(), {out[0], out[1], out[2]});
    return static_cast<uint32_t>(raw.positions.size() / 3 - 1);
}

void add_triangle(Raw& raw, uint32_t a, uint32_t b, uint32_t c, uint32_t material) {
    raw.triangles.insert(raw.triangles.end(), {a, b, c});
    raw.triangle_material.push_back(material);
}

uint16_t read16(const uint8_t* p) { return static_cast<uint16_t>(p[0] | (p[1] << 8)); }
uint32_t read32(const uint8_t* p) { return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) | (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24); }
uint64_t read64(const uint8_t* p) { return static_cast<uint64_t>(read32(p)) | (static_cast<uint64_t>(read32(p + 4)) << 32); }

// ------------------------------------------------------------------------------------------ FBX

struct FbxValue {
    char type = 0;
    double number = 0.0;               // Y C I F D L, as a number
    long long whole = 0;               // the same, where it is a whole number
    std::string text;                  // S R
    std::vector<double> numbers;       // f d
    std::vector<long long> wholes;     // i l b
};

struct FbxNode {
    std::string name;
    std::vector<FbxValue> values;
    std::vector<FbxNode> children;

    const FbxNode* child(const char* wanted) const {
        for (const FbxNode& node : children) {
            if (node.name == wanted) return &node;
        }
        return nullptr;
    }
};

// Reads the nodes of a binary FBX that hold shapes, placings and materials; everything else
// (animation, textures, poses) is stepped over without being unpacked.
class FbxFile {
public:
    FbxFile(const uint8_t* data, size_t size) : data_(data), size_(size) {}

    bool read(std::vector<FbxNode>& top) {
        const uint32_t version = read32(data_ + 23);
        wide_ = version >= 7500;
        size_t at = 27;
        while (at < size_ && !failed_) {
            FbxNode node;
            bool last = false;
            if (!read_node(at, size_, node, 0, nullptr, last)) break;
            if (last) break;
            if (!node.name.empty()) top.push_back(std::move(node));
        }
        return !failed_;
    }

private:
    static bool wanted(int depth, const std::string& name, const char* parent) {
        if (depth == 0) return name == "Objects" || name == "Connections" || name == "GlobalSettings";
        if (depth == 1 && parent && std::strcmp(parent, "Objects") == 0) return name == "Geometry" || name == "Model" || name == "Material";
        return true;
    }

    // One node record from `at`; `last` is set for the empty record that ends a list. False at the file's end.
    bool read_node(size_t& at, size_t limit, FbxNode& out, int depth, const char* parent, bool& last) {
        const size_t header = wide_ ? 25 : 13;
        if (at + header > limit) return false;
        const uint64_t end = wide_ ? read64(data_ + at) : read32(data_ + at);
        const uint64_t count = wide_ ? read64(data_ + at + 8) : read32(data_ + at + 4);
        const uint64_t list = wide_ ? read64(data_ + at + 16) : read32(data_ + at + 8);
        const size_t name_length = data_[at + header - 1];
        if (end == 0) {
            at += header;
            last = true;
            return true;
        }
        const size_t begin = at + header;
        if (end > limit || end <= at || begin + name_length > end || list > end - begin - name_length || depth > 24) {
            failed_ = true;
            return false;
        }
        out.name.assign(reinterpret_cast<const char*>(data_ + begin), name_length);
        if (!wanted(depth, out.name, parent)) {
            out.name.clear();
            at = static_cast<size_t>(end);
            return true;
        }
        size_t value_at = begin + name_length;
        const size_t values_end = value_at + static_cast<size_t>(list);
        for (uint64_t n = 0; n < count && !failed_; ++n) {
            FbxValue value;
            if (!read_value(value_at, values_end, value)) {
                failed_ = true;
                return false;
            }
            out.values.push_back(std::move(value));
        }
        at = values_end;
        while (at < end && !failed_) {
            FbxNode child;
            bool ended = false;
            if (!read_node(at, static_cast<size_t>(end), child, depth + 1, out.name.c_str(), ended)) break;
            if (ended) break;
            if (!child.name.empty()) out.children.push_back(std::move(child));
        }
        at = static_cast<size_t>(end);
        return !failed_;
    }

    bool read_value(size_t& at, size_t limit, FbxValue& out) {
        if (at >= limit) return false;
        out.type = static_cast<char>(data_[at++]);
        auto room = [&](size_t bytes) { return bytes <= limit - at; };
        switch (out.type) {
            case 'Y':
                if (!room(2)) return false;
                out.whole = static_cast<int16_t>(read16(data_ + at));
                at += 2;
                break;
            case 'C':
                if (!room(1)) return false;
                out.whole = data_[at] ? 1 : 0;
                at += 1;
                break;
            case 'I':
                if (!room(4)) return false;
                out.whole = static_cast<int32_t>(read32(data_ + at));
                at += 4;
                break;
            case 'L':
                if (!room(8)) return false;
                out.whole = static_cast<long long>(read64(data_ + at));
                at += 8;
                break;
            case 'F': {
                if (!room(4)) return false;
                float value;
                std::memcpy(&value, data_ + at, 4);
                out.number = static_cast<double>(value);
                at += 4;
                break;
            }
            case 'D': {
                if (!room(8)) return false;
                std::memcpy(&out.number, data_ + at, 8);
                at += 8;
                break;
            }
            case 'S':
            case 'R': {
                if (!room(4)) return false;
                const size_t length = read32(data_ + at);
                at += 4;
                if (!room(length)) return false;
                out.text.assign(reinterpret_cast<const char*>(data_ + at), length);
                at += length;
                break;
            }
            case 'f':
            case 'd':
            case 'l':
            case 'i':
            case 'b': {
                if (!room(12)) return false;
                const size_t elements = read32(data_ + at), encoding = read32(data_ + at + 4), stored = read32(data_ + at + 8);
                at += 12;
                const size_t width = out.type == 'd' || out.type == 'l' ? 8 : out.type == 'b' ? 1 : 4;
                if (!room(stored) || elements > kMostVertices * 6) return false;
                budget_ += elements;
                if (budget_ > kMostVertices * 24) return false;    // more numbers than any model this is for
                std::vector<uint8_t> unpacked;
                const uint8_t* bytes = data_ + at;
                if (encoding == 1) {
                    unpacked.resize(elements * width);
                    const size_t got = tinfl_decompress_mem_to_mem(unpacked.data(), unpacked.size(), data_ + at, stored, TINFL_FLAG_PARSE_ZLIB_HEADER);
                    if (got != unpacked.size()) return false;
                    bytes = unpacked.data();
                } else if (encoding != 0 || stored < elements * width) {
                    return false;
                }
                if (out.type == 'f' || out.type == 'd') {
                    out.numbers.resize(elements);
                    for (size_t i = 0; i < elements; ++i) {
                        if (width == 8) {
                            std::memcpy(&out.numbers[i], bytes + i * 8, 8);
                        } else {
                            float value;
                            std::memcpy(&value, bytes + i * 4, 4);
                            out.numbers[i] = static_cast<double>(value);
                        }
                    }
                } else {
                    out.wholes.resize(elements);
                    for (size_t i = 0; i < elements; ++i) {
                        out.wholes[i] = width == 8 ? static_cast<long long>(read64(bytes + i * 8)) : width == 4 ? static_cast<int32_t>(read32(bytes + i * 4)) : bytes[i];
                    }
                }
                at += stored;
                break;
            }
            default: return false;
        }
        if (out.type == 'Y' || out.type == 'C' || out.type == 'I' || out.type == 'L') out.number = static_cast<double>(out.whole);
        if (out.type == 'F' || out.type == 'D') out.whole = std::isfinite(out.number) && std::fabs(out.number) < 9e18 ? static_cast<long long>(out.number) : 0;
        return true;
    }

    const uint8_t* data_;
    size_t size_;
    bool wide_ = false;
    bool failed_ = false;
    size_t budget_ = 0;
};

// The three numbers a "P" entry of a Properties70 block gives after its four words, if `name` is among them.
bool fbx_property(const FbxNode* properties, const char* name, double out[3]) {
    if (!properties) return false;
    for (const FbxNode& entry : properties->children) {
        if (entry.name != "P" || entry.values.empty() || entry.values[0].text != name) continue;
        for (size_t k = 0; k < 3; ++k) out[k] = 4 + k < entry.values.size() ? entry.values[4 + k].number : out[k];
        return entry.values.size() > 4;
    }
    return false;
}

// Euler angles in FBX's default order: about X first, then Y, then Z.
Placing fbx_turn(const double degrees[3]) { return times(turned(2, degrees[2]), times(turned(1, degrees[1]), turned(0, degrees[0]))); }

Placing transposed(const Placing& in) {
    Placing out;
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) out.m[r][c] = in.m[c][r];
    }
    return out;
}

struct FbxModel {
    Placing local;
    Placing geometric;
    long long parent = 0;
    std::vector<long long> materials;    // in the order they are connected: the numbers a mesh's polygons name
};

std::string fbx_name(const FbxNode& node) {
    const std::string full = node.values.size() > 1 ? node.values[1].text : std::string();
    return full.substr(0, full.find('\0'));
}

// ------------------------------------------------------------------------------------------ DXF

struct DxfGroup {
    int code = 0;
    std::string_view value;
};

struct DxfEntity {
    std::string_view type;
    std::vector<DxfGroup> groups;
    std::vector<DxfEntity> vertices;    // of a POLYLINE

    double number(int code, double fallback) const {
        for (const DxfGroup& group : groups) {
            if (group.code == code) {
                double value = fallback;
                return text::parse_double(text::trim(group.value), value) && std::isfinite(value) ? value : fallback;
            }
        }
        return fallback;
    }
    long long whole(int code, long long fallback) const { return static_cast<long long>(std::llround(number(code, static_cast<double>(fallback)))); }
    std::string_view word(int code) const {
        for (const DxfGroup& group : groups) {
            if (group.code == code) return text::trim(group.value);
        }
        return std::string_view();
    }
    std::vector<double> every(int code) const {
        std::vector<double> out;
        for (const DxfGroup& group : groups) {
            if (group.code != code) continue;
            double value = 0.0;
            out.push_back(text::parse_double(text::trim(group.value), value) && std::isfinite(value) ? value : 0.0);
        }
        return out;
    }
};

// AutoCAD's colour numbers: the nine named ones as they are, the rest by their place in its wheel
// of 24 hues in five shades, the last six greys.
void aci_colour(long long index, float out[4]) {
    static const float named[10][3] = {{1, 1, 1}, {1, 0, 0}, {1, 1, 0}, {0, 1, 0}, {0, 1, 1}, {0, 0, 1}, {1, 0, 1}, {1, 1, 1}, {0.5f, 0.5f, 0.5f}, {0.75f, 0.75f, 0.75f}};
    double rgb[3] = {0.8, 0.8, 0.8};
    if (index >= 1 && index <= 9) {
        for (int k = 0; k < 3; ++k) rgb[k] = static_cast<double>(named[index][k]);
    } else if (index >= 250 && index <= 255) {
        rgb[0] = rgb[1] = rgb[2] = 0.2 + 0.15 * static_cast<double>(index - 250);
    } else if (index >= 10 && index <= 249) {
        const double hue = static_cast<double>((index - 10) / 10) * 15.0;
        const int shade = static_cast<int>((index % 10) / 2);
        const bool pale = index % 2 == 1;
        const double value = 1.0 - 0.18 * shade, saturation = pale ? 0.5 : 1.0;
        const double c = value * saturation, x = c * (1.0 - std::fabs(std::fmod(hue / 60.0, 2.0) - 1.0)), m = value - c;
        const int sector = static_cast<int>(hue / 60.0) % 6;
        const double table[6][3] = {{c, x, 0}, {x, c, 0}, {0, c, x}, {0, x, c}, {x, 0, c}, {c, 0, x}};
        for (int k = 0; k < 3; ++k) rgb[k] = table[sector][k] + m;
    }
    for (int k = 0; k < 3; ++k) out[k] = detail::linear_from_srgb(rgb[k]);
    out[3] = 1.0f;
}

// The frame a flat entity is drawn in, from the direction it is extruded along (AutoCAD's
// "arbitrary axis" rule): its x and y axes, with z the direction itself.
Placing dxf_frame(const DxfEntity& entity) {
    double n[3] = {entity.number(210, 0.0), entity.number(220, 0.0), entity.number(230, 1.0)};
    const double length = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
    if (length < 1e-9) {
        n[0] = n[1] = 0.0;
        n[2] = 1.0;
    } else {
        for (double& part : n) part /= length;
    }
    double ax[3];
    if (std::fabs(n[0]) < 1.0 / 64.0 && std::fabs(n[1]) < 1.0 / 64.0) {
        ax[0] = n[2];    // world Y cross n
        ax[1] = 0.0;
        ax[2] = -n[0];
    } else {
        ax[0] = -n[1];   // world Z cross n
        ax[1] = n[0];
        ax[2] = 0.0;
    }
    const double ax_length = std::sqrt(ax[0] * ax[0] + ax[1] * ax[1] + ax[2] * ax[2]);
    for (double& part : ax) part /= ax_length > 1e-12 ? ax_length : 1.0;
    const double ay[3] = {n[1] * ax[2] - n[2] * ax[1], n[2] * ax[0] - n[0] * ax[2], n[0] * ax[1] - n[1] * ax[0]};
    Placing out;
    for (int r = 0; r < 3; ++r) {
        out.m[r][0] = ax[r];
        out.m[r][1] = ay[r];
        out.m[r][2] = n[r];
    }
    return out;
}

// A ring's triangles, by cutting off ears. `ring` is flat (x, y); indices are into it.
void triangulate(const std::vector<std::array<double, 2>>& ring, std::vector<uint32_t>& out) {
    const size_t count = ring.size();
    if (count < 3) return;
    double area = 0.0;
    for (size_t i = 0; i < count; ++i) {
        const auto& a = ring[i];
        const auto& b = ring[(i + 1) % count];
        area += a[0] * b[1] - b[0] * a[1];
    }
    std::vector<uint32_t> left(count);
    for (size_t i = 0; i < count; ++i) left[i] = static_cast<uint32_t>(area >= 0.0 ? i : count - 1 - i);    // counter-clockwise
    auto cross = [&](uint32_t a, uint32_t b, uint32_t c) {
        return (ring[b][0] - ring[a][0]) * (ring[c][1] - ring[a][1]) - (ring[b][1] - ring[a][1]) * (ring[c][0] - ring[a][0]);
    };
    size_t guard = count * count + 8;
    while (left.size() > 3 && guard-- > 0) {
        bool cut = false;
        for (size_t i = 0; i < left.size(); ++i) {
            const uint32_t a = left[(i + left.size() - 1) % left.size()], b = left[i], c = left[(i + 1) % left.size()];
            if (cross(a, b, c) <= 1e-14) continue;    // a corner that turns the other way is no ear
            bool holds = false;
            for (uint32_t other : left) {
                if (other == a || other == b || other == c) continue;
                if (cross(a, b, other) >= 0.0 && cross(b, c, other) >= 0.0 && cross(c, a, other) >= 0.0) {
                    holds = true;
                    break;
                }
            }
            if (holds) continue;
            out.insert(out.end(), {a, b, c});
            left.erase(left.begin() + static_cast<std::ptrdiff_t>(i));
            cut = true;
            break;
        }
        if (!cut) break;    // a ring that crosses itself: what is left is fanned
    }
    for (size_t i = 1; i + 1 < left.size(); ++i) out.insert(out.end(), {left[0], left[i], left[i + 1]});
}

class DxfFile {
public:
    explicit DxfFile(std::string_view text) {
        // Pairs of lines: a group code, then its value.
        size_t at = 0;
        while (at < text.size()) {
            const std::string_view code = line(text, at), value = line(text, at);
            long long number = 0;
            if (!text::parse_int(text::trim(code), number) || number < -5 || number > 1100) {
                if (text::trim(code).empty() && at >= text.size()) break;
                ++unread_;
                if (unread_ > 64) break;    // not a DXF's pairs at all
                continue;
            }
            groups_.push_back({static_cast<int>(number), value});
        }
    }

    bool looks_right() const { return groups_.size() >= 4 && unread_ <= 64; }

    void read(Raw& raw, double& metres_per_unit, Diagnostics& diagnostics, const char* where) {
        long long units = 0, measurement = -1;
        size_t i = 0;
        while (i < groups_.size()) {
            if (groups_[i].code == 0 && text::trim(groups_[i].value) == "SECTION" && i + 1 < groups_.size()) {
                const std::string_view name = text::trim(groups_[i + 1].value);
                i += 2;
                if (name == "HEADER") {
                    for (; i < groups_.size() && !ends_section(i); ++i) {
                        if (groups_[i].code != 9 || i + 1 >= groups_.size()) continue;
                        long long value = 0;
                        const std::string_view variable = text::trim(groups_[i].value);
                        if (variable == "$INSUNITS" && text::parse_int(text::trim(groups_[i + 1].value), value)) units = value;
                        if (variable == "$MEASUREMENT" && text::parse_int(text::trim(groups_[i + 1].value), value)) measurement = value;
                    }
                } else if (name == "TABLES") {
                    for (; i < groups_.size() && !ends_section(i); ++i) {
                        if (groups_[i].code != 0 || text::trim(groups_[i].value) != "LAYER") continue;
                        std::string layer;
                        long long colour = 7;
                        for (size_t k = i + 1; k < groups_.size() && groups_[k].code != 0; ++k) {
                            if (groups_[k].code == 2) layer = std::string(text::trim(groups_[k].value));
                            if (groups_[k].code == 62) text::parse_int(text::trim(groups_[k].value), colour);
                        }
                        if (!layer.empty()) layer_colour_[layer] = colour < 0 ? -colour : colour;    // negative: the layer is switched off
                    }
                } else if (name == "BLOCKS") {
                    while (i < groups_.size() && !ends_section(i)) {
                        if (groups_[i].code == 0 && text::trim(groups_[i].value) == "BLOCK") {
                            Block block;
                            std::string block_name;
                            size_t k = i + 1;
                            for (; k < groups_.size() && groups_[k].code != 0; ++k) {
                                double value = 0.0;
                                if (groups_[k].code == 2) block_name = std::string(text::trim(groups_[k].value));
                                if (groups_[k].code >= 10 && groups_[k].code <= 30 && groups_[k].code % 10 == 0 && text::parse_double(text::trim(groups_[k].value), value)) {
                                    block.base[groups_[k].code / 10 - 1] = value;
                                }
                            }
                            i = k;
                            read_entities(i, block.entities, "ENDBLK");
                            if (!block_name.empty() && blocks_.size() < 20000) blocks_[block_name] = std::move(block);
                        } else {
                            ++i;
                        }
                    }
                } else if (name == "ENTITIES") {
                    read_entities(i, entities_, "ENDSEC");
                }
            } else {
                ++i;
            }
        }
        // What a unit is: as the header says; unsaid, inches in an imperial drawing and millimetres otherwise.
        static const double by_code[21] = {0, 0.0254, 0.3048, 1609.344, 0.001, 0.01, 1.0, 1000.0, 2.54e-8, 2.54e-5, 0.9144,
                                           1e-10, 1e-9, 1e-6, 0.1, 10.0, 100.0, 1e9, 1.495978707e11, 9.4607e15, 3.0857e16};
        metres_per_unit = units >= 1 && units <= 20 ? by_code[units] : measurement == 0 ? 0.0254 : 0.001;

        for (const DxfEntity& entity : entities_) emit(entity, Placing(), raw, 0, nullptr);
        if (solids_) {
            diagnostics.warn(where, std::to_string(solids_) + " solids are stored in AutoCAD's own solid form, which a DXF does not describe as faces: "
                                    "they are left out (export them as meshes, or as polyface meshes with 3DFACE)");
        }
        if (raw.triangles.empty() && (lines_ || !entities_.empty())) {
            diagnostics.warn(where, "it has no surfaces, only lines: a drawing's outlines are not something beams can land on (give them a thickness, or export faces)");
        }
    }

private:
    struct Block {
        double base[3] = {0, 0, 0};
        std::vector<DxfEntity> entities;
    };

    static std::string_view line(std::string_view text, size_t& at) {
        if (at >= text.size()) {    // past the last line: a file that ends on a group's code, or without a line end
            at = text.size();
            return std::string_view();
        }
        size_t end = text.find('\n', at);
        if (end == std::string_view::npos) end = text.size();
        std::string_view out = text.substr(at, end - at);
        at = end + 1;
        if (!out.empty() && out.back() == '\r') out.remove_suffix(1);
        return out;
    }

    bool ends_section(size_t i) const { return groups_[i].code == 0 && text::trim(groups_[i].value) == "ENDSEC"; }

    // The entities from `i` up to the one named `until`, which is stepped over.
    void read_entities(size_t& i, std::vector<DxfEntity>& out, const char* until) {
        DxfEntity* open_polyline = nullptr;
        while (i < groups_.size()) {
            if (groups_[i].code != 0) {
                ++i;
                continue;
            }
            const std::string_view type = text::trim(groups_[i].value);
            if (type == until || type == "ENDSEC" || type == "EOF") {
                if (type == until) ++i;
                return;
            }
            DxfEntity entity;
            entity.type = type;
            for (++i; i < groups_.size() && groups_[i].code != 0; ++i) entity.groups.push_back(groups_[i]);
            if (type == "VERTEX") {
                if (open_polyline && open_polyline->vertices.size() < kMostVertices) open_polyline->vertices.push_back(std::move(entity));
            } else if (type == "SEQEND") {
                open_polyline = nullptr;
            } else if (out.size() < kMostVertices) {
                out.push_back(std::move(entity));
                open_polyline = type == "POLYLINE" ? &out.back() : nullptr;
            }
        }
    }

    // The material of a layer and colour: one for each pair in use, named after the layer.
    uint32_t material_of(const DxfEntity& entity, Raw& raw, const DxfEntity* inside) {
        std::string layer(entity.word(8));
        long long colour = entity.whole(62, 256);
        if (inside && (layer.empty() || layer == "0")) layer = std::string(inside->word(8));    // layer 0 in a block takes the insert's
        if (colour == 0 && inside) colour = inside->whole(62, 256);                              // "by block"
        if (colour == 256 || colour <= 0) {
            const auto found = layer_colour_.find(layer);
            colour = found == layer_colour_.end() ? 7 : found->second;
        }
        const std::string key = layer + "\n" + std::to_string(colour);
        const auto known = materials_.find(key);
        if (known != materials_.end()) return known->second;
        MeshMaterial material;
        material.name = layer.empty() ? "0" : layer;
        aci_colour(colour, material.color);
        material.double_sided = true;    // a drawing's faces are not wound one way
        raw.materials.push_back(std::move(material));
        const uint32_t number = static_cast<uint32_t>(raw.materials.size() - 1);
        materials_[key] = number;
        return number;
    }

    static bool room(const Raw& raw, size_t more) { return raw.positions.size() / 3 + more <= kMostVertices; }

    // An outline in its entity's own frame, at `low`, drawn up to `high` where that differs: the walls,
    // and for a closed one its two ends.
    void extrude(const std::vector<std::array<double, 2>>& ring, bool closed, double low, double high, const Placing& placing, Raw& raw, uint32_t material) {
        if (ring.size() < 2 || !room(raw, ring.size() * 4)) return;
        const bool flat = std::fabs(high - low) < 1e-12;
        if (flat && !closed) {
            ++lines_;
            return;
        }
        if (!flat) {
            const size_t sides = closed ? ring.size() : ring.size() - 1;
            for (size_t i = 0; i < sides; ++i) {
                const auto& a = ring[i];
                const auto& b = ring[(i + 1) % ring.size()];
                const uint32_t v0 = add_vertex(raw, placing, a[0], a[1], low), v1 = add_vertex(raw, placing, b[0], b[1], low);
                const uint32_t v2 = add_vertex(raw, placing, b[0], b[1], high), v3 = add_vertex(raw, placing, a[0], a[1], high);
                add_triangle(raw, v0, v1, v2, material);
                add_triangle(raw, v0, v2, v3, material);
            }
        }
        if (!closed || ring.size() < 3) return;
        std::vector<uint32_t> cap;
        triangulate(ring, cap);
        for (double height : {low, high}) {
            const uint32_t first = static_cast<uint32_t>(raw.positions.size() / 3);
            for (const auto& corner : ring) add_vertex(raw, placing, corner[0], corner[1], height);
            for (size_t t = 0; t + 2 < cap.size(); t += 3) add_triangle(raw, first + cap[t], first + cap[t + 1], first + cap[t + 2], material);
            if (flat) break;
        }
    }

    // A stretch from one corner to the next that bulges into an arc, as corners along it.
    static void arc_to(std::vector<std::array<double, 2>>& ring, const std::array<double, 2>& from, const std::array<double, 2>& to, double bulge) {
        const double chord = std::hypot(to[0] - from[0], to[1] - from[1]);
        if (std::fabs(bulge) < 1e-9 || chord < 1e-12) return;
        const double angle = 4.0 * std::atan(bulge);    // the arc's whole angle, counter-clockwise if positive
        const double radius = chord / (2.0 * std::sin(std::fabs(angle) / 2.0));
        const double mid[2] = {(from[0] + to[0]) / 2.0, (from[1] + to[1]) / 2.0};
        const double away = std::sqrt(std::max(radius * radius - chord * chord / 4.0, 0.0)) * ((std::fabs(angle) > kPi) == (bulge > 0.0) ? -1.0 : 1.0);
        const double centre[2] = {mid[0] - away * (to[1] - from[1]) / chord, mid[1] + away * (to[0] - from[0]) / chord};
        const double start = std::atan2(from[1] - centre[1], from[0] - centre[0]);
        const int steps = std::max(1, static_cast<int>(std::ceil(std::fabs(angle) / (kPi / 16.0))));
        for (int k = 1; k < steps; ++k) {
            const double at = start + angle * static_cast<double>(k) / static_cast<double>(steps);
            ring.push_back({centre[0] + radius * std::cos(at), centre[1] + radius * std::sin(at)});
        }
    }

    void emit(const DxfEntity& entity, const Placing& placing, Raw& raw, int depth, const DxfEntity* inside) {
        const std::string_view type = entity.type;
        if (type == "3DFACE") {
            if (!room(raw, 4)) return;
            const uint32_t material = material_of(entity, raw, inside);
            uint32_t corner[4];
            double at[4][3];
            for (int k = 0; k < 4; ++k) {
                for (int axis = 0; axis < 3; ++axis) at[k][axis] = entity.number(10 + k + 10 * axis, k == 3 ? at[2][axis] : 0.0);
                corner[k] = add_vertex(raw, placing, at[k][0], at[k][1], at[k][2]);
            }
            add_triangle(raw, corner[0], corner[1], corner[2], material);
            if (at[3][0] != at[2][0] || at[3][1] != at[2][1] || at[3][2] != at[2][2]) add_triangle(raw, corner[0], corner[2], corner[3], material);
        } else if (type == "SOLID" || type == "TRACE") {
            // Four corners, the last two the other way round than one would draw them.
            const double z = entity.number(30, 0.0);
            std::vector<std::array<double, 2>> ring;
            for (int k : {0, 1, 3, 2}) {
                const std::array<double, 2> corner = {entity.number(10 + k, entity.number(12, 0.0)), entity.number(20 + k, entity.number(22, 0.0))};
                if (ring.empty() || ring.back() != corner) ring.push_back(corner);
            }
            extrude(ring, true, z, z + entity.number(39, 0.0), times(placing, dxf_frame(entity)), raw, material_of(entity, raw, inside));
        } else if (type == "LWPOLYLINE") {
            const std::vector<double> xs = entity.every(10), ys = entity.every(20);
            // A bulge belongs to the corner it follows: read in file order, each after its own 10 and 20.
            std::vector<double> bulges(xs.size(), 0.0);
            size_t corner_index = 0;
            bool seen = false;
            for (const DxfGroup& group : entity.groups) {
                if (group.code == 10) {
                    corner_index = seen ? corner_index + 1 : 0;
                    seen = true;
                } else if (group.code == 42 && seen && corner_index < bulges.size()) {
                    double value = 0.0;
                    if (text::parse_double(text::trim(group.value), value) && std::isfinite(value)) bulges[corner_index] = value;
                }
            }
            const bool closed = (entity.whole(70, 0) & 1) != 0;
            std::vector<std::array<double, 2>> ring;
            const size_t count = std::min(xs.size(), ys.size());
            for (size_t k = 0; k < count; ++k) {
                ring.push_back({xs[k], ys[k]});
                if (k + 1 < count || closed) arc_to(ring, {xs[k], ys[k]}, {xs[(k + 1) % count], ys[(k + 1) % count]}, bulges[k]);
            }
            const double z = entity.number(38, 0.0);
            extrude(ring, closed, z, z + entity.number(39, 0.0), times(placing, dxf_frame(entity)), raw, material_of(entity, raw, inside));
        } else if (type == "POLYLINE") {
            const long long flags = entity.whole(70, 0);
            const uint32_t material = material_of(entity, raw, inside);
            if (flags & 64) {
                // A polyface mesh: corners first, then faces that name them, counted from 1 (negative: an edge not drawn).
                std::vector<uint32_t> corner;
                for (const DxfEntity& vertex : entity.vertices) {
                    const long long kind = vertex.whole(70, 0);
                    if ((kind & 128) && (kind & 64)) {
                        if (!room(raw, 1)) return;
                        corner.push_back(add_vertex(raw, placing, vertex.number(10, 0.0), vertex.number(20, 0.0), vertex.number(30, 0.0)));
                    } else if (kind & 128) {
                        uint32_t named[4];
                        int have = 0;
                        for (int code = 71; code <= 74; ++code) {
                            const long long index = std::llabs(vertex.whole(code, 0));
                            if (index >= 1 && static_cast<size_t>(index) <= corner.size()) named[have++] = corner[static_cast<size_t>(index - 1)];
                        }
                        if (have >= 3) add_triangle(raw, named[0], named[1], named[2], material);
                        if (have == 4) add_triangle(raw, named[0], named[2], named[3], material);
                    }
                }
            } else if (flags & 16) {
                // A polygon mesh: M rows of N corners, either of which may close on itself.
                const long long m = entity.whole(71, 0), n = entity.whole(72, 0);
                if (m < 2 || n < 2 || m > 4096 || n > 4096 || static_cast<size_t>(m * n) > entity.vertices.size() || !room(raw, static_cast<size_t>(m * n))) return;
                const uint32_t first = static_cast<uint32_t>(raw.positions.size() / 3);
                for (long long k = 0; k < m * n; ++k) {
                    const DxfEntity& vertex = entity.vertices[static_cast<size_t>(k)];
                    add_vertex(raw, placing, vertex.number(10, 0.0), vertex.number(20, 0.0), vertex.number(30, 0.0));
                }
                const long long rows = (flags & 1) ? m : m - 1, columns = (flags & 32) ? n : n - 1;
                for (long long r = 0; r < rows; ++r) {
                    for (long long c = 0; c < columns; ++c) {
                        const uint32_t a = first + static_cast<uint32_t>(r * n + c), b = first + static_cast<uint32_t>(r * n + (c + 1) % n);
                        const uint32_t d = first + static_cast<uint32_t>(((r + 1) % m) * n + c), e = first + static_cast<uint32_t>(((r + 1) % m) * n + (c + 1) % n);
                        add_triangle(raw, a, b, e, material);
                        add_triangle(raw, a, e, d, material);
                    }
                }
            } else if (flags & 8) {
                ++lines_;    // a line through space: no surface
            } else {
                std::vector<std::array<double, 2>> ring;
                const bool closed = (flags & 1) != 0;
                for (size_t k = 0; k < entity.vertices.size(); ++k) {
                    const DxfEntity& vertex = entity.vertices[k];
                    const std::array<double, 2> here = {vertex.number(10, 0.0), vertex.number(20, 0.0)};
                    ring.push_back(here);
                    if (k + 1 < entity.vertices.size() || closed) {
                        const DxfEntity& next = entity.vertices[(k + 1) % entity.vertices.size()];
                        arc_to(ring, here, {next.number(10, 0.0), next.number(20, 0.0)}, vertex.number(42, 0.0));
                    }
                }
                const double z = entity.number(30, 0.0);
                extrude(ring, closed, z, z + entity.number(39, 0.0), times(placing, dxf_frame(entity)), raw, material);
            }
        } else if (type == "CIRCLE") {
            const double radius = entity.number(40, 0.0), z = entity.number(30, 0.0);
            if (!(radius > 0.0)) return;
            std::vector<std::array<double, 2>> ring;
            for (int k = 0; k < 32; ++k) {
                ring.push_back({entity.number(10, 0.0) + radius * std::cos(2.0 * kPi * k / 32.0), entity.number(20, 0.0) + radius * std::sin(2.0 * kPi * k / 32.0)});
            }
            if (std::fabs(entity.number(39, 0.0)) < 1e-12) {
                ++lines_;    // an outline only
                return;
            }
            extrude(ring, true, z, z + entity.number(39, 0.0), times(placing, dxf_frame(entity)), raw, material_of(entity, raw, inside));
        } else if (type == "LINE") {
            const double thickness = entity.number(39, 0.0);
            if (std::fabs(thickness) < 1e-12 || !room(raw, 4)) {
                ++lines_;
                return;
            }
            // Drawn up along its extrusion direction: a wall one line long.
            const Placing frame = dxf_frame(entity);
            const double up[3] = {frame.m[0][2] * thickness, frame.m[1][2] * thickness, frame.m[2][2] * thickness};
            const double a[3] = {entity.number(10, 0.0), entity.number(20, 0.0), entity.number(30, 0.0)};
            const double b[3] = {entity.number(11, 0.0), entity.number(21, 0.0), entity.number(31, 0.0)};
            const uint32_t material = material_of(entity, raw, inside);
            const uint32_t v0 = add_vertex(raw, placing, a[0], a[1], a[2]), v1 = add_vertex(raw, placing, b[0], b[1], b[2]);
            const uint32_t v2 = add_vertex(raw, placing, b[0] + up[0], b[1] + up[1], b[2] + up[2]), v3 = add_vertex(raw, placing, a[0] + up[0], a[1] + up[1], a[2] + up[2]);
            add_triangle(raw, v0, v1, v2, material);
            add_triangle(raw, v0, v2, v3, material);
        } else if (type == "MESH") {
            // A subdivision mesh's cage: its corners, then its faces as runs of "how many, which".
            const std::vector<double> xs = entity.every(10), ys = entity.every(20), zs = entity.every(30);
            const size_t count = std::min(xs.size(), std::min(ys.size(), zs.size()));
            if (count < 3 || !room(raw, count)) return;
            const uint32_t material = material_of(entity, raw, inside);
            const uint32_t first = static_cast<uint32_t>(raw.positions.size() / 3);
            for (size_t k = 0; k < count; ++k) add_vertex(raw, placing, xs[k], ys[k], zs[k]);
            bool in_faces = false;
            long long left = 0;
            std::vector<long long> face;
            for (const DxfGroup& group : entity.groups) {
                if (group.code == 93) {
                    in_faces = true;
                } else if (group.code == 94) {
                    in_faces = false;
                } else if (group.code == 90 && in_faces) {
                    long long value = 0;
                    if (!text::parse_int(text::trim(group.value), value)) continue;
                    if (left == 0) {
                        left = value > 0 && value < 1000 ? value : 0;
                        face.clear();
                    } else {
                        face.push_back(value);
                        if (--left == 0) {
                            bool good = face.size() >= 3;
                            for (long long index : face) good = good && index >= 0 && static_cast<size_t>(index) < count;
                            for (size_t k = 1; good && k + 1 < face.size(); ++k) {
                                add_triangle(raw, first + static_cast<uint32_t>(face[0]), first + static_cast<uint32_t>(face[k]), first + static_cast<uint32_t>(face[k + 1]), material);
                            }
                        }
                    }
                }
            }
        } else if (type == "INSERT") {
            const auto found = blocks_.find(std::string(entity.word(2)));
            if (found == blocks_.end() || depth >= 8) return;
            const Block& block = found->second;
            const Placing local = times(times(dxf_frame(entity), moved(entity.number(10, 0.0), entity.number(20, 0.0), entity.number(30, 0.0))),
                                        times(turned(2, entity.number(50, 0.0)),
                                              times(scaled(entity.number(41, 1.0), entity.number(42, 1.0), entity.number(43, 1.0)),
                                                    moved(-block.base[0], -block.base[1], -block.base[2]))));
            const Placing whole = times(placing, local);
            for (const DxfEntity& part : block.entities) emit(part, whole, raw, depth + 1, &entity);
        } else if (type == "3DSOLID" || type == "BODY" || type == "REGION" || type == "SURFACE") {
            ++solids_;
        } else if (type == "ARC" || type == "SPLINE" || type == "ELLIPSE") {
            ++lines_;
        }
    }

    std::vector<DxfGroup> groups_;
    size_t unread_ = 0;
    std::map<std::string, long long> layer_colour_;
    std::map<std::string, Block> blocks_;
    std::vector<DxfEntity> entities_;
    std::map<std::string, uint32_t> materials_;
    size_t solids_ = 0;
    size_t lines_ = 0;
};

}  // namespace

MeshResult parse_fbx(const uint8_t* data, size_t size, double* metres_per_unit) {
    MeshResult result;
    const char* where = "FBX";
    if (metres_per_unit) *metres_per_unit = 0.01;
    static const char magic[] = "Kaydara FBX Binary  ";
    if (!data || size < 27 || std::memcmp(data, magic, sizeof(magic) - 1) != 0) {
        const bool as_text = data && size > 8 && std::string_view(reinterpret_cast<const char*>(data), std::min<size_t>(size, 200)).find("FBX") != std::string_view::npos;
        result.diagnostics.error(where, as_text ? "it is an FBX written as text, which is not read: export it as a binary FBX" : "not a binary FBX file");
        return result;
    }
    std::vector<FbxNode> top;
    if (!FbxFile(data, size).read(top)) {
        result.diagnostics.error(where, "it is damaged, or larger than a model this reads");
        return result;
    }
    const FbxNode* objects = nullptr;
    const FbxNode* connections = nullptr;
    const FbxNode* settings = nullptr;
    for (const FbxNode& node : top) {
        if (node.name == "Objects") objects = &node;
        if (node.name == "Connections") connections = &node;
        if (node.name == "GlobalSettings") settings = &node;
    }
    if (!objects) {
        result.diagnostics.error(where, "it holds no objects");
        return result;
    }

    // Which way is up, and what a unit is: centimetres times the scale factor.
    double scratch[3] = {1.0, 0.0, 0.0};
    const FbxNode* global = settings ? settings->child("Properties70") : nullptr;
    const int up_axis = fbx_property(global, "UpAxis", scratch) ? static_cast<int>(scratch[0]) : 1;
    scratch[0] = 1.0;
    const double unit = fbx_property(global, "UnitScaleFactor", scratch) && scratch[0] > 0.0 && std::isfinite(scratch[0]) ? scratch[0] / 100.0 : 0.01;
    if (metres_per_unit) *metres_per_unit = unit;

    std::map<long long, const FbxNode*> geometries, materials;
    std::map<long long, FbxModel> models;
    for (const FbxNode& node : objects->children) {
        if (node.values.empty()) continue;
        const long long id = node.values[0].whole;
        if (node.name == "Geometry") {
            geometries[id] = &node;
        } else if (node.name == "Material") {
            materials[id] = &node;
        } else if (node.name == "Model") {
            const FbxNode* properties = node.child("Properties70");
            double t[3] = {0, 0, 0}, r[3] = {0, 0, 0}, s[3] = {1, 1, 1}, pre[3] = {0, 0, 0}, post[3] = {0, 0, 0};
            double r_offset[3] = {0, 0, 0}, r_pivot[3] = {0, 0, 0}, s_offset[3] = {0, 0, 0}, s_pivot[3] = {0, 0, 0};
            double gt[3] = {0, 0, 0}, gr[3] = {0, 0, 0}, gs[3] = {1, 1, 1};
            fbx_property(properties, "Lcl Translation", t);
            fbx_property(properties, "Lcl Rotation", r);
            fbx_property(properties, "Lcl Scaling", s);
            fbx_property(properties, "PreRotation", pre);
            fbx_property(properties, "PostRotation", post);
            fbx_property(properties, "RotationOffset", r_offset);
            fbx_property(properties, "RotationPivot", r_pivot);
            fbx_property(properties, "ScalingOffset", s_offset);
            fbx_property(properties, "ScalingPivot", s_pivot);
            fbx_property(properties, "GeometricTranslation", gt);
            fbx_property(properties, "GeometricRotation", gr);
            fbx_property(properties, "GeometricScaling", gs);
            FbxModel model;
            // As the FBX SDK composes a node: T Roff Rp Rpre R Rpost^-1 Rp^-1 Soff Sp S Sp^-1.
            Placing local = moved(t[0], t[1], t[2]);
            local = times(local, moved(r_offset[0] + r_pivot[0], r_offset[1] + r_pivot[1], r_offset[2] + r_pivot[2]));
            local = times(local, times(fbx_turn(pre), times(fbx_turn(r), transposed(fbx_turn(post)))));
            local = times(local, moved(s_offset[0] + s_pivot[0] - r_pivot[0], s_offset[1] + s_pivot[1] - r_pivot[1], s_offset[2] + s_pivot[2] - r_pivot[2]));
            local = times(local, times(scaled(s[0], s[1], s[2]), moved(-s_pivot[0], -s_pivot[1], -s_pivot[2])));
            model.local = local;
            model.geometric = times(moved(gt[0], gt[1], gt[2]), times(fbx_turn(gr), scaled(gs[0], gs[1], gs[2])));
            models[id] = model;
        }
    }
    // What hangs on what: a shape on its model, a model on its parent, materials on their model in order.
    std::vector<std::pair<long long, long long>> shaped;    // geometry, model
    if (connections) {
        for (const FbxNode& link : connections->children) {
            if (link.name != "C" || link.values.size() < 3 || link.values[0].text != "OO") continue;
            const long long child = link.values[1].whole, parent = link.values[2].whole;
            const auto model = models.find(parent);
            if (geometries.count(child) && model != models.end()) {
                shaped.emplace_back(child, parent);
            } else if (materials.count(child) && model != models.end()) {
                model->second.materials.push_back(child);
            } else if (models.count(child) && parent != child) {
                models[child].parent = parent;
            }
        }
    }
    auto world_of = [&](long long id) {
        Placing world;
        std::vector<const FbxModel*> chain;
        for (int depth = 0; depth < 256; ++depth) {
            const auto found = models.find(id);
            if (found == models.end()) break;
            chain.push_back(&found->second);
            id = found->second.parent;
        }
        for (size_t k = chain.size(); k-- > 0;) world = times(world, chain[k]->local);
        return world;
    };
    // The file's axes to the mesh's: Z up, metres.
    Placing to_mesh = scaled(unit, unit, unit);
    if (up_axis == 1) {
        Placing turn;    // (x, y, z) with Y up is (x, -z, y) with Z up
        turn.m[1][1] = 0.0;
        turn.m[1][2] = -1.0;
        turn.m[2][1] = 1.0;
        turn.m[2][2] = 0.0;
        to_mesh = times(turn, to_mesh);
    } else if (up_axis != 2) {
        result.diagnostics.warn(where, "it says X is up, which is taken as it stands: turn the model if it lies on its side");
    }

    Raw raw;
    std::map<long long, uint32_t> material_number;
    bool any_uvs = false;
    for (const auto& [geometry_id, model_id] : shaped) {
        const FbxNode& geometry = *geometries[geometry_id];
        const FbxNode* vertices = geometry.child("Vertices");
        const FbxNode* indices = geometry.child("PolygonVertexIndex");
        if (!vertices || !indices || vertices->values.empty() || indices->values.empty()) continue;
        const std::vector<double>& points = vertices->values[0].numbers;
        const std::vector<long long>& polygon_vertices = indices->values[0].wholes;
        const FbxModel& model = models[model_id];
        const Placing placing = times(to_mesh, times(world_of(model_id), model.geometric));

        // Texture coordinates, per corner of each polygon or per vertex, straight or through an index.
        const FbxNode* uv_layer = geometry.child("LayerElementUV");
        const std::vector<double>* uv = nullptr;
        const std::vector<long long>* uv_index = nullptr;
        bool uv_by_corner = true;
        if (uv_layer) {
            const FbxNode* values = uv_layer->child("UV");
            const FbxNode* index = uv_layer->child("UVIndex");
            const FbxNode* mapping = uv_layer->child("MappingInformationType");
            const FbxNode* reference = uv_layer->child("ReferenceInformationType");
            if (values && !values->values.empty() && values->values[0].numbers.size() >= 2) uv = &values->values[0].numbers;
            const bool indexed = reference && !reference->values.empty() && reference->values[0].text == "IndexToDirect";
            if (indexed && index && !index->values.empty()) uv_index = &index->values[0].wholes;
            uv_by_corner = !(mapping && !mapping->values.empty() && (mapping->values[0].text == "ByVertice" || mapping->values[0].text == "ByVertex"));
        }
        // Which material each polygon wears.
        const FbxNode* material_layer = geometry.child("LayerElementMaterial");
        const std::vector<long long>* worn = nullptr;
        bool one_material = true;
        if (material_layer) {
            const FbxNode* values = material_layer->child("Materials");
            const FbxNode* mapping = material_layer->child("MappingInformationType");
            if (values && !values->values.empty()) worn = &values->values[0].wholes;
            one_material = !(mapping && !mapping->values.empty() && mapping->values[0].text == "ByPolygon");
        }
        auto material_of = [&](size_t polygon) -> uint32_t {
            long long slot = 0;
            if (worn && !worn->empty()) slot = one_material ? (*worn)[0] : polygon < worn->size() ? (*worn)[polygon] : 0;
            if (slot < 0 || static_cast<size_t>(slot) >= model.materials.size()) return kNoMaterial;
            const long long id = model.materials[static_cast<size_t>(slot)];
            const auto known = material_number.find(id);
            if (known != material_number.end()) return known->second;
            const FbxNode& described = *materials[id];
            MeshMaterial material;
            material.name = fbx_name(described);
            const FbxNode* properties = described.child("Properties70");
            double colour[3] = {0.8, 0.8, 0.8}, amount[3] = {1.0, 0.0, 0.0}, shine[3] = {-1.0, 0.0, 0.0};
            if (!fbx_property(properties, "DiffuseColor", colour)) fbx_property(properties, "Diffuse", colour);
            fbx_property(properties, "DiffuseFactor", amount);
            for (int k = 0; k < 3; ++k) material.color[k] = detail::linear_from_srgb(colour[k] * (amount[0] > 0.0 ? std::min(amount[0], 1.0) : 1.0));
            if (fbx_property(properties, "ShininessExponent", shine) || fbx_property(properties, "Shininess", shine)) {
                if (shine[0] >= 0.0) material.roughness = static_cast<float>(std::min(1.0, std::sqrt(2.0 / (std::min(shine[0], 1000.0) + 2.0))));
            }
            raw.materials.push_back(std::move(material));
            const uint32_t number = static_cast<uint32_t>(raw.materials.size() - 1);
            material_number[id] = number;
            return number;
        };

        std::unordered_map<uint64_t, uint32_t> corners;    // (vertex, texture coordinate) -> the mesh's vertex
        std::vector<uint32_t> polygon;
        size_t polygon_number = 0;
        for (size_t pv = 0; pv < polygon_vertices.size(); ++pv) {
            const long long written = polygon_vertices[pv];
            const long long vertex = written < 0 ? ~written : written;
            if (vertex < 0 || static_cast<size_t>(vertex) * 3 + 2 >= points.size()) {
                result.diagnostics.error(where, "a polygon names a vertex the file does not have");
                return result;
            }
            long long uv_slot = -1;
            if (uv) {
                const long long along = uv_by_corner ? static_cast<long long>(pv) : vertex;
                uv_slot = uv_index ? (static_cast<size_t>(along) < uv_index->size() ? (*uv_index)[static_cast<size_t>(along)] : -1) : along;
                if (uv_slot < 0 || static_cast<size_t>(uv_slot) * 2 + 1 >= uv->size()) uv_slot = -1;
            }
            const uint64_t key = (static_cast<uint64_t>(vertex) << 32) | static_cast<uint64_t>(static_cast<uint32_t>(uv_slot + 1));
            auto known = corners.find(key);
            if (known == corners.end()) {
                if (raw.positions.size() / 3 >= kMostVertices) {
                    result.diagnostics.error(where, "it has more vertices than a model this reads");
                    return result;
                }
                const size_t p = static_cast<size_t>(vertex) * 3;
                const uint32_t made = add_vertex(raw, placing, points[p], points[p + 1], points[p + 2]);
                if (uv_slot >= 0) {
                    any_uvs = true;
                    raw.uvs.push_back((*uv)[static_cast<size_t>(uv_slot) * 2]);
                    raw.uvs.push_back(1.0 - (*uv)[static_cast<size_t>(uv_slot) * 2 + 1]);    // FBX counts up from the bottom; the mesh from the top
                } else {
                    raw.uvs.insert(raw.uvs.end(), {0.0, 0.0});
                }
                known = corners.emplace(key, made).first;
            }
            polygon.push_back(known->second);
            if (written < 0) {
                const uint32_t material = material_of(polygon_number++);
                for (size_t k = 1; k + 1 < polygon.size(); ++k) add_triangle(raw, polygon[0], polygon[k], polygon[k + 1], material);
                polygon.clear();
            }
        }
    }
    if (raw.triangles.empty()) {
        result.diagnostics.error(where, "it holds no meshes");
        return result;
    }
    if (!any_uvs) raw.uvs.clear();
    if (raw.materials.empty()) raw.triangle_material.clear();
    detail::finish_mesh(raw, result, where);
    return result;
}

MeshResult parse_dxf(std::string_view text, double* metres_per_unit) {
    MeshResult result;
    const char* where = "DXF";
    double unit = 0.001;
    if (metres_per_unit) *metres_per_unit = unit;
    if (text.compare(0, 18, "AutoCAD Binary DXF") == 0) {
        result.diagnostics.error(where, "it is a binary DXF, which is not read: save it as a text (ASCII) DXF");
        return result;
    }
    DxfFile file(text);
    if (!file.looks_right()) {
        result.diagnostics.error(where, "not a DXF file");
        return result;
    }
    Raw raw;
    file.read(raw, unit, result.diagnostics, where);
    if (metres_per_unit) *metres_per_unit = unit;
    if (raw.triangles.empty()) {
        result.diagnostics.error(where, "it holds no surfaces");
        return result;
    }
    for (double& coordinate : raw.positions) coordinate *= unit;    // metres, as every reader hands over
    detail::finish_mesh(raw, result, where);
    return result;
}

}  // namespace viz
