// Shared value types for the visualizer core. No Unreal headers, no exceptions.
#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

// Marks what other Unreal modules may call. In the standalone build it is empty. Unreal's build
// defines it as DLLEXPORT or DLLIMPORT, macros its platform headers provide; the core is compiled
// without those headers, so they are supplied here when missing.
#ifndef VIZCORE_API
#define VIZCORE_API
#elif !defined(DLLEXPORT)
#if defined(_MSC_VER)
#define DLLEXPORT __declspec(dllexport)
#define DLLIMPORT __declspec(dllimport)
#else
#define DLLEXPORT __attribute__((visibility("default")))
#define DLLIMPORT __attribute__((visibility("default")))
#endif
#endif

namespace viz {

enum class Severity { Warning, Error };

struct Diagnostic {
    Severity severity;
    std::string where;    // path to the offending node, e.g. "DMXMode 'Standard' / DMXChannel 'Head_Pan'"
    std::string message;
};

// Everything a parser had to say about a file. An Error means the result is unusable or a part of
// it was dropped; a Warning means a default or a repair was applied.
struct VIZCORE_API Diagnostics {
    std::vector<Diagnostic> items;

    void warn(std::string where, std::string message);
    void error(std::string where, std::string message);
    bool has_errors() const;
    size_t count(Severity severity) const;
};

// CIE 1931 xyY. The default is the white point GDTF uses for unspecified colours.
struct ColorCIE {
    double x = 0.3127;
    double y = 0.3290;
    double Y = 100.0;
};

// A DMX value as GDTF writes it: "<value>/<bytes>", with a trailing "s" selecting byte shifting
// instead of byte mirroring when it is converted to another resolution.
struct DmxValue {
    uint32_t value = 0;
    int bytes = 1;
    bool shift = false;
};

VIZCORE_API bool parse_dmx_value(std::string_view text, DmxValue& out);

// Largest value an n-byte channel can carry; n is clamped to 1-4.
VIZCORE_API uint32_t dmx_max(int bytes);

// Converts to a channel's resolution. Widening mirrors the bytes (255/1 becomes 65535 on a 16-bit
// channel) unless the value asks for shifting (255/1s becomes 65280). Narrowing drops low bytes.
VIZCORE_API uint32_t convert_dmx_value(const DmxValue& value, int target_bytes);

// GDTF 4x4 matrix, row-major as written in the file: rotation in the upper-left 3x3, translation
// in the last column, metres. Right-handed, Z up. A point transforms as p' = M * p.
struct Matrix4 {
    double m[4][4] = {{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}, {0, 0, 0, 1}};
};

// MVR 4x3 matrix: three basis vectors and an origin, millimetres. Right-handed, Z up.
// A local point (x, y, z) sits at x*u + y*v + z*w + o in the parent's space.
struct Transform {
    double u[3] = {1, 0, 0};
    double v[3] = {0, 1, 0};
    double w[3] = {0, 0, 1};
    double o[3] = {0, 0, 0};
};

// The transform that applies `child` first and then `parent`.
VIZCORE_API Transform compose(const Transform& parent, const Transform& child);

// The transform that undoes `transform`. False, leaving `out` alone, if it flattens space and so
// cannot be undone.
VIZCORE_API bool invert(const Transform& transform, Transform& out);

// A placing's turn as three angles in degrees: about the world's X axis first, then its Y, then
// its Z (the matrix is Rz * Ry * Rx), which is how a console's or a drawing program's "Rot X, Rot
// Y, Rot Z" read. Two sets of angles give any one turn; the one with the least turning is given,
// so that a fixture standing on the floor reads 180 about one axis and not 180 about the two
// others. Angles are between -180 and 180. Scale is not carried: `set_turn_angles` leaves the
// axes one unit long and the origin where it was.
VIZCORE_API void turn_angles(const Transform& transform, double degrees[3]);
VIZCORE_API void set_turn_angles(Transform& transform, const double degrees[3]);

// How a dimmer channel's level becomes light. A file's dimmer runs straight from dark to full;
// a dimmer rack, or a console's profile, often bends that: "square" (square law: half the level
// gives a quarter of the light, as many racks do for incandescent lamps), "inverse-square" (the
// other way: brighter low down), "s-curve" (gentle at both ends). A type in a show can be given one.
enum class DimmerCurve { Linear, Square, InverseSquare, SCurve };
// The light (0 to 1) for a level (0 to 1) under the curve.
VIZCORE_API double dimmer_curve(DimmerCurve curve, double level);
// "linear", "square", "inverse-square", "s-curve", as the types file and the inspector write them.
VIZCORE_API const char* dimmer_curve_name(DimmerCurve curve);
VIZCORE_API bool parse_dimmer_curve(std::string_view name, DimmerCurve& out);

// What a show says of a type's beams where its file says nothing, or says it wrong: how much light
// the whole fixture gives with everything full, how wide its zoom runs (the beam's full angle at the
// zoom channel's lowest value and at its highest) and how wide full frost spreads a beam. 0 (both 0
// for the zoom): as the file has it, and for frost, which no file says, kFrostDegrees.
constexpr double kFrostDegrees = 20.0;
struct BeamSetup {
    double lumens = 0.0;
    double zoom_from = 0.0, zoom_to = 0.0;    // degrees
    double frost_degrees = 0.0;
    bool zooms() const { return zoom_from > 0.0 && zoom_to > 0.0; }
    bool empty() const { return lumens == 0.0 && !zooms() && frost_degrees == 0.0; }
    bool operator==(const BeamSetup& other) const {
        return lumens == other.lumens && zoom_from == other.zoom_from && zoom_to == other.zoom_to && frost_degrees == other.frost_degrees;
    }
    bool operator!=(const BeamSetup& other) const { return !(*this == other); }
};

// How a fixture made of rows of pixels orders them, as its own menu can set it: rows that run
// end to end the other way, and the rows of one kind trading places (a Color STRIKE M's "Pixel
// Invert" and "LED Array Swap"). The console addresses its pixels as always; the fixture shows
// each where the setting puts it. FixtureModel::pixel_rows() says which rows a fixture has: a row
// is named "<kind> <n>" ("Plate 1"), or by its kind alone where the kind has one row ("Pixel").
// A swap names the kind. Capitals do not count.
struct PixelOrder {
    std::vector<std::string> inverted;    // rows
    std::vector<std::string> swapped;     // kinds

