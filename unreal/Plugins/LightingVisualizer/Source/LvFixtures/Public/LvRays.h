#pragma once

#include "CoreMinimal.h"

class UInstancedStaticMeshComponent;

/** A thin beam in the haze: a mirror ball's, a laser's. Centimetres, in the world. */
struct FLvRay
{
	FVector Apex = FVector::ZeroVector;     // where it would come to a point, behind where it leaves
	FVector Way = FVector::XAxisVector;
	double Near = 0.0;                      // from the apex to where it leaves
	double Length = 0.0;                    // from the apex to where it ends
	double Tan = 0.002;                     // of half the angle it opens by
	double Candela = 0.0;
	FLinearColor Color = FLinearColor::White;
	float Haze = 0.0f;
	bool bOnward = false;                   // a laser's: far brighter from in front than from the side, as haze scatters light onward
};

/**
 * Many thin beams drawn as instances of one component (M_LvMirrorRay, tools/build_materials.py), each a
 * cone of its own with the light worked out as for a fixture's beam. Cheap enough for some thousand.
 */
class FLvRays
{
public:
	/** Draws these and no others, the brightest `Most` of them where there are more. Gives how many. */
	int32 Draw(AActor* Holder, TArray<FLvRay>& Rays, int32 Most);

private:
	TWeakObjectPtr<UInstancedStaticMeshComponent> Component;
	bool bTried = false;
};
