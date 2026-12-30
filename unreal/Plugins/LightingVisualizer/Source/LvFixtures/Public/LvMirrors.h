#pragma once

#include "CoreMinimal.h"
#include "LvRays.h"
#include "Subsystems/WorldSubsystem.h"
#include "LvMirrors.generated.h"

class ALvFixtureActor;
class ALvSceneryActor;
class UMaterialInstanceDynamic;
class UPointLightComponent;
class USpotLightComponent;
class UStaticMeshComponent;
class UTexture2D;
struct FLvLitBeam;

namespace viz { struct SetPiece; }

/** What a mirror or a mirror ball throws beams back with, in the set piece's own frame and in centimetres (vizcore/pieces.h). */
struct FLvMirror
{
	bool bBall = false;

	// A flat mirror's glass.
	FVector Middle = FVector::ZeroVector;    // a ball's too
	FVector Normal = FVector::ZeroVector;
	FVector Across = FVector::ZeroVector;
	FVector Up = FVector::ZeroVector;
	double HalfWidth = 0.0;
	double HalfHeight = 0.0;

	// A ball: how large, how fast it turns (degrees a second, as Unreal counts yaw) and how far it has turned.
	double Radius = 0.0;
	double Spin = 0.0;
	double Turned = 0.0;
	TArray<FVector> Tiles;      // where each of its tiles looks, before it turns
	TArray<double> Areas;       // and how large each is, in square centimetres

	TWeakObjectPtr<UStaticMeshComponent> Mesh;
};

/**
 * Beams thrown back by the mirrors and mirror balls among a show's set pieces.
 *
 * A flat mirror shows a beam's lens behind the glass, as far behind it as the lens is in front; what
 * it throws back is a beam from there, cut to the mirror's outline and beginning at the glass. So
 * for every beam that reaches a mirror there is a second light at that place and a second cone in
 * the haze, with what is in the beam's path mirrored (FLvGateLook::Mirrored) and the outline laid
 * over it as four framing blades.
 *
 * A mirror ball throws a small beam from every tile that the beam lights: some three hundred, moving
 * as it turns. What they light is one point light at the ball's middle with a picture of all
 * directions as its light function (M_LvMirrorBall), drawn anew each frame; what they show in the
 * haze is a thin cone each, all of them instances of one component (M_LvMirrorRay).
 *
 * Light thrown back is not thrown back again by a second mirror, a mirror throws back only what
 * fixtures give (not projectors, screens or daylight), and a light behind the glass also reaches
 * what stands between it and the glass, from behind. Nothing here costs anything in a show without mirrors.
 */
UCLASS()
class LVFIXTURES_API ULvMirrorSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	/** Makes a set piece of kind "mirror" or "ball" throw beams back. It is forgotten when it goes. */
	void Add(ALvSceneryActor* Actor, UStaticMeshComponent* Mesh, const viz::SetPiece& Piece);

	/** What is thrown back now: beams of flat mirrors, and the small beams of mirror balls. */
	int32 GetBeamCount() const { return Bounces.Num(); }
	int32 GetRayCount() const { return RayCount; }

	/** How long working that out takes the game each frame, in milliseconds, evened out over the last second or so. */
	double GetCost() const { return Cost; }

	/** For checks: the light of the first beam thrown back and its cone, and the first ball's light. */
	const USpotLightComponent* GetFirstLight() const;
	const UStaticMeshComponent* GetFirstCone() const;
	const UPointLightComponent* GetFirstBallLight() const;

	/** Where one ball tile throws a beam from `Apex` to, and how strongly: false if the beam does not light it. */
	static bool TileThrows(const FVector& Tile, double AreaCm2, const FVector& BallMiddle, double Radius, const FLvLitBeam& Beam, double LensRadius,
	                       FVector& OutFrom, FVector& OutDirection, double& OutTan, double& OutCandela);

	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override { return Mirrors.Num() > 0 || Bounces.Num() > 0 || BallBeams.Num() > 0; }
	virtual bool IsTickableInEditor() const override { return true; }
	virtual TStatId GetStatId() const override { RETURN_QUICK_DECLARE_CYCLE_STAT(ULvMirrorSubsystem, STATGROUP_Tickables); }
	virtual void Deinitialize() override;

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override
	{
		return WorldType == EWorldType::Game || WorldType == EWorldType::PIE || WorldType == EWorldType::Editor;
	}

private:
	/** A beam and the mirror it reaches. */
	struct FPair
	{
		TWeakObjectPtr<ALvFixtureActor> Fixture;
		int32 Beam = 0;
		TWeakObjectPtr<ALvSceneryActor> Mirror;
		bool operator==(const FPair& Other) const { return Fixture == Other.Fixture && Beam == Other.Beam && Mirror == Other.Mirror; }
		friend uint32 GetTypeHash(const FPair& Pair) { return HashCombine(HashCombine(GetTypeHash(Pair.Fixture), Pair.Beam), GetTypeHash(Pair.Mirror)); }
	};
	struct FBounce;
	struct FBallBeam;

	TArray<TWeakObjectPtr<ALvSceneryActor>> Mirrors;
	TMap<FPair, TSharedPtr<FBounce>> Bounces;
	TMap<FPair, TSharedPtr<FBallBeam>> BallBeams;
	TArray<TSharedPtr<FBounce>> SpareBounces;
	TArray<TSharedPtr<FBallBeam>> SpareBallBeams;
	int32 RayCount = 0;
	uint32 Frame = 0;
	double Cost = 0.0;

	/** Holds the lights and cones, and keeps the materials and pictures they use. */
	UPROPERTY(Transient)
	TObjectPtr<AActor> Holder;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UObject>> Kept;

	FLvRays Rays;

	bool bWarned = false;

	AActor* GetHolder();
	TSharedPtr<FBounce> MakeBounce();
	TSharedPtr<FBallBeam> MakeBallBeam();
	void DropBounce(FBounce& Bounce);
	void DropBallBeam(FBallBeam& Beam);
	void DrawFlat(const TArray<FPair>& Pairs, float DeltaTime);
	void DrawBalls(const TArray<FPair>& Pairs, float DeltaTime);
	bool Clear(const FVector& From, const FVector& To, const AActor* Fixture, const AActor* Mirror) const;
};
