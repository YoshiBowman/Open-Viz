#include "LvMirrors.h"

#include "Components/PointLightComponent.h"
#include "Components/SpotLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture2D.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "LvFixtureActor.h"
#include "LvFixtureLibrary.h"
#include "LvGate.h"
#include "LvSceneryActor.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialInterface.h"
#include "Misc/ScopeExit.h"
#include "vizcore/pieces.h"

DEFINE_LOG_CATEGORY_STATIC(LogLvMirrors, Log, All);

namespace LvMirrors
{
	constexpr int32 kPlaces = ALvFixtureActor::kShadeCount;
	constexpr int32 kPlacesPerFrame = 6;
	constexpr int32 kMostBounces = 48;          // beams thrown back at once, the brightest first
	constexpr int32 kMostBallBeams = 6;         // beams on mirror balls: each has a light and a picture of its own
	constexpr int32 kMostMirrorRays = 900;            // small beams drawn in haze
	constexpr double kGlass = 0.9;              // how much of the light a mirror gives back
	constexpr double kMirrorFar = 6000.0;             // as far as fixtures' lights reach
	constexpr int32 kDotsWide = 1024;           // the picture of all directions: a third of a degree a point
	constexpr int32 kDotsHigh = 512;

	FVector Reflect(const FVector& Way, const FVector& Normal)
	{
		return Way - Normal * (2.0 * FVector::DotProduct(Way, Normal));
	}

	/** A flat mirror's glass where it stands now. */
	struct FGlass
	{
		FVector Middle, Normal, Across, Up;
		double HalfWidth, HalfHeight;

		FGlass(const FLvMirror& Mirror, const FTransform& Place)
			: Middle(Place.TransformPosition(Mirror.Middle)), Normal(Place.TransformVectorNoScale(Mirror.Normal)),
			  Across(Place.TransformVectorNoScale(Mirror.Across)), Up(Place.TransformVectorNoScale(Mirror.Up)),
			  HalfWidth(Mirror.HalfWidth), HalfHeight(Mirror.HalfHeight)
		{
		}

		/** The place on the glass nearest to one in its plane. */
		FVector Nearest(const FVector& Point) const
		{
			const FVector From = Point - Middle;
			return Middle + Across * FMath::Clamp(FVector::DotProduct(From, Across), -HalfWidth * 0.98, HalfWidth * 0.98)
				+ Up * FMath::Clamp(FVector::DotProduct(From, Up), -HalfHeight * 0.98, HalfHeight * 0.98);
		}

		bool Holds(const FVector& Point) const
		{
			const FVector From = Point - Middle;
			return FMath::Abs(FVector::DotProduct(From, Across)) <= HalfWidth && FMath::Abs(FVector::DotProduct(From, Up)) <= HalfHeight;
		}
	};

	/** The two directions across a beam that the beam materials count their nineteen places from. */
	void Directions(const FVector& Along, FVector& OutY, FVector& OutZ)
	{
		const FVector Reference = FMath::Abs(Along.X) > 0.999 ? FVector(0.0, 0.0, 1.0) : FVector(1.0, 0.0, 0.0);
		OutY = FVector::CrossProduct(Reference, Along).GetSafeNormal();
		OutZ = FVector::CrossProduct(Along, OutY);
	}
}
using namespace LvMirrors;

struct ULvMirrorSubsystem::FBounce
{
	TWeakObjectPtr<USpotLightComponent> Light;
	TWeakObjectPtr<UStaticMeshComponent> Cone;
	int32 Gate = INDEX_NONE;
	bool bShaped = false;          // it wears a gate's materials
	FLvGateLook Look;
	float Reach[kPlaces] = {};
	int32 Next = 0;
	bool bFelt = false;
	float Seen = -1.0f;            // how much of the mirror the lens can see, 0 to 1; below 0 not looked yet
	// What it is to be this frame.
	bool bWantsShape = false;
	FLvGateLook Wanted;
};

struct ULvMirrorSubsystem::FBallBeam
{
	TWeakObjectPtr<UPointLightComponent> Light;
	TWeakObjectPtr<UMaterialInstanceDynamic> Function;
	TWeakObjectPtr<UTexture2D> Dots;
	TArray<float> Lengths;         // per tile: how far its beam gets, from the ball; 0 not felt yet
	float Seen = -1.0f;
};

void ULvMirrorSubsystem::Add(ALvSceneryActor* Actor, UStaticMeshComponent* Mesh, const viz::SetPiece& Piece)
{
	if (!Actor)
	{
		return;
	}
	// The core's metres, Y the other way: as the piece's mesh is brought across.
	auto Across = [](const double In[3], double Scale) { return FVector(In[0] * Scale, -In[1] * Scale, In[2] * Scale); };
	const TSharedPtr<FLvMirror> Mirror = MakeShared<FLvMirror>();
	Mirror->Mesh = Mesh;
	if (Piece.kind == "ball")
	{
		Mirror->bBall = true;
		Mirror->Radius = viz::mirror_ball_radius(Piece) * 100.0;
		Mirror->Middle = FVector(0.0, 0.0, Mirror->Radius);
		Mirror->Spin = -Piece.spin * 6.0;    // turns a minute anticlockwise from above; yaw runs clockwise
		for (const viz::MirrorTile& Tile : viz::mirror_tiles(Piece))
		{
			Mirror->Tiles.Add(Across(Tile.normal, 1.0));
			Mirror->Areas.Add(Tile.width * Tile.height * 1e4);
		}
	}
	else
	{
		const viz::MirrorFace Face = viz::mirror_face(Piece);
		Mirror->Middle = Across(Face.middle, 100.0);
		Mirror->Normal = Across(Face.normal, 1.0);
		Mirror->Across = Across(Face.across, 1.0);
		Mirror->Up = Across(Face.up, 1.0);
		Mirror->HalfWidth = Face.half_width * 100.0;
		Mirror->HalfHeight = Face.half_height * 100.0;
	}
	Actor->Mirror = Mirror;
	Mirrors.AddUnique(Actor);
}

