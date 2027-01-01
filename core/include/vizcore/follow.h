// A camera that keeps a performer in its picture, as an operator would: whom it follows, how close, how
// eagerly; and how it gets from where it points to where it should. And performers who walk a path of
// their own, for a show without a tracking system.
//
// Lengths are in whatever unit the caller has, the same throughout, unless said otherwise.
#pragma once

#include <array>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "vizcore/types.h"

namespace viz {

enum class Shot {
    Lens,     // through the lens the camera has: it only turns
    Head,     // head and shoulders
    Waist,    // from the waist up
    Full,     // from head to foot
    Wide,     // the performer and the stage about them
};
enum class Pace {
    Tight,     // stays with the performer
    Smooth,    // a moment behind when they start or stop
    Loose,     // lets them move about in the middle of the picture, and goes after them when they leave it
};

struct Follow {
    std::string who;             // a set piece's id
    Shot shot = Shot::Waist;
    Pace pace = Pace::Smooth;
    bool along = false;          // the camera travels with them, as far away as it was, rather than turning where it stands
};

// "piece-3:waist:smooth:stay" (or ":along"; what is left out is as above), and the other way.
VIZCORE_API std::optional<Follow> parse_follow(std::string_view text);
VIZCORE_API std::string follow_text(const Follow& follow);

// What the camera frames of a performer who stands at `foot` and is `height` tall: the place it aims at,
// and how high its picture is there, from its lower edge to its upper (0: as its lens has it).
struct Framing {
    std::array<double, 3> aim{};
    double high = 0.0;
};
VIZCORE_API Framing framing_of(Shot shot, const std::array<double, 3>& foot, double height);
// The horizontal angle a lens needs for that from a distance, in degrees, for a picture `aspect` times as
// wide as high; between 1 and 100.
VIZCORE_API double lens_for(double high, double distance, double aspect);

// An operator's hand. `step` moves it on by `seconds` toward `wanted`; `free` is how far from the middle
// of the picture the performer may be before a loose one stirs. The first step puts it there at once. It goes along with
// somebody who walks steadily, without lagging behind, and takes a moment when they start, turn or stop.
class VIZCORE_API Hand {
public:
    explicit Hand(double metre = 100.0) : metre_(metre) {}    // how long a metre is in the caller's lengths
    std::array<double, 3> step(const std::array<double, 3>& wanted, double seconds, Pace pace, double free = 0.0);
    void reset() { set_ = false; }

private:
    double metre_;
    bool set_ = false;
    std::array<double, 3> at_{}, speed_{};       // of the hand
    std::array<double, 3> last_{}, walks_{};     // where the performer was, and how fast they go, smoothed
};

// A performer's walk: from their own place to each point in turn and back the same way, or round to the
// start again; a rest at every point.
struct WalkPath {
    std::vector<std::array<double, 2>> points;    // after their own place
    double speed = 1000.0;                        // a second
    double rest = 1.0;                            // seconds at each point, their own place too
    bool round = false;                           // after the last point straight to the start, rather than back the way they came
};
struct WalkPlace {
    std::array<double, 2> at{};
    std::optional<double> heading;    // degrees, the way they walk or have walked last: 0 along +X, anticlockwise; none before the first step
};
VIZCORE_API WalkPlace walk_at(const std::array<double, 2>& home, const WalkPath& walk, double seconds);
// How long until they are back where they began and set out again; 0 for no walk.
VIZCORE_API double walk_length(const std::array<double, 2>& home, const WalkPath& walk);

}  // namespace viz
