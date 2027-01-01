// A drawing of scenery as somebody at a drawing board makes it: the edges that can be seen from one
// side, and none of those that something nearer hides, over a light tone for each face.
//
// The view is parallel, as a plan and an elevation are. What hides what is found in a picture of
// depths, so a line is right to about a pixel of it: give `pixel` a tenth of a millimetre on paper.
#pragma once

#include <cstdint>
#include <vector>

#include "vizcore/mesh.h"
#include "vizcore/types.h"

namespace viz {

struct DrawnThing {
    const Mesh* mesh = nullptr;    // metres, its own coordinates
    Transform at;                  // millimetres, into the stage's
    float tone = 0.95f;            // of its faces seen square on, 0 black to 1 paper
    bool glass = false;            // hides nothing and has no tone: a roof over the whole stage, seen from above
};

// Unit vectors, square to each other; the edges of the drawing in millimetres along `across` and `up`.
struct DrawnView {
    double across[3] = {1, 0, 0}, up[3] = {0, 1, 0};
    double toward[3] = {0, 0, 1};    // to whoever looks
    double left = 0, bottom = 0, right = 0, top = 0;
    double pixel = 5.0;              // millimetres of stage for a pixel of the depths
};

struct Drawing {
    // The tones, two pixels of the depths to one of theirs, rows from the top; 255 where nothing is.
    int width = 0, height = 0;
    std::vector<uint8_t> tones;
    // For each thing its lines that can be seen: x1, y1, x2, y2 along `across` and `up`, millimetres.
    std::vector<std::vector<float>> lines;
};

// Nothing (no width, no lines) where the view has no size or would take more than 64 million pixels.
VIZCORE_API Drawing draw_view(const std::vector<DrawnThing>& things, const DrawnView& view);

}  // namespace viz
