// What a person asks of a fixture ("half, red, pointed there"), turned into the DMX of its mode: how
// a look is built without a console.
#pragma once

#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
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

// A ready-made effect: something a fixture goes round and round in, starting from a look it has.
struct Round {
    enum class Kind {
        Circle, Eight, Across, UpDown, Ballyhoo,    // where it points; `size`: how far to each side, degrees
        Rainbow, Color,                             // round all hues, `size` their strength (0-1); to `color` and back, `size` of the way
        Pulse, Chase, Sparkle,                      // its light; `size`: how far down it goes, 0-1
        Zoom,                                       // narrower and wider, by `size` (0-1) of what its zoom can do
    };
    Kind kind = Kind::Circle;
    double size = 0.0;
    std::array<double, 3> color = {1, 1, 1};    // linear
    bool mirrored = false;                      // sideways the other way: for the fixtures on one half of the stage
};
VIZCORE_API std::optional<Round::Kind> round_named(std::string_view name);    // "circle", "eight", "across", "updown", "ballyhoo", "rainbow", "color", "pulse", "chase", "sparkle", "zoom"

// One channel of a fixture through one round: its level at moments that divide the round evenly, the first at its beginning.
struct RoundTrack {
    std::vector<int> offsets;         // its slots, from 1, most significant first
    int geometry = -1;                // the part it belongs to (an index into model.geometry()): each pixel of a bar has its own
    bool runs = true;                 // between two moments the level runs; false: it jumps (a colour wheel)
    std::vector<uint32_t> values;
};

// What a round takes of a fixture that stands as `frame` has it; nothing for one that has nothing to do it with.
// `turned` is how the fixture hangs on the stage (its rotation only counts): "across" is toward stage left and "up" is up
// for every fixture, however each hangs, so that a row of them moves alike.
VIZCORE_API std::vector<RoundTrack> round_of(const FixtureModel& model, const std::vector<uint8_t>& frame, const Round& round, const LookOptions& options, const Matrix4& turned);

}  // namespace viz
