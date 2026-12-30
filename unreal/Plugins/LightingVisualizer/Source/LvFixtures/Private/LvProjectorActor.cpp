#include "LvProjectorActor.h"

#include "Components/SceneComponent.h"
#include "Components/SpotLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture2D.h"
#include "ImageUtils.h"
#include "LvGate.h"
#include "LvScreenActor.h"
#include "LvScreenFeeds.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialInterface.h"
#include "MediaPlayer.h"
#include "MediaTexture.h"
#include "Misc/Paths.h"

namespace
{
	// Which way the light function's square lies in the spot light's own frame: the engine samples a
	// spot light's atlas slot with its first coordinate along the light's up and its second along its
	// right (LightFunctionAtlasCommon.usf: LightVector is the light-space position's zyx), so the two
	// are traded; then across is the picture's right times kAcross, down its up times kUp. Seen on a
	// wall in tools/run_checks.py ("projector-picture": yellow left, red block top left).
	constexpr bool kSwap = true;
	constexpr double kAcross = 1.0;
	constexpr double kUp = 1.0;

	// The solid angle of the rectangle from (X1, Y1) to (X2, Y2) on the plane one unit ahead.
	double RectangleSolidAngle(double X1, double Y1, double X2, double Y2)
	{
		auto Corner = [](double X, double Y) { return FMath::Atan(X * Y / FMath::Sqrt(1.0 + X * X + Y * Y)); };
		return Corner(X2, Y2) - Corner(X1, Y2) - Corner(X2, Y1) + Corner(X1, Y1);
	}
}

ALvProjectorActor::ALvProjectorActor()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.bStartWithTickEnabled = false;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	RootComponent->SetMobility(EComponentMobility::Movable);
}

void ALvProjectorActor::Optics(double InThrow, double InAspect, const FVector2D& InShift, float InLumens,
                               double& OutAcross, double& OutDown, double& OutConeDegrees, double& OutCandela)
{
	const double ThrowRatio = FMath::Clamp(InThrow, 0.1, 20.0);
	const double Shape = FMath::Clamp(InAspect, 0.1, 10.0);
	const double HalfAcross = 0.5 / ThrowRatio;    // the tangents of the picture's half-width and half-height
	const double HalfDown = HalfAcross / Shape;
	const double MiddleAcross = InShift.X * 2.0 * HalfAcross;
	const double MiddleUp = InShift.Y * 2.0 * HalfDown;
	OutAcross = FMath::Atan(HalfAcross);
	OutDown = FMath::Atan(HalfDown);
	// The cone reaches the picture's furthest corner. The engine allows spot lights up to 80 degrees.
	const double Reach = FMath::Sqrt(FMath::Square(FMath::Abs(MiddleAcross) + HalfAcross) + FMath::Square(FMath::Abs(MiddleUp) + HalfDown));
	OutConeDegrees = FMath::Min(FMath::RadiansToDegrees(FMath::Atan(Reach)), 80.0);
	const double Solid = RectangleSolidAngle(MiddleAcross - HalfAcross, MiddleUp - HalfDown, MiddleAcross + HalfAcross, MiddleUp + HalfDown);
	OutCandela = Solid > 1e-9 ? FMath::Max(InLumens, 0.0f) / Solid : 0.0;
}

void ALvProjectorActor::Build(bool bShadows)
{
	Lens = NewObject<USpotLightComponent>(this, TEXT("Lens"));
#if WITH_EDITORONLY_DATA
	Lens->bVisualizeComponent = false;
#endif
	Lens->SetMobility(EComponentMobility::Movable);
	Lens->SetIntensityUnits(ELightUnits::Candelas);
	Lens->SetIntensity(0.0f);
	Lens->SetAttenuationRadius(10000.0f);    // 100 m: further than any throw on a stage
	Lens->SetSourceRadius(3.0f);
	Lens->SetCastShadows(bShadows);
	Lens->SetVolumetricScatteringIntensity(0.0f);
	Lens->SetupAttachment(RootComponent);
	Lens->RegisterComponent();
	AddInstanceComponent(Lens);

	// A dark box behind the lens, the size of a large-venue projector.
	if (UStaticMesh* Cube = LoadObject<UStaticMesh>(nullptr, TEXT("/Engine/BasicShapes/Cube.Cube")))
	{
		Body = NewObject<UStaticMeshComponent>(this, TEXT("Body"));
		Body->SetMobility(EComponentMobility::Movable);
		Body->SetStaticMesh(Cube);
		Body->SetCastShadow(false);
		Body->bVisibleInRayTracing = false;    // its lens is a few centimetres in front of it: nothing of it in the way of its own light
		Body->SetCollisionProfileName(TEXT("NoCollision"));
		Body->SetupAttachment(RootComponent);
		Body->SetRelativeScale3D(FVector(0.6, 0.5, 0.25));
		Body->SetRelativeLocation(FVector(-36.0, 0.0, 0.0));    // just behind the lens
		Body->RegisterComponent();
		AddInstanceComponent(Body);
		if (UMaterialInterface* Surface = LoadObject<UMaterialInterface>(nullptr, TEXT("/LightingVisualizer/Materials/M_LvSurface.M_LvSurface")))
		{
			UMaterialInstanceDynamic* Shell = UMaterialInstanceDynamic::Create(Surface, this);
			Shell->SetVectorParameterValue(TEXT("Color"), FLinearColor(0.06f, 0.06f, 0.07f));
			Body->SetMaterial(0, Shell);
		}
	}

	if (UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, TEXT("/LightingVisualizer/Materials/M_LvProjector.M_LvProjector")))
	{
		Material = UMaterialInstanceDynamic::Create(Base, this);
	}
	else
	{
		Trouble = TEXT("the projector material is missing: run tools/build_materials.py");
	}
	Apply();
}

