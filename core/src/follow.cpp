#include "vizcore/follow.h"

#include <algorithm>
#include <cmath>
#include <utility>

namespace viz {

namespace {

constexpr double kDegrees = 57.29577951308232;

constexpr std::pair<std::string_view, Shot> kShots[] = {{"lens", Shot::Lens}, {"head", Shot::Head}, {"waist", Shot::Waist}, {"full", Shot::Full}, {"wide", Shot::Wide}};
constexpr std::pair<std::string_view, Pace> kPaces[] = {{"tight", Pace::Tight}, {"smooth", Pace::Smooth}, {"loose", Pace::Loose}};

double length_between(const std::array<double, 2>& a, const std::array<double, 2>& b) { return std::hypot(b[0] - a[0], b[1] - a[1]); }

// Every leg of the walk, from the first step to being home again.
std::vector<std::pair<std::array<double, 2>, std::array<double, 2>>> legs_of(const std::array<double, 2>& home, const WalkPath& walk) {
    std::vector<std::array<double, 2>> places = {home};
    for (const auto& point : walk.points) {
        if (length_between(places.back(), point) > 1e-6) places.push_back(point);
    }
    if (places.size() > 1) {
        if (walk.round) {
            if (length_between(places.back(), home) > 1e-6) places.push_back(home);
        } else {
            for (size_t k = places.size() - 1; k-- > 0;) places.push_back(places[k]);
        }
    }
    std::vector<std::pair<std::array<double, 2>, std::array<double, 2>>> legs;
    for (size_t k = 0; k + 1 < places.size(); ++k) legs.emplace_back(places[k], places[k + 1]);
    return legs;
}

}  // namespace

std::optional<Follow> parse_follow(std::string_view text) {
    std::vector<std::string_view> parts;
    for (size_t start = 0; start <= text.size();) {
        const size_t end = std::min(text.find(':', start), text.size());
        parts.push_back(text.substr(start, end - start));
        start = end + 1;
    }
    if (parts.empty() || parts[0].empty() || parts.size() > 4) return std::nullopt;
    Follow out;
    out.who = std::string(parts[0]);
    if (parts.size() > 1) {
        const auto* found = std::find_if(std::begin(kShots), std::end(kShots), [&](const auto& one) { return one.first == parts[1]; });
        if (found == std::end(kShots)) return std::nullopt;
        out.shot = found->second;
    }
    if (parts.size() > 2) {
        const auto* found = std::find_if(std::begin(kPaces), std::end(kPaces), [&](const auto& one) { return one.first == parts[2]; });
        if (found == std::end(kPaces)) return std::nullopt;
        out.pace = found->second;
    }
    if (parts.size() > 3) {
        if (parts[3] != "stay" && parts[3] != "along") return std::nullopt;
        out.along = parts[3] == "along";
    }
    return out;
}

std::string follow_text(const Follow& follow) {
    std::string out = follow.who;
    for (const auto& [name, shot] : kShots) {
        if (shot == follow.shot) out += ":" + std::string(name);
    }
    for (const auto& [name, pace] : kPaces) {
        if (pace == follow.pace) out += ":" + std::string(name);
    }
    return out + (follow.along ? ":along" : ":stay");
}

Framing framing_of(Shot shot, const std::array<double, 3>& foot, double height) {
    // Where the middle of the picture lies on them, and how high the picture is, both as shares of their height.
    double middle = 0.72, high = 0.0;
    switch (shot) {
        case Shot::Lens: break;
        case Shot::Head: middle = 0.885; high = 0.36; break;     // from the chest to a hand's breadth over the head
        case Shot::Waist: middle = 0.77; high = 0.64; break;     // from the hips up
        case Shot::Full: middle = 0.51; high = 1.22; break;
        case Shot::Wide: middle = 0.75; high = 3.0; break;
    }
    return {{foot[0], foot[1], foot[2] + height * middle}, height * high};
}

double lens_for(double high, double distance, double aspect) {
    return std::min(100.0, std::max(1.0, 2.0 * std::atan(high * aspect / 2.0 / std::max(distance, 1e-3)) * kDegrees));
}

std::array<double, 3> Hand::step(const std::array<double, 3>& wanted, double seconds, Pace pace, double free) {
    if (!set_ || !(seconds < 5.0)) {    // the first time, or after a long while: a cut, not a move
        set_ = true;
        at_ = last_ = wanted;
        speed_ = walks_ = {};
        return at_;
    }
    if (!(seconds > 0.0)) return at_;
    // How fast they go, evened out over a moment: a tracking system's places tremble.
    const double even = 1.0 - std::exp(-seconds / 0.12);
    double went = 0.0;
    for (size_t k = 0; k < 3; ++k) went += (wanted[k] - last_[k]) * (wanted[k] - last_[k]);
    const bool put = std::sqrt(went) / seconds > 12.0 * metre_;    // nobody runs like that: they were put there
    for (size_t k = 0; k < 3; ++k) walks_[k] += ((put ? 0.0 : (wanted[k] - last_[k]) / seconds) - walks_[k]) * even;
    last_ = wanted;
    // A loose hand only goes after what is further off than `free`, up to there.
    std::array<double, 3> to = wanted, goes = walks_;
    if (pace == Pace::Loose && free > 0.0) {
        double away = 0.0;
        for (size_t k = 0; k < 3; ++k) away += (wanted[k] - at_[k]) * (wanted[k] - at_[k]);
        away = std::sqrt(away);
        const double share = away > free ? (away - free) / away : 0.0;
        for (size_t k = 0; k < 3; ++k) {
            to[k] = at_[k] + (wanted[k] - at_[k]) * share;
            if (share <= 0.0) goes[k] = 0.0;
        }
    }
    // A critically damped spring to where they are, seen from somebody who walks along with them: it neither
    // overshoots by itself nor lags behind a steady walk. Worked out exactly, so that it is the same at any frame rate.
    const double stiff = pace == Pace::Tight ? 14.0 : pace == Pace::Smooth ? 4.5 : 2.2, fade = std::exp(-stiff * seconds);
    for (size_t k = 0; k < 3; ++k) {
        const double off = at_[k] - (to[k] - goes[k] * seconds), drift = speed_[k] - goes[k], both = drift + stiff * off;
        at_[k] = to[k] + (off + both * seconds) * fade;
        speed_[k] = goes[k] + (drift - stiff * both * seconds) * fade;
    }
    return at_;
}

double walk_length(const std::array<double, 2>& home, const WalkPath& walk) {
    double all = 0.0;
    for (const auto& [from, to] : legs_of(home, walk)) all += std::max(walk.rest, 0.0) + length_between(from, to) / std::max(walk.speed, 1e-6);
    return all;
}

WalkPlace walk_at(const std::array<double, 2>& home, const WalkPath& walk, double seconds) {
    const auto legs = legs_of(home, walk);
    WalkPlace out;
    out.at = home;
    const double all = walk_length(home, walk);
    if (legs.empty() || !(all > 0.0)) return out;
    const auto way = [](const std::pair<std::array<double, 2>, std::array<double, 2>>& leg) { return std::atan2(leg.second[1] - leg.first[1], leg.second[0] - leg.first[0]) * kDegrees; };
    if (seconds >= all) out.heading = way(legs.back());    // it has been round
    double left = std::fmod(std::max(seconds, 0.0), all);
    for (const auto& leg : legs) {
        const double rest = std::max(walk.rest, 0.0), takes = length_between(leg.first, leg.second) / std::max(walk.speed, 1e-6);
        out.at = leg.first;
        if (left <= rest) return out;    // stands, looking the way it came
        left -= rest;
        out.heading = way(leg);
        if (left < takes) {
            for (size_t k = 0; k < 2; ++k) out.at[k] = leg.first[k] + (leg.second[k] - leg.first[k]) * (left / takes);
            return out;
        }
        left -= takes;
    }
    out.at = home;
    return out;
}

}  // namespace viz
