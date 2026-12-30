#pragma once

#include "CoreMinimal.h"

class ACameraActor;
class UWorld;

/** A bare stage for benchmarks and checks: floor, haze, fixed exposure and a camera. */
namespace LvStage
{
	/**
	 * `ExposureCompensation` is in stops. Fixtures built from GDTF data are photometric (a
	 * 46,500 lumen profile really is that bright), so they need about -8; the engine's stock
	 * fixtures use small arbitrary units and need 0.
	 *
	 * Also reads -LvBeamRes=<25..100> from the command line: the resolution beams in haze are
	 * drawn at, as a percentage of the picture's (default 100).
	 */
	LVFIXTURES_API ACameraActor* Build(UWorld& World, float ExposureCompensation);

	/** Sets the exposure compensation of a stage that Build made, in stops. */
	LVFIXTURES_API void SetExposure(UWorld& World, float ExposureCompensation);

	/**
	 * The floor of a stage that Build made: its colour as a share of the light it gives back (0
	 * black, 1 white; 0.14 unless set) and how rough it is (0 a mirror, 1 matte; 0.8 unless set).
	 * A smooth floor shows what is lit and the lenses in it, as a glossy stage floor does.
	 */
	LVFIXTURES_API void SetFloor(UWorld& World, float Shade, float Roughness);

	/** Whether a floor this rough and this wet shows beams in haze (ALvFixtureActor::SetFloorImages). */
	LVFIXTURES_API bool MirrorsBeams(float Roughness, float Wet);

	/**
	 * Water on the floor, the scenery and the fixtures: 0 dry, a film from there on (darker and
	 * smoother), from about a third puddles where water can stand, 1 nearly all under water. `bRain`:
	 * drops fall into the puddles and draw rings (the falling rain itself is not drawn).
	 */
	LVFIXTURES_API void SetWeather(UWorld& World, float Wet, bool bRain);

	/**
	 * How bright parts of the picture glow into what is around them (the engine's bloom: 0 none,
	 * 0.675 its own default), and whether what moves fast is blurred along its path. Without
	 * `bLens`, nothing a camera's lens adds: no darkening toward the corners and no flares, which
	 * would show as seams where views taken one beside the other are joined.
	 */
	LVFIXTURES_API void SetLook(UWorld& World, float Bloom, bool bMotionBlur, bool bLens = true);

	/**
	 * For a camera far back from the stage (the orthographic views): the haze begins `Near`
	 * centimetres from the camera, not at it, and the volumetric haze and the engine's global
	 * illumination (Lumen) reach as far as `Far`. Near and Far 0 put the engine's own back.
	 */
	LVFIXTURES_API void SetViewRange(UWorld& World, float Near, float Far);

	/** Points the camera and makes it the player's view; hides the default pawn. */
	LVFIXTURES_API void Aim(UWorld& World, ACameraActor* Camera, const FVector& Location, const FVector& Target);
}