void ALvProjectorActor::SetLens(double InThrow, double InAspect, const FVector2D& InShift)
{
	Throw = FMath::Clamp(InThrow, 0.1, 20.0);
	Aspect = FMath::Clamp(InAspect, 0.1, 10.0);
	Shift = FVector2D(FMath::Clamp(InShift.X, -2.0, 2.0), FMath::Clamp(InShift.Y, -2.0, 2.0));
	Apply();
}

void ALvProjectorActor::SetPart(const FVector4& Edges)
{
	FVector4 Wanted(FMath::Clamp(Edges.X, 0.0, 1.0), FMath::Clamp(Edges.Y, 0.0, 1.0), FMath::Clamp(Edges.Z, 0.0, 1.0), FMath::Clamp(Edges.W, 0.0, 1.0));
	if (Wanted.Z - Wanted.X < 1e-4 || Wanted.W - Wanted.Y < 1e-4)
	{
		Wanted = FVector4(0.0, 0.0, 1.0, 1.0);
	}
	Part = Wanted;
	bTurnedPart = false;
	Apply();
}

void ALvProjectorActor::SetMap(bool bOn, const double InMap[6])
{
	bTurnedPart = bOn;
	for (int32 Index = 0; Index < 6; ++Index)
	{
		TurnedPart[Index] = bOn ? InMap[Index] : (Index == 2 || Index == 5 ? 1.0 : 0.0);
	}
	Apply();
}

void ALvProjectorActor::SetBlend(const FVector4& Edges)
{
	Blend = FVector4(FMath::Clamp(Edges.X, 0.0, 0.5), FMath::Clamp(Edges.Y, 0.0, 0.5), FMath::Clamp(Edges.Z, 0.0, 0.5), FMath::Clamp(Edges.W, 0.0, 0.5));
	Apply();
}

void ALvProjectorActor::SetHaze(float Scattering)
{
	if (Lens)
	{
		Lens->SetVolumetricScatteringIntensity(FMath::Max(Scattering, 0.0f));
	}
}

