#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "LvScreenFeeds.generated.h"

class FSocket;
class UMediaPlayer;
class UMediaTexture;
class UTexture2D;
struct FLvPictureStream;

USTRUCT()
struct FLvScreenFeed
{
	GENERATED_BODY()

	UPROPERTY(Transient)
	TObjectPtr<UMediaPlayer> Player;

	UPROPERTY(Transient)
	TObjectPtr<UMediaTexture> Texture;

	int32 Users = 0;
};

/**
 * The films and streams that screens show, each opened once however many screens and sections
 * of screens show it or a part of it. One stream spread over eight sections is then received and
 * decoded once, not eight times, and the sections of a film stay in step.
 *
 * Films and NDI streams are the engine's media players. A media server's stream ("citp") is
 * received by Openviz, which passes its pictures on to this computer's own address one by one
 * (launcher/citp_video.py, "packets"); they are put together here, decoded off the game thread and
 * drawn into a texture.
 */
UCLASS()
class LVFIXTURES_API ULvScreenFeeds : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	ULvScreenFeeds();
	virtual ~ULvScreenFeeds() override;

	/**
	 * A film ("film", a file's path) or a stream ("ndi", its name) as it plays. False if it cannot
	 * even be asked for: no such file, no name. Whoever takes one gives it back when done with it.
	 */
	bool Take(const FString& Kind, const FString& Value, UMediaPlayer*& OutPlayer, UMediaTexture*& OutTexture);
	void GiveBack(const FString& Kind, const FString& Value);

	/**
	 * A media server's stream, by the name Openviz gives it. False without a name, or if its pictures
	 * cannot be listened for here. Given back with GiveBack(TEXT("citp"), Name).
	 */
	bool TakeStream(const FString& Name);

	/** The stream's picture as it is now: null while nothing arrives. Another texture when its size changes. */
	UTexture2D* StreamPicture(const FString& Name) const;

	/** One datagram of a stream's pictures, as it arrived. False if it is not one, or of no stream that is taken. */
	bool TakePacket(const uint8* Data, int32 Size);

	/** How many films and streams are open. For checks. */
	int32 Count() const { return Feeds.Num() + Streams.Num(); }

	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override { return Streams.Num() > 0; }
	virtual bool IsTickableInEditor() const override { return true; }
	virtual TStatId GetStatId() const override { RETURN_QUICK_DECLARE_CYCLE_STAT(ULvScreenFeeds, STATGROUP_Tickables); }
	virtual void Deinitialize() override;

private:
	UPROPERTY(Transient)
	TMap<FString, FLvScreenFeed> Feeds;

	/** The media servers' streams that are taken, and the texture each is drawn into. */
	TMap<FString, TSharedPtr<FLvPictureStream>> Streams;

	UPROPERTY(Transient)
	TMap<FString, TObjectPtr<UTexture2D>> Pictures;

	void GiveStreamBack(const FString& Name);

	FSocket* Socket = nullptr;
	bool OpenSocket();
	void CloseSocket();
	void Draw(const FString& Name, FLvPictureStream& Stream);
};