AActor* ULvMirrorSubsystem::GetHolder()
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
			Holder->SetActorLabel(TEXT("Reflections"), false);
			Holder->SetFolderPath(FName(TEXT("Scenery")));
#endif
		}
	}
	return Holder;
}

TSharedPtr<ULvMirrorSubsystem::FBounce> ULvMirrorSubsystem::MakeBounce()
{
	if (SpareBounces.Num() > 0)
	{
		const TSharedPtr<FBounce> Spare = SpareBounces.Pop(EAllowShrinking::No);
		Spare->bFelt = false;
		Spare->Seen = -1.0f;
		return Spare;
	}
	AActor* Owner = GetHolder();
	ULvFixtureLibrary* Library = ULvFixtureLibrary::Get();
	UStaticMesh* ConeMesh = Library ? Library->GetBeamCone() : nullptr;
	if (!Owner)
	{
		return nullptr;
	}
	const TSharedPtr<FBounce> Made = MakeShared<FBounce>();
	USpotLightComponent* Light = NewObject<USpotLightComponent>(Owner);
#if WITH_EDITORONLY_DATA
	Light->bVisualizeComponent = false;
#endif
	Light->SetMobility(EComponentMobility::Movable);
	Light->SetIntensityUnits(ELightUnits::Candelas);
	Light->SetIntensity(0.0f);
	Light->SetAttenuationRadius(static_cast<float>(kMirrorFar));
	Light->SetCastShadows(false);    // the glass and what is behind it stand between this light and the stage
	Light->SetVolumetricScatteringIntensity(0.0f);
	Light->SetupAttachment(Owner->GetRootComponent());
	Light->RegisterComponent();
	Owner->AddInstanceComponent(Light);
	Made->Light = Light;
	if (ConeMesh)
	{
		UStaticMeshComponent* Cone = NewObject<UStaticMeshComponent>(Owner);
		Cone->SetMobility(EComponentMobility::Movable);
		Cone->SetStaticMesh(ConeMesh);
		Cone->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Cone->SetCastShadow(false);
		Cone->SetReceivesDecals(false);
		Cone->bAffectDynamicIndirectLighting = false;
		Cone->bAffectDistanceFieldLighting = false;
		Cone->SetVisibility(false);
		Cone->SetupAttachment(Owner->GetRootComponent());
		Cone->RegisterComponent();
		Cone->SetMaterial(0, Library->GetShadowBeam());    // the plain beam's material does not know where the glass is
		Owner->AddInstanceComponent(Cone);
		Made->Cone = Cone;
	}
	return Made;
}

void ULvMirrorSubsystem::DropBounce(FBounce& Bounce)
{
	if (USpotLightComponent* Light = Bounce.Light.Get())
	{
		Light->SetIntensity(0.0f);
	}
	if (UStaticMeshComponent* Cone = Bounce.Cone.Get())
	{
		Cone->SetVisibility(false);
	}
	if (Bounce.bShaped)
	{
		if (ULvGateSubsystem* Gates = GetWorld() ? GetWorld()->GetSubsystem<ULvGateSubsystem>() : nullptr)
		{
			Gates->Release(Bounce.Gate);
		}
		Bounce.Gate = INDEX_NONE;
		Bounce.bShaped = false;
		if (USpotLightComponent* Light = Bounce.Light.Get())
		{
			Light->SetLightFunctionMaterial(nullptr);
		}
		ULvFixtureLibrary* Library = ULvFixtureLibrary::Get();
		if (UStaticMeshComponent* Cone = Bounce.Cone.Get(); Cone && Library)
		{
			Cone->SetMaterial(0, Library->GetShadowBeam());
		}
	}
}