void ALvProjectorActor::Apply()
{
	double Across = 0.0, Down = 0.0, Cone = 0.0, Candela = 0.0;
	Optics(Throw, Aspect, Shift, Lumens, Across, Down, Cone, Candela);
	if (Lens)
	{
		Lens->SetOuterConeAngle(static_cast<float>(Cone));
		Lens->SetInnerConeAngle(static_cast<float>(Cone));    // even to the edge: the picture's own edge is the light's
		Lens->SetIntensity(Picture ? static_cast<float>(Candela) : 0.0f);
		Lens->SetLightFunctionMaterial(Picture && Material ? Material : nullptr);
	}
	if (ULvGateSubsystem* Gates = GetWorld() ? GetWorld()->GetSubsystem<ULvGateSubsystem>() : nullptr)
	{
		Gates->SetPicture(this, Picture && Material);
	}
	if (!Material)
	{
		return;
	}
	if (Picture)
	{
		Material->SetTextureParameterValue(TEXT("Picture"), Picture);
	}
	// The light function's square reaches the cone's edge, Reach in tangents; the picture's half is
	// HalfAcross by HalfDown, its middle off the axis by the lens shift. (M_LvProjector's arithmetic.)
	const double HalfAcross = FMath::Tan(Across), HalfDown = FMath::Tan(Down);
	const double Reach = FMath::Tan(FMath::DegreesToRadians(Cone));
	const double MiddleAcross = Shift.X * 2.0 * HalfAcross, MiddleUp = Shift.Y * 2.0 * HalfDown;
	Material->SetVectorParameterValue(TEXT("Frame"), FLinearColor(
		static_cast<float>(kAcross * HalfAcross / Reach), static_cast<float>(-kUp * HalfDown / Reach),
		static_cast<float>(MiddleAcross / (2.0 * HalfAcross)), static_cast<float>(-MiddleUp / (2.0 * HalfDown))));
	Material->SetScalarParameterValue(TEXT("Swap"), kSwap ? 1.0f : 0.0f);
	const bool bWhole = Source == TEXT("pattern") || !Trouble.IsEmpty();
	FLinearColor Corner(0.0f, 0.0f, 1.0f, 0.0f);
	FLinearColor DownStep(0.0f, 1.0f, 0.0f, 0.0f);
	if (!bWhole && bTurnedPart)
	{
		Corner = FLinearColor(static_cast<float>(TurnedPart[0]), static_cast<float>(TurnedPart[1]), static_cast<float>(TurnedPart[2]), static_cast<float>(TurnedPart[3]));
		DownStep = FLinearColor(static_cast<float>(TurnedPart[4]), static_cast<float>(TurnedPart[5]), 0.0f, 0.0f);
	}
	else if (!bWhole)
	{
		Corner = FLinearColor(static_cast<float>(Part.X), static_cast<float>(Part.Y), static_cast<float>(Part.Z - Part.X), 0.0f);
		DownStep = FLinearColor(0.0f, static_cast<float>(Part.W - Part.Y), 0.0f, 0.0f);
	}
	Material->SetVectorParameterValue(TEXT("Part"), Corner);
	Material->SetVectorParameterValue(TEXT("PartDown"), DownStep);
	Material->SetVectorParameterValue(TEXT("Blend"), FLinearColor(static_cast<float>(Blend.X), static_cast<float>(Blend.Y), static_cast<float>(Blend.Z), static_cast<float>(Blend.W)));
}

void ALvProjectorActor::GiveFeedBack()
{
	if (!HeldKind.IsEmpty())
	{
		if (ULvScreenFeeds* Feeds = GetWorld() ? GetWorld()->GetSubsystem<ULvScreenFeeds>() : nullptr)
		{
			Feeds->GiveBack(HeldKind, HeldValue);
		}
		HeldKind.Reset();
		HeldValue.Reset();
	}
	Player = nullptr;
	Film = nullptr;
}

void ALvProjectorActor::Show(const FString& Kind, const FString& Value, float InLumens)
{
	Lumens = FMath::Clamp(InLumens, 0.0f, 200000.0f);
	if (Kind == Source && Value == SourceValue && Trouble.IsEmpty() && (Picture || Kind == TEXT("citp")) && Kind != TEXT("off"))
	{
		Apply();    // brighter or dimmer: a film is not started again for that
		return;
	}
	Source = Kind;
	SourceValue = Value;
	Trouble.Reset();
	GiveFeedBack();
	Picture = nullptr;
	SetActorTickEnabled(false);
	if (Kind == TEXT("off"))
	{
		Apply();
		return;
	}
	if (Kind == TEXT("picture"))
	{
		if (UTexture2D* Still = FPaths::FileExists(Value) ? FImageUtils::ImportFileAsTexture2D(Value) : nullptr)
		{
			Picture = Still;
			Apply();
			return;
		}
		Trouble = FString::Printf(TEXT("the picture %s cannot be read"), *FPaths::GetCleanFilename(Value));
	}
	else if (Kind == TEXT("film") || Kind == TEXT("ndi"))
	{
		ULvScreenFeeds* Feeds = GetWorld() ? GetWorld()->GetSubsystem<ULvScreenFeeds>() : nullptr;
		UMediaPlayer* Playing = nullptr;
		UMediaTexture* Shown = nullptr;
		if (UTexture* Exact = Feeds && Kind == TEXT("film") ? Feeds->TakeFilm(Value) : nullptr)    // for a video rendered frame by frame
		{
			HeldKind = Kind;
			HeldValue = Value;
			Picture = Exact;
			Apply();
			return;
		}
		if (Feeds && Feeds->Take(Kind, Value, Playing, Shown))
		{
			Player = Playing;
			Film = Shown;
			HeldKind = Kind;
			HeldValue = Value;
			Picture = Film;
			Apply();
			return;
		}
		Trouble = Kind == TEXT("ndi") ? FString::Printf(TEXT("the NDI stream %s cannot be opened"), *Value)
			: FString::Printf(TEXT("the film %s cannot be opened"), *FPaths::GetCleanFilename(Value));
	}
	else if (Kind == TEXT("citp"))
	{
		ULvScreenFeeds* Feeds = GetWorld() ? GetWorld()->GetSubsystem<ULvScreenFeeds>() : nullptr;
		if (Feeds && Feeds->TakeStream(Value))
		{
			HeldKind = Kind;
			HeldValue = Value;
			Picture = Feeds->StreamPicture(Value);
			SetActorTickEnabled(true);
			Apply();
			return;
		}
		Trouble = FString::Printf(TEXT("the media server stream %s cannot be received"), *Value);
	}
	else if (Kind == TEXT("view"))
	{
		ULvScreenFeeds* Feeds = GetWorld() ? GetWorld()->GetSubsystem<ULvScreenFeeds>() : nullptr;
		if (UTexture* Seen = Feeds ? Feeds->TakeView(Value) : nullptr)
		{
			HeldKind = Kind;
			HeldValue = Value;
			Picture = Seen;
			Apply();
			return;
		}
		Trouble = FString::Printf(TEXT("\"%s\" is no stored view"), *Value);
	}
	else if (Kind != TEXT("pattern"))
	{
		Trouble = FString::Printf(TEXT("\"%s\" is not something a projector can show"), *Kind);
	}
	Picture = ALvScreenActor::MakeTestPattern(this, Aspect);
	Apply();
}

