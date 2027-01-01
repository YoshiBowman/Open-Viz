#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "vizcore/follow.h"
#include "LvScreenFeeds.generated.h"

class FSocket;
class UMediaPlayer;
class ASceneCapture2D;
class UMediaTexture;
class UTexture2D;
class UTextureRenderTarget2D;
struct FLvPictureStream;
class FLvFilmReader;

USTRUCT()
struct FLvScreenFeed
{
	GENERATED_BODY()

	UPROPERTY(Transient)
	TObjectPtr<UMediaPlayer> Player;

	UPROPERTY(Transient)
	TObjectPtr<UMediaTexture> Texture;

	int32 Users = 0;

	// For a film that keeps to a timeline: which of its orders the film has had, whether it was to run, how much
	// ahead of the place it is sent to it has to be asked for to be there in time, and when it is looked at again.
	int32 Order = -1;
	bool bRuns = false;
	bool bParks = false;    // on its way to where it is to stand: it shows a new picture only while it runs
	double Lead = 0.1;
	double LookAt = 0.0;
	int32 Tries = 0;
};

/** A camera on the stage itself, whose picture screens show: where it stands is one of the show's stored views. */
USTRUCT()
struct FLvStageCamera
{
	GENERATED_BODY()

	UPROPERTY(Transient)
	TObjectPtr<ASceneCapture2D> Camera;

	UPROPERTY(Transient)
	TObjectPtr<UTextureRenderTarget2D> Picture;

	int32 View = 0;        // 1 to 9
	float Lens = 0.0f;     // how wide it sees, in degrees across the picture
	int32 Users = 0;
	double Taken = -1.0;   // when its last picture was taken

	// Whom it follows, if anybody, and the hand that holds it (vizcore/follow.h).
	TOptional<viz::Follow> Follow;
	viz::Hand Hand;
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

	/**
	 * A film for a video that is rendered frame by frame (-LvRender): its picture is the one that belongs to
	 * the video's moment (SetFilmTime), however long a frame takes to draw. Null if there is no such
	 * video, or the film cannot be read that way here: then it is Take()n, and plays by the clock on the
	 * wall. Given back with GiveBack(TEXT("film"), Path).
	 */
	UTexture* TakeFilm(const FString& Path);

	/** The moment of the video whose frame is drawn next, in seconds. */
	void SetFilmTime(double Seconds);

	/**
	 * Has films keep to a timeline that Openviz plays: at the time Epoch (seconds since 1970, by this
	 * computer's clock) it is, or was, at the place At, and runs on from there until Until, or stands. Not
	 * bFollow: they run by themselves again, over and over.
	 */
	void SetFilmClock(bool bFollow, bool bPlaying, double At, double Epoch, double Until);

	/** Where on the timeline, or in the rendered video, a film begins: 0 unless told. */
	void SetFilmStart(const FString& Path, double Start);

	/** Whether a film is playing by the clock on the wall; and has such films begin again. */
	bool HasPlayingFilms() const;
	void RewindPlayingFilms();

	/**
	 * What a camera on the stage sees (IMAG): "5@20" is stored view 5 through a lens 20 degrees wide. The
	 * stage is drawn once more for it, and through a long lens every beam fills the picture: so its pictures
	 * are small, come at most 30 times a second and every other frame, one camera a frame, and are smaller
	 * still while the show runs slowly. A video rendered frame by frame gets them full size and every frame. Null if Value
	 * names no view. Dark until that view is stored. Given back with GiveBack(TEXT("view"), Value).
	 * "5@20>piece-3:waist:smooth:stay": the camera there follows a performer (vizcore/follow.h).
	 */
	UTexture* TakeView(const FString& Value);

	/** Where the show's stored view stands, 1 to 9; not stored: its camera is off. */
	void SetView(int32 Number, bool bStored, const FVector& Location, const FRotator& Rotation);
	bool HasView(int32 Number) const { return Number >= 1 && Number <= 9 && Places[Number - 1].bStored; }

	/** The view and the lens of "5@20", whoever its camera follows; false if it is neither. */
	static bool ReadView(const FString& Value, int32& OutView, float& OutLens);

	/** Where a performer stands now, their feet, how tall they are, and where their own place is: for the cameras that follow them. Told every frame of those that are Wanted. */
	void SetPerformer(const FString& Id, const FVector& Foot, double Height, const FVector& Home);
	void ForgetPerformers() { Performers.Reset(); }
	TArray<FString> WantedPerformers() const;

	/**
	 * Where a camera that follows somebody stands and looks, and how wide its lens is: From is where it would
	 * stand without them, Home where they are at home (their own place, for one that travels along), Aspect its
	 * picture's. LensNow is the lens it has, which a shot that frames them changes.
	 */
	static void Point(const viz::Follow& Follow, viz::Hand& Hand, const FVector& Foot, double Height, const FVector& Home, double Aspect, double Seconds, FVector& From, FRotator& OutTurn, double& LensNow);

	/** One datagram of a stream's pictures, as it arrived. False if it is not one, or of no stream that is taken. */
	bool TakePacket(const uint8* Data, int32 Size);

	/** How many films and streams are open. For checks. */
	int32 Count() const { return Feeds.Num() + Streams.Num() + Cameras.Num() + Films.Num(); }

	virtual void Tick(float DeltaTime) override;
	virtual bool IsTickable() const override { return Streams.Num() > 0 || Cameras.Num() > 0 || (FilmClock.bFollow && Feeds.Num() > 0); }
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

	/** Films read for a rendered video, by path, and the texture each is drawn into. */
	struct FFilm
	{
		TSharedPtr<FLvFilmReader> Reader;
		int32 Users = 0;
	};
	TMap<FString, FFilm> Films;

	UPROPERTY(Transient)
	TMap<FString, TObjectPtr<UTexture2D>> FilmPictures;
	double FilmTime = 0.0;

	struct FFilmClock
	{
		bool bFollow = false;
		bool bPlaying = false;
		double At = 0.0;
		double Epoch = 0.0;
		double Until = 0.0;
		int32 Order = 0;
	};
	FFilmClock FilmClock;
	TMap<FString, double> FilmStarts;
	void KeepFilmsToClock();
	void DrawFilm(const FString& Path, FFilm& Film);

	UPROPERTY(Transient)
	TMap<FString, FLvStageCamera> Cameras;

	struct FPlace
	{
		bool bStored = false;
		FVector Location = FVector::ZeroVector;
		FRotator Rotation = FRotator::ZeroRotator;
	};
	FPlace Places[9];

	struct FPerformer
	{
		FVector Foot = FVector::ZeroVector;
		FVector Home = FVector::ZeroVector;    // their own place, which they set out from
		double Height = 175.0;
	};
	TMap<FString, FPerformer> Performers;

	void StepCameras(float DeltaTime);

	/** How long a drawn frame takes of late, and whether the cameras' pictures are small for it. */
	double FrameTime = 1.0 / 60.0;
	bool bSmallPictures = false;
	double SizedAt = -100.0;
	double LastTaken = -100.0;    // by any of them

	FSocket* Socket = nullptr;
	bool OpenSocket();
	void CloseSocket();
	void Draw(const FString& Name, FLvPictureStream& Stream);
};