TSharedPtr<ULvMirrorSubsystem::FBallBeam> ULvMirrorSubsystem::MakeBallBeam()
{
	if (SpareBallBeams.Num() > 0)
	{
		const TSharedPtr<FBallBeam> Spare = SpareBallBeams.Pop(EAllowShrinking::No);
		Spare->Lengths.Reset();
		Spare->Seen = -1.0f;
		return Spare;
	}
	AActor* Owner = GetHolder();
	UMaterialInterface* Base = LoadObject<UMaterialInterface>(nullptr, TEXT("/LightingVisualizer/Materials/M_LvMirrorBall.M_LvMirrorBall"));
	if (!Owner || !Base)
	{
		if (!bWarned)
		{
			bWarned = true;
			UE_LOG(LogLvMirrors, Warning, TEXT("M_LvMirrorBall is missing (tools/build_materials.py builds it): mirror balls throw nothing back"));
		}
		return nullptr;
	}
	const TSharedPtr<FBallBeam> Made = MakeShared<FBallBeam>();
	UTexture2D* Dots = UTexture2D::CreateTransient(kDotsWide, kDotsHigh, PF_G8);
	if (!Dots || !Dots->GetPlatformData() || Dots->GetPlatformData()->Mips.Num() == 0)
	{
		return nullptr;
	}
	Dots->SRGB = false;
	Dots->NeverStream = true;
	Dots->Filter = TF_Bilinear;
	Dots->AddressX = TA_Wrap;
	Dots->AddressY = TA_Clamp;
	void* Data = Dots->GetPlatformData()->Mips[0].BulkData.Lock(LOCK_READ_WRITE);
	FMemory::Memzero(Data, kDotsWide * kDotsHigh);
	Dots->GetPlatformData()->Mips[0].BulkData.Unlock();
	Dots->UpdateResource();
	UMaterialInstanceDynamic* Function = UMaterialInstanceDynamic::Create(Base, this);
	Function->SetTextureParameterValue(TEXT("Dots"), Dots);
	Kept.Add(Dots);
	Kept.Add(Function);

	UPointLightComponent* Light = NewObject<UPointLightComponent>(Owner);
#if WITH_EDITORONLY_DATA
	Light->bVisualizeComponent = false;
#endif
	Light->SetMobility(EComponentMobility::Movable);
	Light->SetIntensityUnits(ELightUnits::Candelas);
	Light->SetIntensity(0.0f);
	Light->SetAttenuationRadius(static_cast<float>(kMirrorFar));
	Light->SetCastShadows(false);
	Light->SetVolumetricScatteringIntensity(0.0f);
	Light->SetupAttachment(Owner->GetRootComponent());
	Light->SetRelativeRotation(FRotator(90.0, 0.0, 0.0));    // its X axis up: the picture's poles are the ceiling and the floor under the ball
	Light->RegisterComponent();
	Light->SetLightFunctionMaterial(Function);
	Owner->AddInstanceComponent(Light);
	Made->Light = Light;
	Made->Function = Function;
	Made->Dots = Dots;
	return Made;
}

void ULvMirrorSubsystem::DropBallBeam(FBallBeam& Beam)
{
	if (UPointLightComponent* Light = Beam.Light.Get())
	{
		Light->SetIntensity(0.0f);
	}
}

bool ULvMirrorSubsystem::Clear(const FVector& From, const FVector& To, const AActor* Fixture, const AActor* Mirror) const
{
	FCollisionQueryParams Query(SCENE_QUERY_STAT(LvMirror), false, Fixture);
	Query.AddIgnoredActor(Mirror);
	FHitResult Hit;
	return !GetWorld()->LineTraceSingleByChannel(Hit, From, To, ECC_Visibility, Query);
}

void ULvMirrorSubsystem::Tick(float DeltaTime)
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
	Mirrors.RemoveAllSwap([](const TWeakObjectPtr<ALvSceneryActor>& Mirror) { return !Mirror.IsValid(); });

	// Which beams reach which mirrors, by how much light: the cone against the ball round the mirror.
	struct FFound
	{
		FPair Pair;
		double Light = 0.0;
	};
	TArray<FFound> Flat;
	TArray<FFound> Round;
	if (Mirrors.Num() > 0)
	{
		for (TActorIterator<ALvFixtureActor> Each(World); Each; ++Each)
		{
			ALvFixtureActor* Fixture = *Each;
			if (Fixture->IsHidden() || Fixture->GetLitBeamCount() == 0)
			{
				continue;
			}
			for (int32 Index = 0; Index < Fixture->GetBeamSlots(); ++Index)
			{
				FLvLitBeam Beam;
				if (!Fixture->GetLitBeam(Index, Beam))
				{
					continue;
				}
				const FVector Along = Beam.Light.GetUnitAxis(EAxis::X);
				for (const TWeakObjectPtr<ALvSceneryActor>& Kept_ : Mirrors)
				{
					ALvSceneryActor* Actor = Kept_.Get();
					const FLvMirror& Mirror = *Actor->Mirror;
					if (Actor->IsHidden())
					{
						continue;
					}
					const FVector Middle = Actor->GetActorTransform().TransformPosition(Mirror.Middle);
					const double Size = Mirror.bBall ? Mirror.Radius : FMath::Sqrt(FMath::Square(Mirror.HalfWidth) + FMath::Square(Mirror.HalfHeight));
					const FVector To = Middle - Beam.Apex;
					const double Distance = To.Size();
					if (Distance <= Size + Beam.Back || Distance > kMirrorFar)
					{
						continue;
					}
					const double Off = FMath::Acos(FMath::Clamp(FVector::DotProduct(To, Along) / Distance, -1.0, 1.0));
					if (Off - FMath::Asin(FMath::Min(Size / Distance, 1.0)) > FMath::DegreesToRadians(static_cast<double>(Beam.Outer)))
					{
						continue;
					}
					if (!Mirror.bBall)
					{
						const FVector Normal = Actor->GetActorTransform().TransformVectorNoScale(Mirror.Normal);
						if (FVector::DotProduct(Beam.Apex + Along * Beam.Back - Middle, Normal) < 1.0)
						{
							continue;    // it stands behind the glass
						}
					}
					FFound& Added = (Mirror.bBall ? Round : Flat).AddDefaulted_GetRef();
					Added.Pair = {Fixture, Index, Actor};
					Added.Light = Beam.Candela / FMath::Square(Distance);
				}
			}
		}
	}
	auto Brightest = [](TArray<FFound>& Found, int32 Most)
	{
		if (Found.Num() > Most)
		{
			Found.Sort([](const FFound& One, const FFound& Other) { return One.Light > Other.Light; });
			Found.SetNum(Most);
		}
		TArray<FPair> Pairs;
		for (const FFound& One : Found)
		{
			Pairs.Add(One.Pair);
		}
		return Pairs;
	};
	DrawFlat(Brightest(Flat, kMostBounces), DeltaTime);

	// The balls turn whether or not anything lights them.
	for (const TWeakObjectPtr<ALvSceneryActor>& Each : Mirrors)
	{
		FLvMirror& Mirror = *Each->Mirror;
		if (Mirror.bBall && Mirror.Spin != 0.0)
		{
			Mirror.Turned = FMath::Fmod(Mirror.Turned + Mirror.Spin * DeltaTime, 360.0);
			if (UStaticMeshComponent* Mesh = Mirror.Mesh.Get())
			{
				Mesh->SetRelativeRotation(FRotator(0.0, Mirror.Turned, 0.0));
			}
		}
	}
	DrawBalls(Brightest(Round, kMostBallBeams), DeltaTime);
}

