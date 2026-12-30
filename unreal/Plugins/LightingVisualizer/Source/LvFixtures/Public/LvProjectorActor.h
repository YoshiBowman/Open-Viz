#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "LvProjectorActor.generated.h"

class UMaterialInstanceDynamic;
class UMediaPlayer;
class UMediaTexture;
class USpotLightComponent;
class UStaticMeshComponent;
class UTexture;

/**
 * A video projector: it throws a picture (a test pattern, a still, a film or an NDI stream, as a
 * screen shows them) onto whatever is in front of it, as light. It is a spot light whose light
 * function is the picture (M_LvProjector), so the picture lands on the stage, the set and the
 * people on it, with their shadows, and is as bright as the projector's lumens make it there.
 * Soft edges let two pictures overlap and blend into one.
 *
 * The actor stands at the lens: its X is where it throws, its Y the picture's right, its Z the
 * picture's up. Colours need r.LightFunctionAtlas.Format 1 at start (the engine's light function
 * atlas is grey otherwise); the picture is as sharp as r.LightFunctionAtlas.SlotResolution.
 */
UCLASS()
class LVFIXTURES_API ALvProjectorActor : public AActor
{
	GENERATED_BODY()

public:
	ALvProjectorActor();

	/** What Openviz calls it and the id it is known by. For reading. */
	UPROPERTY(VisibleAnywhere, Category = "Openviz")
	FString ProjectorName;

	UPROPERTY(VisibleAnywhere, Category = "Openviz")
	FString ProjectorId;

	/** "pattern", "picture", "film", "ndi", "citp", "view" or "off", and the file or the stream's name. */
	UPROPERTY(VisibleAnywhere, Category = "Openviz")
	FString Source;

	UPROPERTY(VisibleAnywhere, Category = "Openviz")
	FString SourceValue;

	/** Its light output at full white, in lumens (ANSI lumens, as projectors are rated). */
	UPROPERTY(VisibleAnywhere, Category = "Openviz")
	float Lumens = 10000.0f;

	/** Throw ratio: how far away it stands for each metre of picture width (1.5 makes a 4 m picture from 6 m). */
	UPROPERTY(VisibleAnywhere, Category = "Openviz")
	double Throw = 1.5;

	/** The picture's width over its height. */
	UPROPERTY(VisibleAnywhere, Category = "Openviz")
	double Aspect = 16.0 / 9.0;

	/** Lens shift: how far the picture's middle lies off the lens's axis, as shares of the picture's width (across) and height (up). */
	UPROPERTY(VisibleAnywhere, Category = "Openviz")
	FVector2D Shift = FVector2D::ZeroVector;

	/** Makes its lens (the light) and its body. bShadows: whether what stands in its light casts a shadow. */
	void Build(bool bShadows);

	/** Its lens: throw ratio, the picture's shape and the lens shift. Changes nothing else. */
	void SetLens(double InThrow, double InAspect, const FVector2D& InShift);

	/** Puts a picture in it. An unknown kind, or a file that cannot be shown, throws the test pattern instead. */
	void Show(const FString& Kind, const FString& Value, float InLumens);

	/** The part of its picture it throws, as a screen's (left, top, right, bottom as shares); or one turned in the picture (a screen's map). */
	void SetPart(const FVector4& Edges);
	void SetMap(bool bOn, const double InMap[6]);

	/** Soft edges, left, right, top and bottom, as shares of the picture's width and height (0: a hard edge). */
	void SetBlend(const FVector4& Edges);
	FVector4 GetBlend() const { return Blend; }

	/** How much its light shows in the haze (the engine's volumetric fog), 0 for none. */
	void SetHaze(float Scattering);

	/** How its picture is doing, in words for the log; and whether that will still change by itself. */
	FString Describe() const;
	bool IsSettled() const;

	USpotLightComponent* GetLens() const { return Lens; }
	UTexture* GetPicture() const { return Picture; }
	UMaterialInstanceDynamic* GetPictureMaterial() const { return Material; }

	/**
	 * The half-angles of its picture across and down, in radians, the cone that holds it (its
	 * corners), and the candela that put its lumens into that picture: for a throw ratio, a shape
	 * and a lens shift. Shared with the checks.
	 */
	static void Optics(double InThrow, double InAspect, const FVector2D& InShift, float InLumens,
	                   double& OutAcross, double& OutDown, double& OutConeDegrees, double& OutCandela);

	/** Only while it throws a media server's stream: takes up its picture when there is another. */
	virtual void Tick(float DeltaSeconds) override;
	virtual bool ShouldTickIfViewportsOnly() const override { return true; }

	virtual void EndPlay(const EEndPlayReason::Type Reason) override;

private:
	UPROPERTY(Transient)
	TObjectPtr<USpotLightComponent> Lens;

	UPROPERTY(Transient)
	TObjectPtr<UStaticMeshComponent> Body;

	UPROPERTY(Transient)
	TObjectPtr<UMaterialInstanceDynamic> Material;

	UPROPERTY(Transient)
	TObjectPtr<UTexture> Picture;

	UPROPERTY(Transient)
	TObjectPtr<UMediaPlayer> Player;

	UPROPERTY(Transient)
	TObjectPtr<UMediaTexture> Film;

	FString HeldKind;
	FString HeldValue;
	void GiveFeedBack();

	FVector4 Part = FVector4(0.0, 0.0, 1.0, 1.0);
	bool bTurnedPart = false;
	double TurnedPart[6] = {0.0, 0.0, 1.0, 0.0, 0.0, 1.0};
	FVector4 Blend = FVector4(0.0, 0.0, 0.0, 0.0);
	FString Trouble;

	/** Sets the light and the picture's material from what it holds. */
	void Apply();
};
