#include "LvLasers.h"

#include "Components/InstancedStaticMeshComponent.h"
#include "Components/SpotLightComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture2D.h"
#include "Engine/World.h"
#include "HAL/IConsoleManager.h"
#include "LvFixtureActor.h"
#include "LvFixtureLibrary.h"
#include "LvGate.h"
#include "LvModelMesh.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialInterface.h"
#include "Misc/ScopeExit.h"
#include "vizcore/laser.h"

DEFINE_LOG_CATEGORY_STATIC(LogLvLasers, Log, All);

namespace LvLasers
{
	constexpr double kFar = 6000.0;         // as far as fixtures' lights reach
	constexpr double kStep = 1.5;           // degrees: strokes of a line are no longer, so that a sheet ends where things are
	constexpr double kThinnest = 0.0012;    // the tangent of half the angle a ray is drawn with at least: thinner ones fall between the picture's points
	constexpr int32 kPicture = 1024;        // points a side of the picture a laser's light carries
	constexpr int32 kMostRays = 1500;
	constexpr int32 kMostSheets = 6000;
	constexpr int32 kSheetFloats = 13;      // what M_LvLaserSheet takes with each instance

	/** A direction so many degrees off the laser's axis, across and up, one long along the axis. In its own frame: X ahead, its right along Z, its up against Y. */
	FVector Direction(double X, double Y)
	{
		return FVector(1.0, -FMath::Tan(FMath::DegreesToRadians(Y)), FMath::Tan(FMath::DegreesToRadians(X)));
	}
}
using namespace LvLasers;

struct ULvLaserSubsystem::FWork
{
	// What moves by itself, as far as it has got.
	double Turned = 0.0;
	double Phase = 0.0;
	double RainbowPhase = 0.0;

	TArray<float> Reach;              // stroke by stroke, both ends: how far they get, along their own direction
	uint32 Seen = 0;                  // the frame it was last lit in

	std::vector<viz::LaserStroke> Strokes;    // of the picture as last drawn
	double Tan = 0.5;                 // what the light's cone reaches to
	double PerLumen = 0.0;            // candela where the picture is full, for each lumen
	bool bColour = false;
	bool bDrawn = false;
	TWeakObjectPtr<USpotLightComponent> Light;
	TWeakObjectPtr<UMaterialInstanceDynamic> Plain;
	TWeakObjectPtr<UMaterialInstanceDynamic> Coloured;
	TWeakObjectPtr<UTexture2D> PlainPicture;
	TWeakObjectPtr<UTexture2D> ColourPicture;
};

void ULvLaserSubsystem::Add(ALvFixtureActor* Fixture)
{
	Fixtures.AddUnique(Fixture);
}

AActor* ULvLaserSubsystem::GetHolder()
{
	if (!Holder && GetWorld())
	{
		FActorSpawnParameters Spawn;
		Spawn.ObjectFlags |= RF_Transient;
		Holder = GetWorld()->SpawnActor<AActor>(AActor::StaticClass(), FTransform::Identity, Spawn);
		if (Holder)
		{
			USceneComponent* Root = NewObject<USceneComponent>(Holder, TEXT("Root"));
			Root->SetMobility(EComponentMobility::Movable);
			Holder->SetRootComponent(Root);
			Root->RegisterComponent();
#if WITH_EDITOR
			Holder->SetActorLabel(TEXT("Laser light"), false);
			Holder->SetFolderPath(FName(TEXT("Scenery")));
#endif
		}
	}
	return Holder;
}