void ULvMirrorSubsystem::DrawFlat(const TArray<FPair>& Pairs, float DeltaTime)
{
	// Those whose beam has gone elsewhere.
	TSet<FPair> Wanted(Pairs);
	for (auto Each = Bounces.CreateIterator(); Each; ++Each)
	{
		if (!Wanted.Contains(Each.Key()))
		{
			DropBounce(*Each.Value());
			SpareBounces.Add(Each.Value());
			Each.RemoveCurrent();
		}
	}
	TArray<TSharedPtr<FBounce>> Changed;
	const FVector2D* Places = ALvFixtureActor::GetShadePlaces();
	for (const FPair& Pair : Pairs)
	{
		const ALvFixtureActor* Fixture = Pair.Fixture.Get();
		const ALvSceneryActor* Actor = Pair.Mirror.Get();
		FLvLitBeam Beam;
		if (!Fixture->GetLitBeam(Pair.Beam, Beam))
		{
			continue;
		}
		const FGlass Glass(*Actor->Mirror, Actor->GetActorTransform());
		const FVector Along = Beam.Light.GetUnitAxis(EAxis::X);
		const double Height = FVector::DotProduct(Beam.Apex - Glass.Middle, Glass.Normal);    // the apex in front of the glass

		// The beam as the mirror shows it: from behind the glass, left and right traded so that its frame is again one a light can have.
		const FVector Apex = Beam.Apex - Glass.Normal * (2.0 * Height);
		const FVector Way = Reflect(Along, Glass.Normal);
		const FVector WayY = -Reflect(Beam.Light.GetUnitAxis(EAxis::Y), Glass.Normal);
		const FVector WayZ = Reflect(Beam.Light.GetUnitAxis(EAxis::Z), Glass.Normal);

		// The mirror's outline across that beam, in cone radii: which of its edges cut the beam.
		struct FEdge
		{
			FVector2D Out;
			double Distance;
		};
		TArray<FEdge, TInlineAllocator<4>> Edges;
		bool bMisses = false;
		bool bAhead = true;
		FVector2D Corners[4];
		for (int32 Corner = 0; Corner < 4; ++Corner)
		{
			const double Right = Corner == 1 || Corner == 2 ? 1.0 : -1.0;
			const double Top = Corner >= 2 ? 1.0 : -1.0;
			const FVector From = Glass.Middle + Glass.Across * (Glass.HalfWidth * Right) + Glass.Up * (Glass.HalfHeight * Top) - Apex;
			const double Ahead = FVector::DotProduct(From, Way);
			bAhead = bAhead && Ahead > 1.0;
			Corners[Corner] = FVector2D(FVector::DotProduct(From, WayY), FVector::DotProduct(From, WayZ)) / (FMath::Max(Ahead, 1.0) * Beam.TanHalf);
		}
		if (bAhead)
		{
			const FVector2D Centre = (Corners[0] + Corners[1] + Corners[2] + Corners[3]) * 0.25;
			for (int32 Side = 0; Side < 4; ++Side)
			{
				const FVector2D One = Corners[Side];
				const FVector2D Run = (Corners[(Side + 1) % 4] - One).GetSafeNormal();
				FVector2D Out(Run.Y, -Run.X);
				if (FVector2D::DotProduct(Out, Centre - One) > 0.0)
				{
					Out = -Out;
				}
				const double Distance = FVector2D::DotProduct(Out, One);
				bMisses = bMisses || Distance <= -1.0;
				if (Distance < 1.0)
				{
					Edges.Add({Out, Distance});
				}
			}
		}

		// How much of the mirror the lens sees, felt at places of the mirror that the beam reaches and at places of the beam that reach the mirror.
		TSharedPtr<FBounce>& Slot = Bounces.FindOrAdd(Pair);
		if (!Slot)
		{
			Slot = MakeBounce();
		}
		if (!Slot || !Slot->Light.IsValid())
		{
			Bounces.Remove(Pair);
			continue;
		}
		FBounce& Bounce = *Slot;
		const FVector Lens = Beam.Apex + Along * Beam.Back;
		if (!bMisses && (Bounce.Seen < 0.0f || (Frame + static_cast<uint32>(Pair.Beam)) % 3 == 0))
		{
			TArray<FVector, TInlineAllocator<16>> Points;
			for (int32 Across = -1; Across <= 1; ++Across)
			{
				for (int32 High = -1; High <= 1; ++High)
				{
					const FVector Point = Glass.Middle + Glass.Across * (Glass.HalfWidth * 0.7 * Across) + Glass.Up * (Glass.HalfHeight * 0.7 * High);
					const FVector From = Point - Beam.Apex;
					const double Ahead = FVector::DotProduct(From, Along);
					if (Ahead > Beam.Back && (From - Along * Ahead).Size() < Ahead * Beam.TanHalf)
					{
						Points.Add(Point);
					}
				}
			}
			for (int32 Place = 0; Place < 7; ++Place)
			{
				const FVector Ray = Along + (Beam.Light.GetUnitAxis(EAxis::Y) * Places[Place].X + Beam.Light.GetUnitAxis(EAxis::Z) * Places[Place].Y) * Beam.TanHalf;
				const double Toward = -FVector::DotProduct(Ray, Glass.Normal);
				if (Toward > 1e-6)
				{
					const FVector Point = Beam.Apex + Ray * (Height / Toward);
					if (Glass.Holds(Point))
					{
						Points.Add(Point);
					}
				}
			}
			int32 See = 0;
			for (const FVector& Point : Points)
			{
				See += Clear(Lens, Point + Glass.Normal, Fixture, Actor) ? 1 : 0;
			}
			const float Share = Points.Num() > 0 ? static_cast<float>(See) / Points.Num() : 0.0f;
			Bounce.Seen = Bounce.Seen < 0.0f ? Share : FMath::Lerp(Bounce.Seen, Share, FMath::Clamp(DeltaTime * 30.0f, 0.0f, 1.0f));
		}
		const float Candela = bMisses ? 0.0f : static_cast<float>(Beam.Candela * kGlass) * FMath::Max(Bounce.Seen, 0.0f);

		// What shapes it: what is in the beam's own path, mirrored; and where the mirror cuts the beam, its
		// outline as four blades, unless the fixture has blades of its own in or a prism (whose copies would each be cut).
		bool bOutlined = false;
		Bounce.bWantsShape = Beam.Look != nullptr;
		if (Beam.Look)
		{
			Bounce.Wanted = Beam.Look->Mirrored();
		}
		if (Edges.Num() > 0)
		{
			bool bFree = true;
			double Spread = 1.0, Widen = 1.0;
			if (Beam.Look)
			{
				for (int32 Blade = 0; Blade < 4; ++Blade)
				{
					bFree = bFree && Beam.Look->Values[FLvGateLook::Blade0 + Blade][2] >= 1.5f;
				}
				bFree = bFree && Beam.Look->Values[FLvGateLook::Shape2][2] < 0.5f;
				Spread = Beam.Look->Values[FLvGateLook::Shape][3];
				Widen = Beam.Look->Values[FLvGateLook::Shape2][1];
			}
			else
			{
				Bounce.Wanted = FLvGateLook();
				Bounce.Wanted.Set(FLvGateLook::Shape, 4.0, 0.015, 0.0, 1.0);
				Bounce.Wanted.Set(FLvGateLook::Shape2, FMath::RoundToDouble(Beam.Core * 64.0) / 64.0, 1.0, 0.0, 0.0);
				Bounce.bWantsShape = true;
			}
			if (bFree)
			{
				bOutlined = true;
				for (int32 Blade = 0; Blade < Edges.Num(); ++Blade)
				{
					Bounce.Wanted.Set(FLvGateLook::Blade0 + Blade, FMath::RoundToDouble(Edges[Blade].Out.X * 256.0) / 256.0, FMath::RoundToDouble(Edges[Blade].Out.Y * 256.0) / 256.0,
						FMath::RoundToDouble(Edges[Blade].Distance * Spread / Widen * 128.0) / 128.0, 0.0);
				}
			}
		}
		if (Bounce.bWantsShape != Bounce.bShaped || (Bounce.bWantsShape && Bounce.Look != Bounce.Wanted))
		{
			Changed.Add(Slot);
		}

		USpotLightComponent* Light = Bounce.Light.Get();
		const FQuat Turn = FMatrix(Way, WayY, WayZ, FVector::ZeroVector).ToQuat();
		const FVector LightAt = Beam.Light.GetLocation() - Glass.Normal * (2.0 * FVector::DotProduct(Beam.Light.GetLocation() - Glass.Middle, Glass.Normal));
		Light->SetWorldLocationAndRotation(LightAt, Turn);
		Light->SetOuterConeAngle(Beam.Outer);
		Light->SetInnerConeAngle(Bounce.bWantsShape ? Beam.Outer : Beam.Inner);
		Light->SetLightColor(Beam.Color, false);
		Light->SetIntensity(Candela);

		UStaticMeshComponent* Cone = Bounce.Cone.Get();
		if (!Cone)
		{
			continue;
		}
		const bool bShow = Beam.bCone && Candela > 0.0f;
		Cone->SetVisibility(bShow);
		if (!bShow)
		{
			continue;
		}
		// How far it gets, felt from the glass on as a fixture's beam is felt along from its lens.
		FVector AcrossY, AcrossZ;
		Directions(Way, AcrossY, AcrossZ);
		FCollisionQueryParams Query(SCENE_QUERY_STAT(LvMirrorThrow), false, Actor);
		const double Furthest = Beam.Back + kMirrorFar;
		auto Feel = [&](int32 Place) -> float
		{
			// A step of one along the beam for every step of this, as a fixture's beam is felt along.
			FVector Ray = Way + (AcrossY * Places[Place].X + AcrossZ * Places[Place].Y) * Beam.TanHalf;
			const double Toward = FVector::DotProduct(Ray, Glass.Normal);
			double Begins = Toward > 1e-6 ? Height / Toward : Furthest;
			if (Begins >= Furthest || !Glass.Holds(Apex + Ray * Begins))
			{
				if (!bOutlined && Edges.Num() > 0)
				{
					return 0.0f;    // no glass there to throw it back
				}
				// Beside the glass the outline cuts the beam; what is asked is how far the light next to it gets.
				// (Going on from there itself might start under the floor the mirror stands on.)
				const FVector To = Glass.Nearest(Begins >= Furthest ? Glass.Middle : Apex + Ray * Begins) - Apex;
				Begins = FMath::Max(FVector::DotProduct(To, Way), 1.0);
				Ray = To / Begins;
			}
			FHitResult Hit;
			if (GetWorld()->LineTraceSingleByChannel(Hit, Apex + Ray * (Begins + 1.0), Apex + Ray * Furthest, ECC_Visibility, Query))
			{
				return static_cast<float>(FVector::DotProduct(Hit.ImpactPoint - Apex, Way) + 4.0);
			}
			return static_cast<float>(Furthest);
		};
		Bounce.Reach[0] = Feel(0);
		const int32 Felt = Bounce.bFelt ? kPlacesPerFrame : kPlaces - 1;
		for (int32 Step = 0; Step < Felt; ++Step)
		{
			const int32 Place = 1 + Bounce.Next;
			Bounce.Next = (Bounce.Next + 1) % (kPlaces - 1);
			Bounce.Reach[Place] = Feel(Place);
		}
		Bounce.bFelt = true;
		float Length = 1.0f;
		for (const float Reach : Bounce.Reach)
		{
			Length = FMath::Max(Length, Reach);
		}
		const double Radius = Length * Beam.TanHalf;
		Cone->SetWorldLocationAndRotation(Apex, Turn);
		Cone->SetWorldScale3D(FVector(Length, Radius, Radius));
		Cone->SetCustomPrimitiveDataVector4(0, FVector4(Beam.ConeColor.R, Beam.ConeColor.G, Beam.ConeColor.B, Candela));
		Cone->SetCustomPrimitiveDataVector4(4, FVector4(Beam.Back, Beam.Core, Beam.Haze, Beam.Drift));
		float Shares[20];
		for (int32 Place = 0; Place < kPlaces; ++Place)
		{
			Shares[Place] = FMath::Clamp(Bounce.Reach[Place] / Length, 0.0f, 1.0f);
		}
		Shares[19] = 1.0f;
		for (int32 Group = 0; Group < 5; ++Group)
		{
			Cone->SetCustomPrimitiveDataVector4(8 + Group * 4, FVector4(Shares[Group * 4], Shares[Group * 4 + 1], Shares[Group * 4 + 2], Shares[Group * 4 + 3]));
		}
		Cone->SetCustomPrimitiveDataVector4(28, FVector4(Glass.Normal.X, Glass.Normal.Y, Glass.Normal.Z, Height));
	}

	// New looks: all given back first, then all taken, so that a look that changes every frame keeps its materials.
	ULvGateSubsystem* Gates = GetWorld()->GetSubsystem<ULvGateSubsystem>();
	ULvFixtureLibrary* Library = ULvFixtureLibrary::Get();
	if (!Gates || !Library)
	{
		return;
	}
	for (const TSharedPtr<FBounce>& Bounce : Changed)
	{
		if (Bounce->bShaped)
		{
			Gates->Release(Bounce->Gate);
			Bounce->Gate = INDEX_NONE;
		}
	}
	for (const TSharedPtr<FBounce>& Bounce : Changed)
	{
		UMaterialInterface* Function = nullptr;
		UMaterialInterface* Wear = Library->GetShadowBeam();
		if (Bounce->bWantsShape)
		{
			UMaterialInterface* InHaze = nullptr;
			Bounce->Gate = Gates->Take(Bounce->Wanted, Function, InHaze);
			Wear = InHaze ? InHaze : Wear;
			Bounce->Look = Bounce->Wanted;
		}
		Bounce->bShaped = Bounce->bWantsShape;
		if (USpotLightComponent* Light = Bounce->Light.Get(); Light && Light->LightFunctionMaterial != Function)
		{
			Light->SetLightFunctionMaterial(Function);
		}
		if (UStaticMeshComponent* Cone = Bounce->Cone.Get(); Cone && Cone->GetMaterial(0) != Wear)
		{
			Cone->SetMaterial(0, Wear);
		}
	}
}

