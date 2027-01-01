// A rig as a light drawing of itself, for an editor and for a page in a browser: each thing's shape
// in few triangles, plainly coloured, small enough to hand to a page as text.
//
// Shapes are in metres, Z up, in the thing's own coordinates, as vizcore/mesh.h has them.
#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

#include "vizcore/archive.h"
#include "vizcore/fixture_state.h"
#include "vizcore/gdtf.h"
#include "vizcore/mesh.h"
#include "vizcore/types.h"

namespace viz {

// A whole fixture at rest as one shape: every part's model file (or the plain shape its Model
// states, where it has none) where its description puts it, and a disc for each lens that has no
// model of its own. Lenses wear a material called "lens", those over 30 cm across "face". Each part has at most `max_part`
// triangles.
VIZCORE_API Mesh fixture_mesh(const FixtureType& fixture, std::string_view root_geometry, const Archive* gdtf, size_t max_part = 1500);

// The same cut where the fixture moves: the first shape is what stands still, in the fixture's own
// coordinates; then one for each geometry of `moving` (indices into the expanded tree), what it
// carries short of the next that moves, in that geometry's coordinates.
VIZCORE_API std::vector<Mesh> fixture_part_meshes(const FixtureType& fixture, std::string_view root_geometry, const Archive* gdtf,
                                                  const std::vector<int>& moving, size_t max_part = 1500);

// How a fixture is to be read in its show: its own and its type's pan and tilt corrections, its type's dimmer
// curve, light output, zoom and frost.
struct LookOptions {
    bool invert_pan = false, invert_tilt = false;
    double pan_offset = 0.0, tilt_offset = 0.0;    // degrees
    DimmerCurve curve = DimmerCurve::Linear;
    BeamSetup beams;
};

// Light leaving a fixture in one direction: its lenses that point the same way taken together.
// Metres, the fixture's own coordinates.
struct LookLight {
    double at[3] = {0, 0, 0};      // the middle of its lenses
    double way[3] = {0, 0, -1};
    double radius = 0.0;           // of all its lenses together
    double beam_angle = 0.0, field_angle = 0.0;    // degrees, with the iris and the frost as they stand
    double candela = 0.0;          // at its middle
    double color[3] = {1, 1, 1};   // linear, the largest 1
};

// A fixture as some DMX has it: where each of its moving parts stands (matrices into the fixture's
// coordinates, in the order of `moving`), its lights, and what its lenses glow with.
struct FixtureLook {
    std::vector<Matrix4> parts;
    std::vector<LookLight> lights;
    double glow[3] = {0, 0, 0};    // linear; 0 0 0 dark, no part above 1
};

// The geometries that a mode's channels pan, tilt, turn or slide, parents first.
VIZCORE_API std::vector<int> moving_parts(const FixtureModel& model);
// `dmx` is the fixture's own slots, from its first; null or short: the rest at their defaults, and dark without any.
VIZCORE_API FixtureLook fixture_look(const FixtureModel& model, const std::vector<int>& moving, const uint8_t* dmx, size_t size, const LookOptions& options);

// How far a ray goes before it meets one of the triangles (places in one space, `way` of length 1),
// and the side it meets, facing the ray; `most` and no side if none is nearer.
struct Landing {
    double distance = 0.0;
    double side[3] = {0, 0, 0};
};
struct Surface {    // a shape as it stands: its triangles' corners, nine numbers each, and the box round them
    std::vector<float> corners;
    float low[3] = {0, 0, 0}, high[3] = {0, 0, 0};
};
VIZCORE_API Surface surface_of(const Mesh& mesh, const Matrix4& at);
VIZCORE_API Landing land(const std::vector<Surface>& surfaces, const double from[3], const double way[3], double most);

// The shape in at most about `max_triangles`: points that lie close together become one, the more
// coarsely the more there are, and what then has no area is dropped. A shape that is small enough
// already is returned as it is. Normals and texture coordinates are not kept.
VIZCORE_API Mesh simplified(const Mesh& mesh, size_t max_triangles);

// A shape packed small: each point as three 16-bit shares of the box it lies in, with a colour of
// its own (sRGB, 8 bits a channel, and in the fourth 255 where it is a lens, 128 where it is the
// face of an LED panel or another light as large), and the triangles.
struct PackedMesh {
    float low[3] = {0, 0, 0};
    float size[3] = {0, 0, 0};
    std::vector<uint16_t> positions;    // 3 a point
    std::vector<uint8_t> colours;       // 4 a point
    std::vector<uint32_t> triangles;    // 3 point numbers each
};
VIZCORE_API PackedMesh pack_mesh(const Mesh& mesh);

VIZCORE_API std::string base64(const uint8_t* data, size_t size);

}  // namespace viz
