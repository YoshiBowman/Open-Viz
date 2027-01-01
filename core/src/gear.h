// The shapes of what a band, a speaker and a crew bring on: drums, a piano, amplifiers, a lectern,
// a hung loudspeaker array; and of people in clothes, standing, singing, playing or sitting.
// Inside the core: vizcore/pieces.h is how the rest of the program asks for them.
#pragma once

#include <string_view>

#include "vizcore/pieces.h"

namespace viz {
namespace gear {

bool is_kind(std::string_view kind);
// Its usual measures and colour; false for a kind that is none of these.
bool usual(std::string_view kind, SetPiece& piece);
// The piece's shape with its materials, bounds included.
Mesh shape(const SetPiece& piece);
// A person in clothes, in a pose (is_pose), `piece.height` tall.
Mesh dressed_person(const SetPiece& piece);
bool is_pose(std::string_view pose);
constexpr double kStep = 0.15;    // how far before and behind the hips a walking foot comes down, in heights

}  // namespace gear
}  // namespace viz
