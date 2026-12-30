#pragma once

#include <array>
#include <vector>

#include "vizcore/types.h"

namespace viz {

// A camera's way from view to view: the visualizer flies it live and in videos alike.

struct CameraKey {
    double seconds = 0.0;
    std::array<double, 3> place{};    // in whatever unit the caller has
    std::array<double, 3> turn{};     // pitch, yaw, roll in degrees
};

// How fast the camera goes at a view, by the second.
struct CameraSpeed {
    std::array<double, 3> place{};
    std::array<double, 3> turn{};
};

// The speed at `here` between the views before and after it: none if the camera rests there, that is if
// either of them is the same view; otherwise the way it is going, so that it flies through in a curve.
VIZCORE_API CameraSpeed speed_through(const CameraKey& before, const CameraKey& here, const CameraKey& after);

// Where the camera is between `from` and `to`, leaving the one and reaching the other at the given speeds.
// Without any it eases out of the one and into the other. A turn goes the shorter way round.
VIZCORE_API CameraKey between(const CameraKey& from, const CameraSpeed& leaving, const CameraKey& to, const CameraSpeed& reaching, double seconds);

// The speed at that moment of the same way.
VIZCORE_API CameraSpeed speed_between(const CameraKey& from, const CameraSpeed& leaving, const CameraKey& to, const CameraSpeed& reaching, double seconds);

// Where the camera is on a whole path, its keys in the order of their times. It stands at the first until
// its time and at the last from its time on; a view named twice is held between the two.
VIZCORE_API CameraKey along_path(const std::vector<CameraKey>& keys, double seconds);

}    // namespace viz