    bool empty() const { return inverted.empty() && swapped.empty(); }
    VIZCORE_API bool inverts(std::string_view row) const;
    VIZCORE_API bool swaps(std::string_view kind) const;
    // The same rows and kinds, in whatever order they are listed.
    VIZCORE_API bool operator==(const PixelOrder& other) const;
    bool operator!=(const PixelOrder& other) const { return !(*this == other); }
};
// "Plate 1,Beam 2", as the show's files write a list of rows or kinds; and back, trimmed, without
// empty names or one name twice.
VIZCORE_API std::string pixel_list(const std::vector<std::string>& names);
VIZCORE_API std::vector<std::string> parse_pixel_list(std::string_view text);

// Barn doors on a fixture: four leaves at the front of the lens, set by hand on the rig, as a fresnel's
// or a par's are. GDTF and MVR do not describe them, so they are a setting of the fixture in the show.
// Each leaf: how far in it comes, 0 at the rim of the beam, 0.5 at its centre, 1 at the far rim, as a
// framing blade's position is; and the whole set turned about the beam.
struct BarnDoors {
    double cut[4] = {0.0, 0.0, 0.0, 0.0};    // top, right, bottom, left
    double degrees = 0.0;

    bool empty() const { return cut[0] <= 0.0 && cut[1] <= 0.0 && cut[2] <= 0.0 && cut[3] <= 0.0; }
    bool operator==(const BarnDoors& other) const {
        return cut[0] == other.cut[0] && cut[1] == other.cut[1] && cut[2] == other.cut[2] && cut[3] == other.cut[3] && degrees == other.degrees;
    }
    bool operator!=(const BarnDoors& other) const { return !(*this == other); }
};
// "0.2 0 0.1 0 15": the four leaves, top first, and the turn, as the show's files write them; and back.
// A text that is not five numbers, or a leaf beyond 0 to 1, gives nothing.
VIZCORE_API std::string barn_doors_text(const BarnDoors& doors);
VIZCORE_API bool parse_barn_doors(std::string_view text, BarnDoors& out);

}  // namespace viz
