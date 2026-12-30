// What a model reader hands over: vertices and triangles as its file has them, loose, for
// finish_mesh to make a Mesh of (the triangles with no area dropped, normals worked out where the
// file gives none, bounds). Internal to the library: shared by the readers in mesh.cpp and
// model_formats.cpp.
#pragma once

#include <cstdint>
#include <vector>

#include "vizcore/mesh.h"

namespace viz {
namespace detail {

struct Raw {
    std::vector<double> positions;
    std::vector<double> normals;    // empty, or one per position
    std::vector<double> uvs;        // empty, or two per position
    std::vector<uint32_t> triangles;
    std::vector<uint32_t> triangle_material;    // empty, or one per triangle
    std::vector<MeshMaterial> materials;
};

// A colour as a file stores it (sRGB, 0 to 1) into the linear light a renderer works in.
float linear_from_srgb(double encoded);

// `result.ok` is set when a mesh came of it; what is wrong is said in its diagnostics under `where`.
void finish_mesh(Raw& raw, MeshResult& result, const char* where);

}  // namespace detail
}  // namespace viz