bool ULvMirrorSubsystem::TileThrows(const FVector& Tile, double AreaCm2, const FVector& BallMiddle, double Radius, const FLvLitBeam& Beam, double LensRadius,
                                    FVector& OutFrom, FVector& OutDirection, double& OutTan, double& OutCandela)
{
	OutFrom = BallMiddle + Tile * Radius;
	const FVector Back = Beam.Apex - OutFrom;
	const double Distance = Back.Size();
	const FVector ToLight = Back / FMath::Max(Distance, 1.0);
	const double Facing = FVector::DotProduct(ToLight, Tile);
	if (Facing <= 0.02 || Distance <= Beam.Back + 1.0)
	{
		return false;
	}
	// Where the tile is across the beam, and how bright the beam is there.
	const FVector Along = Beam.Light.GetUnitAxis(EAxis::X);
	const double Ahead = -FVector::DotProduct(Back, Along);
	if (Ahead <= Beam.Back)
	{
		return false;
	}
	const double Across = (Back + Along * Ahead).Size() / (Ahead * Beam.TanHalf);
	const double Bright = 1.0 - FMath::SmoothStep(static_cast<double>(Beam.Core), 1.0, Across);
	if (Bright <= 0.0)
	{
		return false;
	}
	OutDirection = Tile * (2.0 * Facing) - ToLight;
	// A small flat mirror shows the lens as large as it looks from there: the beam it throws opens by that much.
	OutTan = FMath::Max(LensRadius / (Distance - Beam.Back), 0.0035);
	const double Lumens = Beam.Candela * Bright * AreaCm2 * Facing / FMath::Square(Distance);
	OutCandela = Lumens * kGlass / (UE_DOUBLE_PI * OutTan * OutTan);
	return true;
}