void ULvLaserSubsystem::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}
	++Frame;
	const double Began = FPlatformTime::Seconds();
	ON_SCOPE_EXIT { Cost += ((FPlatformTime::Seconds() - Began) * 1000.0 - Cost) * 0.03; };
	Fixtures.RemoveAllSwap([](const TWeakObjectPtr<ALvFixtureActor>& Each) { return !Each.IsValid(); });
	Lit = 0;
	TArray<FLvRay> Drawn;
	TArray<FSheet> Pieces;
	static const IConsoleVariable* AtlasFormat = IConsoleManager::Get().FindConsoleVariable(TEXT("r.LightFunctionAtlas.Format"));
	const bool bKeepsColour = AtlasFormat && AtlasFormat->GetInt() == 1;

	for (const TWeakObjectPtr<ALvFixtureActor>& Each : Fixtures)
	{
		ALvFixtureActor* Fixture = Each.Get();
		if (Fixture->IsHidden())
		{
			continue;
		}
		for (const int32 Index : Fixture->GetLasers())
		{
			FLvLitLaser Now;
			if (!Fixture->GetLitLaser(Index, Now))
			{
				continue;
			}
			TSharedPtr<FWork>& Slot = Works.FindOrAdd({Each, Index});
			if (!Slot)
			{
				Slot = MakeShared<FWork>();
			}
			FWork& Work = *Slot;
			Work.Seen = Frame;
			++Lit;

			// On it goes: turning, waving, the rainbow running.
			const double Turning = Now.State->layers[0].degrees_per_second;
			Work.Turned = Turning != 0.0 ? FMath::Fmod(Work.Turned + Turning * DeltaTime, 360.0) : 0.0;
			Work.Phase = FMath::Fmod(Work.Phase + Now.State->laser.speed * DeltaTime, 4096.0);
			Work.RainbowPhase = Now.State->laser.color_effect > 1.0 ? FMath::Fmod(Work.RainbowPhase + (Now.State->laser.color_effect - 1.0) * DeltaTime, 1.0) : 0.0;
			const viz::LaserLook Look = viz::laser_look(*Now.State, *Now.Laser, Work.Turned, Work.Phase, Work.RainbowPhase);
			const std::vector<viz::LaserStroke> Strokes = viz::laser_strokes(Look, kStep);
			if (Strokes.empty())
			{
				Work.Seen = 0;
				--Lit;
				continue;
			}
			const double Lumens = viz::laser_lumens(*Now.Laser) * Now.Level;
			const FVector Lens = Now.Place.GetLocation();
			const FLinearColor Solid(static_cast<float>(Look.color.r), static_cast<float>(Look.color.g), static_cast<float>(Look.color.b));

			// How far each stroke gets, at both its ends. Those that did not change are felt again every other frame.
			const int32 Ends = static_cast<int32>(Strokes.size()) * 2;
			const bool bAnew = Work.Reach.Num() != Ends;
			Work.Reach.SetNumZeroed(Ends);
			FCollisionQueryParams Query(SCENE_QUERY_STAT(LvLaser), false, Fixture);
			auto Feel = [&](int32 End, const FVector& Way)
			{
				if (bAnew || Work.Reach[End] <= 0.0f || (static_cast<uint32>(End / 2) + Frame) % 2 == 0)
				{
					FHitResult Hit;
					Work.Reach[End] = World->LineTraceSingleByChannel(Hit, Lens + Way * 1.0, Lens + Way * kFar, ECC_Visibility, Query) ? static_cast<float>(Hit.Distance + 1.0) : static_cast<float>(kFar);
				}
				return static_cast<double>(Work.Reach[End]);
			};
			const double Half = FMath::Max(Now.Laser->divergence * 0.0005, kThinnest);
			const double Aperture = Now.Laser->beam_diameter * 50.0;    // half of it, in centimetres
			for (int32 At = 0; At < static_cast<int32>(Strokes.size()); ++At)
			{
				const viz::LaserStroke& Stroke = Strokes[At];
				const FLinearColor Colour(static_cast<float>(Stroke.color.r), static_cast<float>(Stroke.color.g), static_cast<float>(Stroke.color.b));
				const FVector From = Now.Place.TransformVectorNoScale(Direction(Stroke.x0, Stroke.y0)).GetSafeNormal();
				if (Stroke.dot)
				{
					const double Reach = Feel(At * 2, From);
					if (Now.bInHaze)
					{
						FLvRay& Ray = Drawn.AddDefaulted_GetRef();
						Ray.Tan = Half;
						Ray.Near = Aperture / Half;
						Ray.Apex = Lens - From * Ray.Near;
						Ray.Way = From;
						Ray.Length = Ray.Near + Reach;
						Ray.Candela = Lumens * Stroke.share / (UE_DOUBLE_PI * Half * Half);
						Ray.Color = Colour;
						Ray.Haze = Now.Haze;
						Ray.bOnward = true;
					}
					continue;
				}
				const FVector To = Now.Place.TransformVectorNoScale(Direction(Stroke.x1, Stroke.y1)).GetSafeNormal();
				// A stroke that goes on where the one before ended has that end's reach already.
				const bool bGoesOn = At > 0 && Strokes[At - 1].x1 == Stroke.x0 && Strokes[At - 1].y1 == Stroke.y0;
				const double ReachA = bGoesOn ? (Work.Reach[At * 2] = Work.Reach[At * 2 - 1]) : Feel(At * 2, From);
				const double ReachB = Feel(At * 2 + 1, To);
				const double Angle = FMath::Acos(FMath::Clamp(FVector::DotProduct(From, To), -1.0, 1.0));
				if (Now.bInHaze && Angle > 1e-6)
				{
					Pieces.Add({Lens, From * ReachA, To * ReachB, Colour * static_cast<float>(Lumens * Stroke.share / Angle * Now.Haze), Now.Drift});
				}
			}

			// What is seen where it lands: the pattern as the light's picture, drawn again when it changed. A
			// pattern about the laser's axis that only turns is turned with the light.
			const bool bRolls = Look.x == 0.0 && Look.y == 0.0;
			viz::LaserLook Still = Look;
			if (bRolls)
			{
				Still.degrees = 0.0;
			}
			const std::vector<viz::LaserStroke> Picture = bRolls && Look.degrees != 0.0 ? viz::laser_strokes(Still, 6.0) : viz::laser_strokes(Look, 6.0);
			bool bSame = Work.bDrawn && Work.bColour == (Look.rainbow && bKeepsColour) && Picture.size() == Work.Strokes.size();
			for (size_t At = 0; bSame && At < Picture.size(); ++At)
			{
				const viz::LaserStroke& One = Picture[At];
				const viz::LaserStroke& Other = Work.Strokes[At];
				bSame = FMath::Abs(One.x0 - Other.x0) + FMath::Abs(One.y0 - Other.y0) + FMath::Abs(One.x1 - Other.x1) + FMath::Abs(One.y1 - Other.y1) < 0.01 &&
					(!Look.rainbow || FMath::Abs(One.color.r - Other.color.r) + FMath::Abs(One.color.g - Other.color.g) + FMath::Abs(One.color.b - Other.color.b) < 0.02);
			}
			if (!bSame)
			{
				Work.Strokes = Picture;
				Work.bColour = Look.rainbow && bKeepsColour;
				Work.bDrawn = false;
			}
			// A rainbow where the engine keeps no colour: white from all of it together, which is near enough what a fast one looks.
			Light(Work, Now.Place, bRolls ? Look.degrees : 0.0, Lumens, Look.rainbow ? FLinearColor::White : Solid);
		}
	}

	for (auto Each = Works.CreateIterator(); Each; ++Each)
	{
		FWork& Work = *Each.Value();
		if (Work.Seen != Frame)
		{
			if (USpotLightComponent* Lamp = Work.Light.Get())
			{
				Lamp->SetIntensity(0.0f);
			}
			if (!Each.Key().Key.IsValid())
			{
				if (USpotLightComponent* Lamp = Work.Light.Get())
				{
					Lamp->DestroyComponent();
				}
				Kept.RemoveAllSwap([&Work](const TObjectPtr<UObject>& One) { return One == Work.Plain.Get() || One == Work.Coloured.Get() || One == Work.PlainPicture.Get() || One == Work.ColourPicture.Get(); });
				Each.RemoveCurrent();
			}
		}
	}
	if (ULvGateSubsystem* Gates = World->GetSubsystem<ULvGateSubsystem>(); Gates && Holder)
	{
		Gates->SetPicture(Holder, Lit > 0);    // lines this thin want the finest atlas there is
	}
	RayCount = Rays.Draw(Drawn.Num() > 0 ? GetHolder() : Holder.Get(), Drawn, kMostRays);
	DrawSheets(Pieces);
}

