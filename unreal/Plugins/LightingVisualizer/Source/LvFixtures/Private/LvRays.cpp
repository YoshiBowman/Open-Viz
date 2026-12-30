#include "LvRays.h"

#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "GameFramework/Actor.h"
#include "LvFixtureLibrary.h"
#include "Materials/MaterialInterface.h"

int32 FLvRays::Draw(AActor* Holder, TArray<FLvRay>& Rays, int32 Most)
{
	constexpr int32 kFloats = 14;    // what M_LvMirrorRay takes with each instance
	if (Rays.Num() > Most)
	{
		Rays.Sort([](const FLvRay& One, const FLvRay& Other) { return One.Candela > Other.Candela; });
		Rays.SetNum(Most);
	}
	UInstancedStaticMeshComponent* Drawn = Component.Get();
	if (!Drawn && Rays.Num() > 0 && Holder && !bTried)
	{
		ULvFixtureLibrary* Library = ULvFixtureLibrary::Get();
		UMaterialInterface* Material = LoadObject<UMaterialInterface>(nullptr, TEXT("/LightingVisualizer/Materials/M_LvMirrorRay.M_LvMirrorRay"));
		if (Library && Library->GetBeamCone() && Material)
		{
			Drawn = NewObject<UInstancedStaticMeshComponent>(Holder);
			Drawn->SetMobility(EComponentMobility::Movable);
			Drawn->SetStaticMesh(Library->GetBeamCone());
			Drawn->SetMaterial(0, Material);
			Drawn->SetNumCustomDataFloats(kFloats);
			Drawn->SetCollisionEnabled(ECollisionEnabled::NoCollision);
			Drawn->SetCastShadow(false);
			Drawn->SetReceivesDecals(false);
			Drawn->bAffectDynamicIndirectLighting = false;
			Drawn->bAffectDistanceFieldLighting = false;
			Drawn->SetupAttachment(Holder->GetRootComponent());
			Drawn->RegisterComponent();
			Holder->AddInstanceComponent(Drawn);
			Component = Drawn;
		}
		bTried = Drawn == nullptr;    // no use in asking every frame
	}
	if (!Drawn)
	{
		return 0;
	}
	Drawn->SetVisibility(Rays.Num() > 0);
	if (Rays.Num() == 0)
	{
		return 0;
	}
	const FTransform Nothing(FQuat::Identity, FVector::ZeroVector, FVector::ZeroVector);
	if (Rays.Num() > Drawn->GetInstanceCount())
	{
		TArray<FTransform> More;
		More.Init(Nothing, Rays.Num() - Drawn->GetInstanceCount() + 64);
		Drawn->AddInstances(More, false, true);
	}
	TArray<FTransform> Places;
	Places.Reserve(Drawn->GetInstanceCount());
	for (const FLvRay& Ray : Rays)
	{
		const double Radius = Ray.Length * Ray.Tan;
		Places.Emplace(FRotationMatrix::MakeFromX(Ray.Way).ToQuat(), Ray.Apex, FVector(Ray.Length, Radius, Radius));
	}
	while (Places.Num() < Drawn->GetInstanceCount())
	{
		Places.Add(Nothing);    // there are no more of them just now
	}
	for (int32 Index = 0; Index < Rays.Num(); ++Index)
	{
		const FLvRay& Ray = Rays[Index];
		const FVector Axis = Ray.Way * Ray.Length;
		const float Data[kFloats] = {static_cast<float>(Ray.Apex.X), static_cast<float>(Ray.Apex.Y), static_cast<float>(Ray.Apex.Z), static_cast<float>(Axis.X), static_cast<float>(Axis.Y),
			static_cast<float>(Axis.Z), static_cast<float>(Ray.Length * Ray.Tan), Ray.Color.R, Ray.Color.G, Ray.Color.B, static_cast<float>(Ray.Candela), static_cast<float>(Ray.Near), Ray.Haze, Ray.bOnward ? 1.0f : 0.0f};
		Drawn->SetCustomData(Index, MakeArrayView(Data, kFloats), false);
	}
	Drawn->BatchUpdateInstancesTransforms(0, Places, true, true, true);
	return Rays.Num();
}