void ULvMirrorSubsystem::DrawBalls(const TArray<FPair>& Pairs, float DeltaTime)
{
	UWorld* World = GetWorld();
	ULvGateSubsystem* Gates = World->GetSubsystem<ULvGateSubsystem>();
	TSet<FPair> Wanted(Pairs);
	for (auto Each = BallBeams.CreateIterator(); Each; ++Each)
	{
		if (!Wanted.Contains(Each.Key()))
		{
			DropBallBeam(*Each.Value());
			SpareBallBeams.Add(Each.Value());
			Each.RemoveCurrent();
		}
	}
	TArray<FLvRay> Drawn;
	for (const FPair& Pair : Pairs)
	{
		const ALvFixtureActor* Fixture = Pair.Fixture.Get();
		const ALvSceneryActor* Actor = Pair.Mirror.Get();
		const FLvMirror& Mirror = *Actor->Mirror;
		FLvLitBeam Beam;
		if (!Fixture->GetLitBeam(Pair.Beam, Beam))
		{
			continue;
		}
		TSharedPtr<FBallBeam>& Slot = BallBeams.FindOrAdd(Pair);
		if (!Slot)
		{
			Slot = MakeBallBeam();
		}
		if (!Slot || !Slot->Light.IsValid() || !Slot->Dots.IsValid())
		{
			BallBeams.Remove(Pair);
			continue;
		}
		FBallBeam& Ball = *Slot;
		const FTransform Place = Actor->GetActorTransform();
		const FVector Middle = Place.TransformPosition(Mirror.Middle);
		const FQuat Turn = Place.GetRotation() * FQuat(FVector::ZAxisVector, FMath::DegreesToRadians(Mirror.Turned));
		if (Ball.Seen < 0.0f || Frame % 3 == 0)
		{
			// What of the ball the lens sees: its middle and its four sides, from where the lens is.
			const FVector Lens = Beam.Apex + Beam.Light.GetUnitAxis(EAxis::X) * Beam.Back;
			const FVector To = (Middle - Lens).GetSafeNormal();
			FVector SideY, SideZ;
			Directions(To, SideY, SideZ);
			const FVector Points[5] = {Middle, Middle + SideY * (Mirror.Radius * 0.7), Middle - SideY * (Mirror.Radius * 0.7), Middle + SideZ * (Mirror.Radius * 0.7), Middle - SideZ * (Mirror.Radius * 0.7)};
			int32 See = 0;
			for (const FVector& Point : Points)
			{
				See += Clear(Lens, Point, Fixture, Actor) ? 1 : 0;
			}
			const float Share = See / 5.0f;
			Ball.Seen = Ball.Seen < 0.0f ? Share : FMath::Lerp(Ball.Seen, Share, FMath::Clamp(DeltaTime * 30.0f, 0.0f, 1.0f));
		}
		Ball.Lengths.SetNumZeroed(Mirror.Tiles.Num());

		// Every tile's own small beam.
		struct FDot
		{
			FVector Way;
			double Tan, Candela;
		};
		TArray<FDot> Dots;
		double Most = 0.0;
		FCollisionQueryParams Query(SCENE_QUERY_STAT(LvMirrorBall), false, Actor);
		for (int32 Tile = 0; Tile < Mirror.Tiles.Num(); ++Tile)
		{
			FVector From, Way;
			double Tan = 0.0, Candela = 0.0;
			if (Ball.Seen <= 0.0f || !TileThrows(Turn.RotateVector(Mirror.Tiles[Tile]), Mirror.Areas[Tile], Middle, Mirror.Radius, Beam, Beam.LensRadius, From, Way, Tan, Candela))
			{
				Ball.Lengths[Tile] = 0.0f;
				continue;
			}
			Candela *= Ball.Seen;
			Dots.Add({Way, Tan, Candela});
			Most = FMath::Max(Most, Candela);
			if (!Beam.bCone)
			{
				continue;
			}
			if (Ball.Lengths[Tile] <= 0.0f || (static_cast<uint32>(Tile) + Frame) % 4 == 0)
			{
				FHitResult Hit;
				Ball.Lengths[Tile] = World->LineTraceSingleByChannel(Hit, From + Way * 2.0, From + Way * kMirrorFar, ECC_Visibility, Query) ? static_cast<float>(Hit.Distance + 2.0) : static_cast<float>(kMirrorFar);
			}
			const double Half = FMath::Sqrt(Mirror.Areas[Tile]) * 0.5;    // it leaves as wide as the tile
			const double Near = Half / Tan;
			Drawn.Add({From - Way * Near, Way, Near, Near + Ball.Lengths[Tile], Tan, Candela, Beam.ConeColor, Beam.Haze});
		}

		// The picture of all directions: a spot for each, as wide as it opens, brightest at the brightest.
		TArray<uint8>* Picture = new TArray<uint8>();
		Picture->SetNumZeroed(kDotsWide * kDotsHigh);
		UPointLightComponent* Light = Ball.Light.Get();
		const FTransform Frame_ = Light->GetComponentTransform();
		for (const FDot& Dot : Dots)
		{
			const FVector Way = Frame_.InverseTransformVectorNoScale(Dot.Way);
			// As the engine finds its place (LightFunctionAtlasCommon.usf): across from the light's Z round to its Y, down from its X.
			const double Down = FMath::Acos(FMath::Clamp(Way.X, -1.0, 1.0)) / UE_DOUBLE_PI * kDotsHigh;
			const double Round = (FMath::Atan2(Way.Y, Way.Z) + UE_DOUBLE_PI) / (2.0 * UE_DOUBLE_PI) * kDotsWide;
			const double Points = FMath::Atan(Dot.Tan) / UE_DOUBLE_PI * kDotsHigh;    // its radius, in points
			const double High = FMath::Max(Points, 0.9);
			const double Wide = FMath::Min(High / FMath::Max(FMath::Sin(FMath::DegreesToRadians(Down / kDotsHigh * 180.0)), 0.02), kDotsWide * 0.25);
			const double Level = Dot.Candela / FMath::Max(Most, 1e-6) * FMath::Square(Points / High) * 255.0;    // drawn larger than it is, it is dimmer
			for (int32 Y = FMath::FloorToInt32(Down - High); Y <= FMath::CeilToInt32(Down + High); ++Y)
			{
				if (Y < 0 || Y >= kDotsHigh)
				{
					continue;
				}
				for (int32 X = FMath::FloorToInt32(Round - Wide); X <= FMath::CeilToInt32(Round + Wide); ++X)
				{
					const double Off = FMath::Sqrt(FMath::Square((X + 0.5 - Round) / Wide) + FMath::Square((Y + 0.5 - Down) / High));
					if (Off < 1.0)
					{
						uint8& Point = (*Picture)[Y * kDotsWide + ((X % kDotsWide) + kDotsWide) % kDotsWide];
						Point = static_cast<uint8>(FMath::Min(255.0, Point + Level * (1.0 - FMath::SmoothStep(0.6, 1.0, Off))));
					}
				}
			}
		}
		FUpdateTextureRegion2D* Region = new FUpdateTextureRegion2D(0, 0, 0, 0, kDotsWide, kDotsHigh);
		Ball.Dots->UpdateTextureRegions(0, 1, Region, kDotsWide, 1, Picture->GetData(), [Picture](uint8*, const FUpdateTextureRegion2D* Regions) { delete Picture; delete Regions; });
		Light->SetWorldLocation(Middle);
		Light->SetLightColor(Beam.Color, false);
		Light->SetIntensity(static_cast<float>(Most));
	}
	if (Gates && Holder)
	{
		Gates->SetPicture(Holder, BallBeams.Num() > 0);    // small spots want a finer atlas than gobos do
	}

	RayCount = Rays.Draw(Drawn.Num() > 0 ? GetHolder() : Holder.Get(), Drawn, kMostMirrorRays);
}

const USpotLightComponent* ULvMirrorSubsystem::GetFirstLight() const
{
	const auto First = Bounces.CreateConstIterator();
	return First ? First.Value()->Light.Get() : nullptr;
}

const UStaticMeshComponent* ULvMirrorSubsystem::GetFirstCone() const
{
	const auto First = Bounces.CreateConstIterator();
	return First ? First.Value()->Cone.Get() : nullptr;
}

const UPointLightComponent* ULvMirrorSubsystem::GetFirstBallLight() const
{
	const auto First = BallBeams.CreateConstIterator();
	return First ? First.Value()->Light.Get() : nullptr;
}

void ULvMirrorSubsystem::Deinitialize()
{
	Mirrors.Reset();
	Bounces.Reset();
	BallBeams.Reset();
	SpareBounces.Reset();
	SpareBallBeams.Reset();
	Kept.Reset();
	Holder = nullptr;
	Super::Deinitialize();
}