void ULvLaserSubsystem::Light(FWork& Work, const FTransform& Place, double Turn, double Lumens, const FLinearColor& Solid)
{
	AActor* Owner = GetHolder();
	if (!Owner)
	{
		return;
	}
	if (!Work.Light.IsValid())
	{
		USpotLightComponent* Lamp = NewObject<USpotLightComponent>(Owner);
#if WITH_EDITORONLY_DATA
		Lamp->bVisualizeComponent = false;
#endif
		Lamp->SetMobility(EComponentMobility::Movable);
		Lamp->SetIntensityUnits(ELightUnits::Candelas);
		Lamp->SetIntensity(0.0f);
		Lamp->SetAttenuationRadius(static_cast<float>(kFar));
		Lamp->SetCastShadows(true);    // a line stops at what stands in it: thin light on the wrong side of something is seen at once
		Lamp->SetSourceRadius(0.3f);
		Lamp->SetVolumetricScatteringIntensity(0.0f);
		Lamp->SetupAttachment(Owner->GetRootComponent());
		Lamp->RegisterComponent();
		Owner->AddInstanceComponent(Lamp);
		Work.Light = Lamp;
	}
	TWeakObjectPtr<UTexture2D>& Kind = Work.bColour ? Work.ColourPicture : Work.PlainPicture;
	TWeakObjectPtr<UMaterialInstanceDynamic>& Function = Work.bColour ? Work.Coloured : Work.Plain;
	if (!Kind.IsValid() || !Function.IsValid())
	{
		UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, Work.bColour ? TEXT("/LightingVisualizer/Materials/M_LvLaserLight.M_LvLaserLight") : TEXT("/LightingVisualizer/Materials/M_LvMirrorBall.M_LvMirrorBall"));
		UTexture2D* Made = Base ? UTexture2D::CreateTransient(kPicture, kPicture, Work.bColour ? PF_B8G8R8A8 : PF_G8) : nullptr;
		if (!Made)
		{
			if (!bWarned)
			{
				bWarned = true;
				UE_LOG(LogLvLasers, Warning, TEXT("a laser's light material is missing (tools/build_materials.py builds it): lasers show in haze only"));
			}
			return;
		}
		Made->SRGB = false;
		Made->NeverStream = true;
		Made->Filter = TF_Bilinear;
		Made->AddressX = TA_Clamp;
		Made->AddressY = TA_Clamp;
		Made->UpdateResource();
		Kind = Made;
		UMaterialInstanceDynamic* Instance = UMaterialInstanceDynamic::Create(Base, this);
		Instance->SetTextureParameterValue(TEXT("Dots"), Made);
		Function = Instance;
		Kept.Add(Made);
		Kept.Add(Instance);
		Work.bDrawn = false;
	}

	if (!Work.bDrawn)
	{
		Work.bDrawn = true;
		// Every stroke's ends across the light's cone, in tangents; the cone as wide as the furthest and a little more.
		struct FLine
		{
			FVector2D From, To;
			double Share;
			FLinearColor Colour;
			bool bDot;
		};
		TArray<FLine> Lines;
		double Reach = 0.02;
		for (const viz::LaserStroke& Stroke : Work.Strokes)
		{
			const FVector A = Direction(Stroke.x0, Stroke.y0), B = Direction(Stroke.x1, Stroke.y1);
			Lines.Add({FVector2D(A.Z, A.Y), FVector2D(B.Z, B.Y), Stroke.share, FLinearColor(static_cast<float>(Stroke.color.r), static_cast<float>(Stroke.color.g), static_cast<float>(Stroke.color.b)), Stroke.dot});
			Reach = FMath::Max3(Reach, Lines.Last().From.Size(), Lines.Last().To.Size());
		}
		Work.Tan = FMath::Min(Reach * 1.03 + 0.005, FMath::Tan(FMath::DegreesToRadians(79.0)));
		const double Point = 2.0 * Work.Tan / kPicture;    // a point of the picture, in tangents
		const double Wide = FMath::Max(0.0006 / Point, 1.1);    // half a line's width, in points
		// How much light a point of each gets: the brightest is full.
		double Most = 0.0;
		TArray<double> Levels;
		for (const FLine& Line : Lines)
		{
			const double Level = Line.bDot ? Line.Share / (UE_DOUBLE_PI * FMath::Square(Wide * Point)) : Line.Share / (FMath::Max((Line.To - Line.From).Size(), Point) * 2.0 * Wide * Point);
			Levels.Add(Level);
			Most = FMath::Max(Most, Level);
		}
		Work.PerLumen = Most;
		const int32 Each = Work.bColour ? 4 : 1;
		TArray<uint8>* Bytes = new TArray<uint8>();
		Bytes->SetNumZeroed(kPicture * kPicture * Each);
		auto Put = [&](int32 X, int32 Y, double Level, const FLinearColor& Colour)
		{
			uint8* To = Bytes->GetData() + (Y * kPicture + X) * Each;
			if (Each == 1)
			{
				*To = FMath::Max(*To, static_cast<uint8>(FMath::Min(Level * 255.0, 255.0)));
				return;
			}
			const float Parts[3] = {Colour.B, Colour.G, Colour.R};
			for (int32 Part = 0; Part < 3; ++Part)
			{
				To[Part] = FMath::Max(To[Part], static_cast<uint8>(FMath::Clamp(Level * Parts[Part] * 255.0, 0.0, 255.0)));
			}
			To[3] = 255;
		};
		for (int32 At = 0; At < Lines.Num(); ++At)
		{
			// As the engine finds its place in a spot light's picture: across by the light's Z, down by its Y.
			const FVector2D A = (Lines[At].From / Work.Tan * 0.5 + FVector2D(0.5, 0.5)) * kPicture;
			const FVector2D B = (Lines[At].To / Work.Tan * 0.5 + FVector2D(0.5, 0.5)) * kPicture;
			const FVector2D Run = B - A;
			const double Long = Run.SizeSquared();
			const int32 X0 = FMath::Max(FMath::FloorToInt32(FMath::Min(A.X, B.X) - Wide - 1.0), 0), X1 = FMath::Min(FMath::CeilToInt32(FMath::Max(A.X, B.X) + Wide + 1.0), kPicture - 1);
			const int32 Y0 = FMath::Max(FMath::FloorToInt32(FMath::Min(A.Y, B.Y) - Wide - 1.0), 0), Y1 = FMath::Min(FMath::CeilToInt32(FMath::Max(A.Y, B.Y) + Wide + 1.0), kPicture - 1);
			for (int32 Y = Y0; Y <= Y1; ++Y)
			{
				for (int32 X = X0; X <= X1; ++X)
				{
					const FVector2D P(X + 0.5, Y + 0.5);
					const double T = Long > 1e-9 ? FMath::Clamp(FVector2D::DotProduct(P - A, Run) / Long, 0.0, 1.0) : 0.0;
					const double Off = (P - A - Run * T).Size();
					const double In = FMath::Clamp(Wide + 0.5 - Off, 0.0, 1.0);
					if (In > 0.0)
					{
						Put(X, Y, Levels[At] / FMath::Max(Most, 1e-12) * In, Lines[At].Colour);
					}
				}
			}
		}
		FUpdateTextureRegion2D* Region = new FUpdateTextureRegion2D(0, 0, 0, 0, kPicture, kPicture);
		Kind->UpdateTextureRegions(0, 1, Region, kPicture * Each, Each, Bytes->GetData(), [Bytes](uint8*, const FUpdateTextureRegion2D* Regions) { delete Bytes; delete Regions; });
	}

	USpotLightComponent* Lamp = Work.Light.Get();
	const float Cone = static_cast<float>(FMath::RadiansToDegrees(FMath::Atan(Work.Tan)));
	Lamp->SetWorldLocationAndRotation(Place.GetLocation() + Place.GetUnitAxis(EAxis::X) * 0.5, Place.GetRotation() * FQuat(FVector::XAxisVector, FMath::DegreesToRadians(Turn)));
	Lamp->SetOuterConeAngle(Cone);
	Lamp->SetInnerConeAngle(Cone);
	Lamp->SetLightColor(Solid, false);
	Lamp->SetIntensity(static_cast<float>(Lumens * Work.PerLumen));
	if (Lamp->LightFunctionMaterial != Function.Get())
	{
		Lamp->SetLightFunctionMaterial(Function.Get());
	}
}

