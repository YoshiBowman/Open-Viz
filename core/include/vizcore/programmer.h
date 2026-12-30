// What a person asks of a fixture ("half, red, pointed there"), turned into the DMX of its mode: how
// a look is built without a console.
#pragma once

#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

#include "vizcore/fixture_state.h"
#include "vizcore/stage.h"

namespace viz {

// What is wanted; only what is given is changed.
struct Wish {
    std::optional<double> dimmer;                   // 0 to 1
    std::optional<std::array<double, 3>> color;     // linear red, green and blue; only their proportions count
    std::optional<double> zoom;                     // the beam's whole angle, degrees
    std::optional<std::array<double, 3>> aim;       // a place to point at, metres in the fixture's own coordinates
    std::optional<double> pan, tilt;                // degrees, as the file counts them
    std::optional<int> gobo;                        // a slot of the first gobo wheel, from 1 (the first is open in nearly every file)
    std::optional<double> gobo_degrees;            // how far that gobo is turned in its place, where it can be
    std::optional<int> prism;                       // 0: none in the beam; 1: its first prism, 2 the next, by the levels of its channel
    std::optional<double> frost, iris;              // 0 none to 1 full; 1 open to 0 closed as far as it goes
};

// What of a wish the fixture could do nothing about: "dimmer", "color", "zoom", "aim", "pan", "tilt", "gobo", "goboturn", "prism", "frost", "iris".
using CannotDo = std::vector<std::string>;

// Writes a wish into a fixture's own slots (`frame`: break 1 from its first slot, as long as its
// footprint; a shorter one is filled up with the mode's defaults). A dimmer that is brought up opens
// the shutter too. Colour goes to whatever the fixture mixes with: emitters, colour flags, or the
// nearest colour of its wheel. `options` are the show's corrections, so that it ends up pointing
// where it is to be seen pointing.
VIZCORE_API CannotDo grant(const FixtureModel& model, std::vector<uint8_t>& frame, const Wish& wish, const LookOptions& options);

}  // namespace viz
