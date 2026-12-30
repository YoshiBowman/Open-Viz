// What a laser draws: a pattern of lines and standing beams, from what its channels say.
//
// GDTF describes a laser projector (its power, how far it scans) but not its pictures: those come
// from a laser controller, over links that are not open. A show laser driven by DMX has patterns
// built in, and those can be drawn: a single beam, a fan of beams, a sheet of light, a cone. The
// pattern is chosen as a gobo is, by the slot of the fixture's gobo wheel 1, and told by the
// slot's name; a laser whose wheel says nothing known here stands still as a single beam.
#pragma once

#include <string_view>
#include <vector>

#include "vizcore/fixture_state.h"

namespace viz {

enum class LaserPattern { Beam, Fan, Sheet, Circle, Square, Triangle, Star, Cross, Wave, Spiral, Grid, Rain };
constexpr int kLaserPatterns = 12;

VIZCORE_API const char* to_string(LaserPattern pattern);
// The pattern a wheel slot's name speaks of ("Circle", "Tunnel 2", "liquid sky"), or Beam.
VIZCORE_API LaserPattern laser_pattern(std::string_view name);

// What is drawn at one moment. Angles are degrees off the laser's axis, x to its own right (+X) and y
// toward its own +Y.
struct LaserLook {
    LaserPattern pattern = LaserPattern::Beam;
    double half_x = 30.0;       // how far the pattern reaches from its middle, before it is turned
    double half_y = 30.0;
    double x = 0.0;             // where its middle is
    double y = 0.0;
    double degrees = 0.0;       // how far it is turned
    int beams = 0;              // drawn as this many single beams; 0 drawn through
    double phase = 0.0;         // how far a moving pattern (Wave, Rain) has moved, in cycles
    bool rainbow = false;
    double rainbow_phase = 0.0;
    double draw = 1.0;
    ColorRGB color;
};

// The look a laser's channels ask for, as FixtureModel::resolve() left them. What moves by itself has
// got as far as the caller has counted: degrees turned, cycles of the pattern, cycles of the rainbow.
VIZCORE_API LaserLook laser_look(const BeamState& beam, const LaserProperties& laser, double turned, double phase, double rainbow_phase);

// A stroke of the pattern: a line the beam runs along so fast that it is seen as one, or a beam
// standing in one place. `share` is its share of the laser's light: the strokes' add up to one.
struct LaserStroke {
    bool dot = false;           // standing at (x0, y0)
    double x0 = 0.0, y0 = 0.0;  // degrees off the axis
    double x1 = 0.0, y1 = 0.0;
    double share = 0.0;
    ColorRGB color;             // linear, as LaserLook::color; a line of changing colour is several strokes
};
// Lines are cut into strokes of at most `step` degrees.
VIZCORE_API std::vector<LaserStroke> laser_strokes(const LaserLook& look, double step = 3.0);

// The colour of light of one wavelength (nanometres), linear sRGB with the largest component at 1.
VIZCORE_API ColorRGB wavelength_rgb(double nanometres);

}  // namespace viz
