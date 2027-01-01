// Set pieces that are not in a rig file but added in the application: a stage deck, a drape, a
// length of truss, a plain box, a figure to give the picture its scale. A console's rig file
// often has none of these (it knows fixtures, not scenery), and a rig that hangs in the void over
// a bare floor is hard to read.
//
// A piece is a kind and three measures; its shape is made here, so that whoever draws the stage,
// whoever draws the plot and whoever writes it out agree on it. Where it stands is the caller's
// business: the mesh has its origin in the middle of its footprint, at its foot.
#pragma once

#include <string>
#include <string_view>
#include <vector>

#include "vizcore/follow.h"
#include "vizcore/mesh.h"
#include "vizcore/types.h"

namespace viz {

struct SetPiece {
    // "deck"    a platform: width by depth, its top `height` above its foot
    // "drape"   a cloth: width by height, in folds as `fullness` says, facing along its own Y
    // "truss"   box truss lying along its own X: `width` long, `depth` square (its side), on its bottom chords
    // "box"     anything else that is a box: a monitor wedge, a PA stack, a wall
    // "person"  a figure `height` tall, facing along its own -Y (toward the house when not turned)
    // "circle"  a ring of box truss `width` across its middle line, `depth` its side, lying flat on its bottom chords
    // "corner"  two arms of box truss `width` long, along its own X and Y from a corner block, `depth` their side
    // "triangle" triangle truss lying along its own X: `width` long, `depth` across its bottom chords, apex up
    // "pipe"    a bar lying along its own X: `width` long, `depth` its diameter, its underside at its foot
    // "boom"    an upright pipe `height` tall, `depth` its diameter, on a base plate `width` square
    // "crowd"   an audience standing in a field `width` across and `depth` deep, people about `height` tall, facing +Y
    // "stairs"  a flight of steps `width` wide climbing `height` over `depth` toward its own +Y, about 18 cm a step
    // "rail"    a guard rail along its own X, `width` long and `height` tall: posts, a top and a middle rail, `depth` their diameter
    // "mirror"  a flat mirror: a panel `width` by `height`, its glass toward its own -Y, leaning back by `tilt`
    // "ball"    a mirror ball `width` across, turning `spin` times a minute
    // What a band and a crew bring on (core/src/gear.h; each as big as it usually is unless its measures say otherwise,
    // its front toward the house): "drums", "piano", "keys", "amp", "stack", "mic", "musicstand", "lectern", "wedge",
    // "linearray" and "sub" (as many boxes as fit its height), "mixdesk", "tv", "table", "chair", "stool", "case",
    // "barrier" (units about a metre wide), "cross"
    // "model"   a model file of the application's models folder (GLB, 3DS or OBJ), as big as it is
    std::string kind = "box";
    double width = 1.0;     // metres, along its own X
    double depth = 1.0;     // along its own Y
    double height = 1.0;    // along Z
    float color[3] = {0.5f, 0.5f, 0.5f};    // linear, 0 to 1
    std::string file;      // "model": the file's name in the models folder
    std::string units;     // "model": what its numbers are ("mm", "cm", "m", "in", "ft"), empty as its format has it
    std::string up;        // "model": which of its axes is up ("y", "z"), empty as its format has it
    std::string picture;   // "drape", "box", "deck": a picture (PNG, JPEG, BMP) on the side toward the house; the whole path
    double fullness = 0.0; // "drape": how much more cloth than width there is, 0 hung flat to 1 twice as much: how deep its folds are
    bool legs = false;     // "deck": stands on legs, open underneath, rather than closed to the floor by a skirt
    bool plain = false;    // "crowd": figures of few faces, for a page (never kept with a show)
    std::string finish;    // what light does on it: "matte", "satin", "gloss", "metal", or empty as its kind usually is; not for a model
    double tilt = 0.0;     // "mirror": degrees it leans back from upright: 90 lies on its back looking up, -90 looks down
    std::string pose;      // "person" in clothes: "" or "stand", "speak", "sing", "guitar", "keys", "piano", "drums", "sit", "praise"
    int skin = 0;          // "person": 0 a plain figure all of one colour; 1 (light) to 6 (dark) somebody in clothes, whose top is `color`
    float lower[3] = {0.012f, 0.014f, 0.022f};    // and whose trousers are this
    double stride = -1.0;  // "person" in clothes who stands, speaks, sings or plays: 0 to 1 through two steps of a walk; below 0 standing still (never kept with a show)
    double spin = 0.0;     // "ball": turns a minute about the vertical, anticlockwise seen from above
};

// A flat mirror's glass, in the piece's own coordinates (metres): its middle, the way it looks, and
// the two directions across it with how far it reaches each way. The panel is turned about its
// middle by its tilt and stands on its lowest edge, as every piece stands on its foot.
struct MirrorFace {
    double middle[3] = {0, 0, 0};
    double normal[3] = {0, -1, 0};
    double across[3] = {1, 0, 0};
    double up[3] = {0, 0, 1};
    double half_width = 0.5;
    double half_height = 0.5;
};
VIZCORE_API MirrorFace mirror_face(const SetPiece& piece);

// A mirror ball's glass tiles as they stand before it turns: where each looks (its middle is that
// times the radius, from the ball's middle, which is one radius above its foot), and its size.
struct MirrorTile {
    double normal[3] = {0, 0, 1};
    double width = 0.0;     // metres, along the row it is in
    double height = 0.0;
};
VIZCORE_API std::vector<MirrorTile> mirror_tiles(const SetPiece& piece);
VIZCORE_API double mirror_ball_radius(const SetPiece& piece);    // metres

// Whether that is a pose somebody can be in.
VIZCORE_API bool is_piece_pose(std::string_view pose);

// How far a person that tall walks in two steps, a whole stride: a figure whose `stride` goes with the distance walked has its feet stand still on the floor.
VIZCORE_API double stride_length(double height);

// Whether that is a kind there is a shape for.
VIZCORE_API bool is_piece_kind(std::string_view kind);

// A piece of that kind as it is when nothing more is said: a usual size and colour.
VIZCORE_API SetPiece default_piece(std::string_view kind);

// The piece's shape: metres, Z up, the origin in the middle of its footprint at its foot, one
// material of its colour. Measures are held to sensible bounds (a millimetre to a hundred metres),
// and a kind that is not known is drawn as a box. A model has no shape of its own here: see
// placed_piece_mesh.
VIZCORE_API Mesh piece_mesh(const SetPiece& piece);

// The shape with its picture on it, where it has one: piece_mesh, and the picture's file read and
// laid on the side toward the house (its own -Y) as a material of its own. Without a readable
// picture, the same as piece_mesh.
VIZCORE_API Mesh dressed_piece_mesh(const SetPiece& piece);

// The box the piece fills, as its mesh has it: for a plot.
VIZCORE_API void piece_bounds(const SetPiece& piece, double low[3], double high[3]);

// A set piece as a show keeps it. The application writes a show's pieces beside it as
// "<show>.pieces.json"; the visualizer, the plot and the export read them from there:
//
//   {"pieces": [{"id": "piece-1", "kind": "truss", "name": "Truss 1", "colour": [0.45, 0.45, 0.45],
//                "width": 12000, "depth": 290, "height": 290, "x": 0, "y": 0, "z": 6000, "turn": 0},
//               {"id": "piece-2", "kind": "person", "name": "Singer", "tracker": 12, "follow_height": false},
//               {"id": "piece-3", "kind": "person", "name": "Dancer",
//                "walk": {"points": [[2000, 0], [2000, -1500]], "speed": 1200, "rest": 1, "round": false}}]}
//
// Measures and places in millimetres, MVR's coordinates; turn in degrees about the vertical,
// anticlockwise seen from above. One that does not stand upright also has "rx" and "ry", degrees
// about the stage's X and then its Y before it is turned: the three angles of turn_angles (types.h),
// as the fixtures have them.
struct PlacedPiece {
    std::string id;
    std::string name;
    SetPiece piece;        // its measures in metres, as piece_mesh wants them
    Transform world;       // where it stands, in the rig file's terms (millimetres)
    std::string model_path;    // a model's file, once resolve_models has found it
    int tracker = 0;           // a PosiStageNet tracker it follows while watched ("tracker"), 0 for none
    bool follow_height = false;    // and its height too ("follow_height"); otherwise it keeps its own z
    WalkPath walk;                 // the path it walks while watched, from its own place ("walk"); no points: it stands. Millimetres and seconds
};

// Entries that are not usable (no id, an id seen before, a kind there is no shape for, measures
// out of bounds) are left out; an unreadable file gives none.
VIZCORE_API std::vector<PlacedPiece> parse_pieces(std::string_view json);
// A walk as it can be used: up to fifty points on the stage, at up to 10 m/s, resting up to an hour at each.
VIZCORE_API bool usable_walk(const WalkPath& walk);
// "rig.mvr" -> "rig.pieces.json", in the same folder.
VIZCORE_API std::string pieces_path(std::string_view mvr_path);
// A place and a rotation as a placing: `turn_degrees` about the vertical, after `rx` and `ry` (see above).
VIZCORE_API Transform piece_place(double x, double y, double z, double turn_degrees, double rx = 0.0, double ry = 0.0);

// Where the model pieces' files are: `models_dir`/<file>. The folder the application keeps its
// models in sits beside its fixture library: models_folder("<library>/fixtures") is "<library>/models".
VIZCORE_API void resolve_models(std::vector<PlacedPiece>& pieces, const std::string& models_dir);
VIZCORE_API std::string models_folder(const std::string& fixture_library);
// The piece's shape, in its own coordinates: a model's file as it is read (load_model_file; empty
// if it cannot be read), or the shape made for its kind.
VIZCORE_API Mesh placed_piece_mesh(const PlacedPiece& placed);

}  // namespace viz
