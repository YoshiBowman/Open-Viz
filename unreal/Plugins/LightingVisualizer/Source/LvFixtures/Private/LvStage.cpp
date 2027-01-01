#include "LvStage.h"

#include "Camera/CameraActor.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialParameterCollection.h"
#include "Materials/MaterialParameterCollectionInstance.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"

ACameraActor* LvStage::Build(UWorld& World, float ExposureCompensation)
{
	// Nothing spawned here belongs in a saved level: the stage is built again each time.
	FActorSpawnParameters Spawn;
	Spawn.ObjectFlags |= RF_Transient;

	// A floor for the beams to land on.
	if (UStaticMesh* Plane = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Plane.Plane")))
	{
		AStaticMeshActor* Floor = World.SpawnActor<AStaticMeshActor>(FVector::ZeroVector, FRotator::ZeroRotator, Spawn);
		Floor->GetStaticMeshComponent()->SetMobility(EComponentMobility::Movable);
		Floor->GetStaticMeshComponent()->SetStaticMesh(Plane);
		Floor->SetActorScale3D(FVector(400.0, 400.0, 1.0));
		Floor->Tags.Add(TEXT("LvFloor"));
		// A plain dark floor (its colour and its roughness can be set: SetFloor; and water can stand on
		// it: SetWeather). Left without a material the engine draws its grey test
		// pattern on it, which at this size shows as blotches in every pool of light.
		UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, TEXT("/LightingVisualizer/Materials/M_LvFloor.M_LvFloor"));
		if (!Base)
		{
			Base = LoadObject<UMaterialInterface>(nullptr, TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"));
		}
		if (Base)
		{
			UMaterialInstanceDynamic* Surface = UMaterialInstanceDynamic::Create(Base, Floor);
			Surface->SetVectorParameterValue(TEXT("Color"), FLinearColor(0.14f, 0.14f, 0.14f));
			Surface->SetScalarParameterValue(TEXT("Roughness"), 0.8f);
			Floor->GetStaticMeshComponent()->SetMaterial(0, Surface);
		}
	}

	// Haze, so lights that scatter into volumetric fog have something to light.
	AExponentialHeightFog* Fog = World.SpawnActor<AExponentialHeightFog>(FVector(0.0, 0.0, 100.0), FRotator::ZeroRotator, Spawn);
	Fog->GetComponent()->SetFogDensity(0.06f);
	Fog->GetComponent()->SetFogHeightFalloff(0.01f);    // haze fills the room, it does not hug the floor
	Fog->GetComponent()->SetVolumetricFog(true);

	// Fixed exposure everywhere, so the look does not drift as a chase changes brightness.
	APostProcessVolume* PostProcess = World.SpawnActor<APostProcessVolume>(FVector::ZeroVector, FRotator::ZeroRotator, Spawn);
	PostProcess->bUnbound = true;
	PostProcess->Settings.bOverride_AutoExposureMethod = true;
	PostProcess->Settings.AutoExposureMethod = AEM_Manual;
	// Without this, manual exposure uses the camera's daylight aperture/shutter/ISO and a dark
	// stage renders black. With it off, exposure is the compensation value alone.
	PostProcess->Settings.bOverride_AutoExposureApplyPhysicalCameraExposure = true;
	PostProcess->Settings.AutoExposureApplyPhysicalCameraExposure = false;
	PostProcess->Settings.bOverride_AutoExposureBias = true;
	PostProcess->Settings.AutoExposureBias = ExposureCompensation;

	// -LvBeamRes=<25..100>: beams in haze are drawn at this percentage of the picture's resolution
	// and scaled up. They are soft, so half loses little, and a stage full of beams costs a
	// quarter as much to draw. (Beams are translucent; this is the engine's setting for all such.)
	// The engine moves such translucency back into the full-resolution pass by itself wherever it
	// lies behind a camera's focus distance (r.Translucency.AutoBeforeDOF): not wanted here, where
	// the resolution is the point and nothing is out of focus.
	if (IConsoleVariable* Variable = IConsoleManager::Get().FindConsoleVariable(TEXT("r.Translucency.AutoBeforeDOF")))
	{
		Variable->Set(-1.0f, ECVF_SetByCode);
	}
	// The engine's grid of which lights reach which part of the view holds 32 to a cell. A rig's
	// spots overlap far more than a game's lights do: the owner's show at rest needed 611,363 places
	// where there were 516,096, and the engine warned that "glitches will be visible". Four times as
	// many costs a few megabytes.
	if (IConsoleVariable* Variable = IConsoleManager::Get().FindConsoleVariable(TEXT("r.Forward.MaxCulledLightsPerCell")))
	{
		if (Variable->GetInt() < 128)
		{
			Variable->Set(128, ECVF_SetByCode);
		}
	}
	// MegaLights picks a few of the lights that reach a point, by how bright each looks there, and gives the
	// ones it seldom picks a larger weight in return. The engine caps that weight at 20 and leaves out what adds less than
	// a thousandth. Where many coloured lights overlap both take from the dim-looking ones, and red and blue
	// look dim beside green: a rainbow of 480 pixels, white together, made a green floor (2026-12-30, against
	// the engine's exact calculation, -LvMegaLights=0). Costs nothing to be measured. Unreal 5.9 has the second under a
	// new name and takes the old one for a mistake, so whichever there is first is the one that is set.
	const auto SetFirst = [](std::initializer_list<const TCHAR*> Names, float Value)
	{
		for (const TCHAR* Name : Names)
		{
			if (IConsoleVariable* Variable = IConsoleManager::Get().FindConsoleVariable(Name))
			{
				Variable->Set(Value, ECVF_SetByCode);
				return;
			}
		}
	};
	SetFirst({TEXT("r.MegaLights.MaxShadingWeight")}, 1000.0f);
	SetFirst({TEXT("r.LightCulling.MinSampleWeight"), TEXT("r.MegaLights.MinSampleWeight")}, 1.0e-6f);
	float BeamResolution = 100.0f;
	if (FParse::Value(FCommandLine::Get(), TEXT("LvBeamRes="), BeamResolution))
	{
		if (IConsoleVariable* Variable = IConsoleManager::Get().FindConsoleVariable(TEXT("r.SeparateTranslucencyScreenPercentage")))
		{
			Variable->Set(FMath::Clamp(BeamResolution, 25.0f, 100.0f), ECVF_SetByCode);
		}
	}

	return World.SpawnActor<ACameraActor>(FVector::ZeroVector, FRotator::ZeroRotator, Spawn);
}

void LvStage::SetExposure(UWorld& World, float ExposureCompensation)
{
	for (TActorIterator<APostProcessVolume> Volume(&World); Volume; ++Volume)
	{
		if (Volume->bUnbound && Volume->Settings.bOverride_AutoExposureBias)
		{
			Volume->Settings.AutoExposureBias = ExposureCompensation;
		}
	}
}

namespace
{
	void SetWeatherNumber(UWorld& World, const TCHAR* Name, float Value)
	{
		UMaterialParameterCollection* Weather = LoadObject<UMaterialParameterCollection>(nullptr, TEXT("/LightingVisualizer/Materials/MPC_LvWeather.MPC_LvWeather"));
		if (UMaterialParameterCollectionInstance* Now = Weather ? World.GetParameterCollectionInstance(Weather) : nullptr)
		{
			Now->SetScalarParameterValue(Name, Value);
		}
	}
}

void LvStage::SetFloor(UWorld& World, float Shade, float Roughness)
{
	for (TActorIterator<AStaticMeshActor> Floor(&World); Floor; ++Floor)
	{
		if (!Floor->Tags.Contains(TEXT("LvFloor")))
		{
			continue;
		}
		if (UMaterialInstanceDynamic* Surface = Cast<UMaterialInstanceDynamic>(Floor->GetStaticMeshComponent()->GetMaterial(0)))
		{
			const float Grey = FMath::Clamp(Shade, 0.0f, 1.0f);
			Surface->SetVectorParameterValue(TEXT("Color"), FLinearColor(Grey, Grey, Grey));
			Surface->SetScalarParameterValue(TEXT("Roughness"), FMath::Clamp(Roughness, 0.02f, 1.0f));
		}
	}
	SetWeatherNumber(World, TEXT("FloorRough"), FMath::Clamp(Roughness, 0.02f, 1.0f));    // for the beams it mirrors
}

bool LvStage::MirrorsBeams(float Roughness, float Wet)
{
	return Roughness < 0.36f || Wet > 0.36f;    // smoother than M_LvBeamFloor shows anything in, or with puddles
}

void LvStage::SetWeather(UWorld& World, float Wet, bool bRain)
{
	SetWeatherNumber(World, TEXT("Wet"), FMath::Clamp(Wet, 0.0f, 1.0f));
	SetWeatherNumber(World, TEXT("Rain"), bRain ? 1.0f : 0.0f);
}

void LvStage::SetLook(UWorld& World, float Bloom, bool bMotionBlur, bool bLens)
{
	for (TActorIterator<APostProcessVolume> Volume(&World); Volume; ++Volume)
	{
		if (Volume->bUnbound && Volume->Settings.bOverride_AutoExposureBias)
		{
			Volume->Settings.bOverride_BloomIntensity = true;
			Volume->Settings.BloomIntensity = FMath::Clamp(Bloom, 0.0f, 4.0f);
			Volume->Settings.bOverride_MotionBlurAmount = true;
			Volume->Settings.MotionBlurAmount = bMotionBlur ? 0.5f : 0.0f;    // 0.5: the engine's own amount
			// The engine's own amounts when the lens is on.
			Volume->Settings.bOverride_VignetteIntensity = true;
			Volume->Settings.VignetteIntensity = bLens ? 0.4f : 0.0f;
			Volume->Settings.bOverride_LensFlareIntensity = true;
			Volume->Settings.LensFlareIntensity = bLens ? 1.0f : 0.0f;
		}
	}
}

void LvStage::SetViewRange(UWorld& World, float Near, float Far)
{
	const bool bFar = Far > 0.0f;
	for (TActorIterator<AExponentialHeightFog> Fog(&World); Fog; ++Fog)
	{
		UExponentialHeightFogComponent* Haze = Fog->GetComponent();
		Haze->SetStartDistance(bFar ? Near : 0.0f);
		Haze->SetVolumetricFogStartDistance(bFar ? Near : 0.0f);
		Haze->SetVolumetricFogDistance(bFar ? Far : 6000.0f);    // 6000: the engine's own
	}
	for (TActorIterator<APostProcessVolume> Volume(&World); Volume; ++Volume)
	{
		if (Volume->bUnbound && Volume->Settings.bOverride_AutoExposureBias)
		{
			Volume->Settings.bOverride_LumenSceneViewDistance = bFar;
			Volume->Settings.LumenSceneViewDistance = bFar ? Far : 20000.0f;
		}
	}
}

void LvStage::Aim(UWorld& World, ACameraActor* Camera, const FVector& Location, const FVector& Target)
{
	if (!Camera)
	{
		return;
	}
	Camera->SetActorLocationAndRotation(Location, (Target - Location).Rotation());
	if (APlayerController* Controller = World.GetFirstPlayerController())
	{
		Controller->SetViewTarget(Camera);
		// The default pawn is a visible sphere that would sit in the middle of the stage.
		if (APawn* Pawn = Controller->GetPawn())
		{
			Pawn->SetActorHiddenInGame(true);
		}
	}
}
