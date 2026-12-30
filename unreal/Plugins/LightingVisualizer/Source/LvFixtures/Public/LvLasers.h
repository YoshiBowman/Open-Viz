#pragma once

#include "CoreMinimal.h"
#include "LvRays.h"
#include "Subsystems/WorldSubsystem.h"
#include "LvLasers.generated.h"

class ALvFixtureActor;
class UInstancedStaticMeshComponent;
class UMaterialInstanceDynamic;
class USpotLightComponent;
class UStaticMesh;
class UTexture2D;

/**
 * Draws what the rig's lasers draw: every fixture with a GDTF Laser part, as its DMX has it
 * (vizcore/laser.h turns that into strokes).
 *
 * A beam that stands is a thin ray in the haze (FLvRays); a line the beam runs along is a sheet of
 * light, cut into thin triangles that each end where they land (M_LvLaserSheet). What is seen where
 * they land is a spot light at the laser's place whose light function is the pattern itself, drawn
 * into a picture when it changes: one of numbers alone for a laser of one colour (M_LvMirrorBall),
 * one in colour for a rainbow (M_LvLaserLight, where the engine's atlas keeps colour).
 *
 * Costs nothing in a rig without lasers. Lasers are not thrown back by mirrors yet.
 */
UCLASS()
class LVFIXTURES_API ULvLaserSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	/** Told by a fixture that has a laser when it is built. It is forgotten when it goes. */
	void Add(ALvFixtureActor* Fixture);

	/** What is drawn now: lasers that are lit, standing beams, and pieces of sheets. */
	int32 GetLaserCount() const { return Lit; }
	int32 GetRayCount() const { return RayCount; }
	int32 GetSheetCount() const { return SheetCount; }
	double GetCost() const { return Cost; }

	/** For checks: the light of the first laser that is lit, and how far its strokes reach (centimetres), end by end. */
	const USpotLightComponent* GetFirstLight() const;
	TArray<float> GetFirstReach() const;

	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override { return Fixtures.Num() > 0 || Works.Num() > 0; }
	virtual bool IsTickableInEditor() const override { return true; }
	virtual TStatId GetStatId() const override { RETURN_QUICK_DECLARE_CYCLE_STAT(ULvLaserSubsystem, STATGROUP_Tickables); }
	virtual void Deinitialize() override;

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override
	{
		return WorldType == EWorldType::Game || WorldType == EWorldType::PIE || WorldType == EWorldType::Editor;
	}

private:
	struct FWork;
	/** A piece of a sheet: from the laser to one end of a stroke and the other. */
	struct FSheet
	{
		FVector Apex, A, B;
		FLinearColor Light;    // lumens a radian times the haze, in its colour
		float Drift;
	};

	TArray<TWeakObjectPtr<ALvFixtureActor>> Fixtures;
	TMap<TPair<TWeakObjectPtr<ALvFixtureActor>, int32>, TSharedPtr<FWork>> Works;    // by fixture and laser
	int32 Lit = 0;
	int32 RayCount = 0;
	int32 SheetCount = 0;
	uint32 Frame = 0;
	double Cost = 0.0;
	FLvRays Rays;

	/** Holds the lights and what is drawn, and keeps the pictures and materials. */
	UPROPERTY(Transient)
	TObjectPtr<AActor> Holder;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UObject>> Kept;

	UPROPERTY(Transient)
	TObjectPtr<UInstancedStaticMeshComponent> Sheets;

	UPROPERTY(Transient)
	TObjectPtr<UStaticMesh> Corner;

	bool bWarned = false;

	AActor* GetHolder();
	void Light(FWork& Work, const FTransform& Place, double Turn, double Lumens, const FLinearColor& Solid);
	void DrawSheets(TArray<FSheet>& Drawn);
};