void ULvLaserSubsystem::DrawSheets(TArray<FSheet>& Drawn)
{
	if (Drawn.Num() > kMostSheets)
	{
		Drawn.SetNum(kMostSheets);
	}
	SheetCount = Drawn.Num();
	if (!Sheets && Drawn.Num() > 0 && GetHolder())
	{
		UMaterialInterface* Material = LoadObject<UMaterialInterface>(nullptr, TEXT("/LightingVisualizer/Materials/M_LvLaserSheet.M_LvLaserSheet"));
		if (Material)
		{
			// Three corners that the material puts in their places; as they are they span a cube two metres each
			// way about its middle, so that an instance is as large to the engine as the triangle it will be.
			viz::Mesh Triangle;
			Triangle.positions = {-1.0f, -1.0f, -1.0f, 1.0f, 1.0f, -1.0f, 1.0f, -1.0f, 1.0f};
			Triangle.normals = {0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 1.0f};
			Triangle.uvs = {0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 1.0f};
			Triangle.triangles = {0u, 1u, 2u};
			Corner = LvBuildStaticMesh(Triangle, this, Material);
		}
		if (Corner)
		{
			Sheets = NewObject<UInstancedStaticMeshComponent>(Holder);
			Sheets->SetMobility(EComponentMobility::Movable);
			Sheets->SetStaticMesh(Corner);
			Sheets->SetMaterial(0, Material);
			Sheets->SetNumCustomDataFloats(kSheetFloats);
			Sheets->SetCollisionEnabled(ECollisionEnabled::NoCollision);
			Sheets->SetCastShadow(false);
			Sheets->SetReceivesDecals(false);
			Sheets->bAffectDynamicIndirectLighting = false;
			Sheets->bAffectDistanceFieldLighting = false;
			Sheets->SetupAttachment(Holder->GetRootComponent());
			Sheets->RegisterComponent();
			Holder->AddInstanceComponent(Sheets);
		}
		else if (!bWarned)
		{
			bWarned = true;
			UE_LOG(LogLvLasers, Warning, TEXT("M_LvLaserSheet is missing (tools/build_materials.py builds it): lasers' sheets do not show in haze"));
		}
	}
	if (!Sheets)
	{
		return;
	}
	Sheets->SetVisibility(Drawn.Num() > 0);
	if (Drawn.Num() == 0)
	{
		return;
	}
	const FTransform Nothing(FQuat::Identity, FVector::ZeroVector, FVector::ZeroVector);
	if (Drawn.Num() > Sheets->GetInstanceCount())
	{
		TArray<FTransform> More;
		More.Init(Nothing, Drawn.Num() - Sheets->GetInstanceCount() + 64);
		Sheets->AddInstances(More, false, true);
	}
	TArray<FTransform> Places;
	Places.Reserve(Sheets->GetInstanceCount());
	for (int32 Index = 0; Index < Drawn.Num(); ++Index)
	{
		const FSheet& Sheet = Drawn[Index];
		// The box the triangle fills.
		FBox Box(ForceInit);
		Box += Sheet.Apex;
		Box += Sheet.Apex + Sheet.A;
		Box += Sheet.Apex + Sheet.B;
		Places.Emplace(FQuat::Identity, Box.GetCenter(), (Box.GetExtent() + FVector(5.0)) / 100.0);
		const float Data[kSheetFloats] = {static_cast<float>(Sheet.Apex.X), static_cast<float>(Sheet.Apex.Y), static_cast<float>(Sheet.Apex.Z), static_cast<float>(Sheet.A.X), static_cast<float>(Sheet.A.Y),
			static_cast<float>(Sheet.A.Z), static_cast<float>(Sheet.B.X), static_cast<float>(Sheet.B.Y), static_cast<float>(Sheet.B.Z), Sheet.Light.R, Sheet.Light.G, Sheet.Light.B, Sheet.Drift};
		Sheets->SetCustomData(Index, MakeArrayView(Data, kSheetFloats), false);
	}
	while (Places.Num() < Sheets->GetInstanceCount())
	{
		Places.Add(Nothing);
	}
	Sheets->BatchUpdateInstancesTransforms(0, Places, true, true, true);
}

const USpotLightComponent* ULvLaserSubsystem::GetFirstLight() const
{
	for (const auto& Each : Works)
	{
		if (Each.Value->Seen == Frame)
		{
			return Each.Value->Light.Get();
		}
	}
	return nullptr;
}

TArray<float> ULvLaserSubsystem::GetFirstReach() const
{
	for (const auto& Each : Works)
	{
		if (Each.Value->Seen == Frame)
		{
			return Each.Value->Reach;
		}
	}
	return {};
}

void ULvLaserSubsystem::Deinitialize()
{
	Fixtures.Reset();
	Works.Reset();
	Kept.Reset();
	Sheets = nullptr;
	Corner = nullptr;
	Holder = nullptr;
	Super::Deinitialize();
}