void ALvProjectorActor::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	const ULvScreenFeeds* Feeds = Source == TEXT("citp") && GetWorld() ? GetWorld()->GetSubsystem<ULvScreenFeeds>() : nullptr;
	UTexture2D* Now = Feeds ? Feeds->StreamPicture(SourceValue) : nullptr;
	if (Feeds && Now != Picture)
	{
		Picture = Now;
		Apply();
	}
}

FString ALvProjectorActor::Describe() const
{
	if (!Trouble.IsEmpty())
	{
		return FString::Printf(TEXT("test pattern, because %s"), *Trouble);
	}
	if (Source == TEXT("citp"))
	{
		return Picture ? FString::Printf(TEXT("media server stream %s, %.0f by %.0f"), *SourceValue, Picture->GetSurfaceWidth(), Picture->GetSurfaceHeight())
			: FString::Printf(TEXT("media server stream %s, nothing arriving yet"), *SourceValue);
	}
	if (Source == TEXT("off") || !Picture)
	{
		return TEXT("off");
	}
	if (Source == TEXT("view"))
	{
		return FString::Printf(TEXT("camera at view %s"), *SourceValue);
	}
	if (Source == TEXT("film") || Source == TEXT("ndi"))
	{
		if (Player && Player->HasError())
		{
			return FString::Printf(TEXT("%s %s: it could not be played"), *Source, *SourceValue);
		}
		const FIntPoint Size = Player ? Player->GetVideoTrackDimensions(INDEX_NONE, INDEX_NONE) : FIntPoint::ZeroValue;
		return Size.X > 0 ? FString::Printf(TEXT("%s %s, %d by %d"), *Source, *FPaths::GetCleanFilename(SourceValue), Size.X, Size.Y)
			: FString::Printf(TEXT("%s %s, opening"), *Source, *FPaths::GetCleanFilename(SourceValue));
	}
	if (Source == TEXT("picture"))
	{
		return FString::Printf(TEXT("picture %s, %.0f by %.0f"), *FPaths::GetCleanFilename(SourceValue), Picture->GetSurfaceWidth(), Picture->GetSurfaceHeight());
	}
	return TEXT("test pattern");
}

bool ALvProjectorActor::IsSettled() const
{
	if (Source == TEXT("citp") && Trouble.IsEmpty())
	{
		return Picture != nullptr;
	}
	if (!Trouble.IsEmpty() || !Player || (Source != TEXT("film") && Source != TEXT("ndi")))
	{
		return true;
	}
	if (Player->HasError() || (!Player->IsPreparing() && !Player->IsBuffering() && Player->GetUrl().IsEmpty()))
	{
		return true;
	}
	return Player->IsPlaying() && Player->GetVideoTrackDimensions(INDEX_NONE, INDEX_NONE).X > 0;
}

void ALvProjectorActor::EndPlay(const EEndPlayReason::Type Reason)
{
	GiveFeedBack();
	Super::EndPlay(Reason);
}
