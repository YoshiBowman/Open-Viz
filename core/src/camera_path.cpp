#include "vizcore/camera_path.h"

#include <algorithm>
#include <cmath>
#include <cstddef>

namespace viz {

namespace {

// `to`, a turn in degrees, as the one nearest to `from` that looks the same way.
double nearest(double from, double to) { return from + std::remainder(to - from, 360.0); }

bool same_view(const CameraKey& a, const CameraKey& b) {
    for (size_t k = 0; k < 3; ++k) {
        if (std::fabs(a.place[k] - b.place[k]) > 1e-6 || std::fabs(nearest(a.turn[k], b.turn[k]) - a.turn[k]) > 1e-6) return false;
    }
    return true;
}

// A cubic from a to b over `span` seconds with the speeds va and vb at its ends, at the share s of it.
double curve(double a, double va, double b, double vb, double span, double s) {
    const double s2 = s * s, s3 = s2 * s;
    return (2.0 * s3 - 3.0 * s2 + 1.0) * a + (s3 - 2.0 * s2 + s) * span * va + (3.0 * s2 - 2.0 * s3) * b + (s3 - s2) * span * vb;
}

double curve_speed(double a, double va, double b, double vb, double span, double s) {
    const double s2 = s * s;
    return (6.0 * s2 - 6.0 * s) / span * (a - b) + (3.0 * s2 - 4.0 * s + 1.0) * va + (3.0 * s2 - 2.0 * s) * vb;
}

double share(const CameraKey& from, const CameraKey& to, double seconds) {
    const double span = to.seconds - from.seconds;
    return span > 0.0 ? std::min(std::max((seconds - from.seconds) / span, 0.0), 1.0) : 1.0;
}

}    // namespace

CameraSpeed speed_through(const CameraKey& before, const CameraKey& here, const CameraKey& after) {
    CameraSpeed speed;
    const double in = here.seconds - before.seconds, out = after.seconds - here.seconds;
    if (in <= 1e-9 || out <= 1e-9 || same_view(before, here) || same_view(here, after)) return speed;
    // The slopes to either side, the shorter stretch's counting for more: of a parabola through the three.
    const auto slope = [&](double a, double b, double c) { return ((b - a) / in * out + (c - b) / out * in) / (in + out); };
    for (size_t k = 0; k < 3; ++k) {
        speed.place[k] = slope(before.place[k], here.place[k], after.place[k]);
        speed.turn[k] = slope(nearest(here.turn[k], before.turn[k]), here.turn[k], nearest(here.turn[k], after.turn[k]));
    }
    return speed;
}

CameraKey between(const CameraKey& from, const CameraSpeed& leaving, const CameraKey& to, const CameraSpeed& reaching, double seconds) {
    const double span = to.seconds - from.seconds, s = share(from, to, seconds);
    CameraKey at;
    at.seconds = seconds;
    for (size_t k = 0; k < 3; ++k) {
        at.place[k] = curve(from.place[k], leaving.place[k], to.place[k], reaching.place[k], span, s);
        at.turn[k] = curve(from.turn[k], leaving.turn[k], nearest(from.turn[k], to.turn[k]), reaching.turn[k], span, s);
    }
    return at;
}

CameraSpeed speed_between(const CameraKey& from, const CameraSpeed& leaving, const CameraKey& to, const CameraSpeed& reaching, double seconds) {
    const double span = to.seconds - from.seconds, s = share(from, to, seconds);
    CameraSpeed speed;
    if (span <= 0.0) return speed;
    for (size_t k = 0; k < 3; ++k) {
        speed.place[k] = curve_speed(from.place[k], leaving.place[k], to.place[k], reaching.place[k], span, s);
        speed.turn[k] = curve_speed(from.turn[k], leaving.turn[k], nearest(from.turn[k], to.turn[k]), reaching.turn[k], span, s);
    }
    return speed;
}

CameraKey along_path(const std::vector<CameraKey>& given, double seconds) {
    // A view named twice at one time is there once: a path is written with where it leaves and where it arrives.
    std::vector<CameraKey> keys;
    for (const CameraKey& key : given) {
        if (keys.empty() || key.seconds > keys.back().seconds + 1e-3 || !same_view(keys.back(), key)) keys.push_back(key);
    }
    if (keys.empty()) return {};
    size_t next = 0;
    while (next < keys.size() && keys[next].seconds <= seconds) ++next;
    if (next == 0 || next == keys.size()) {
        CameraKey at = next == 0 ? keys.front() : keys.back();
        at.seconds = seconds;
        return at;
    }
    const CameraKey &from = keys[next - 1], &to = keys[next];
    const CameraSpeed leaving = next >= 2 ? speed_through(keys[next - 2], from, to) : CameraSpeed{};
    const CameraSpeed reaching = next + 1 < keys.size() ? speed_through(from, to, keys[next + 1]) : CameraSpeed{};
    return between(from, leaving, to, reaching, seconds);
}

}    // namespace viz
