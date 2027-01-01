#include "LvScreenFeeds.h"

#include "Components/SceneCaptureComponent2D.h"
#include "Engine/SceneCapture2D.h"
#include "Engine/TextureRenderTarget2D.h"
#include "Engine/World.h"
#include "Kismet/KismetRenderingLibrary.h"
#include "LvCoordinates.h"
#include "LvFilmReader.h"
#include "MediaPlayer.h"
#include "MediaTexture.h"
#include "Misc/App.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"

namespace
{
	constexpr double kCameraInterval = 1.0 / 30.0;    // seconds between two pictures of one camera
	const FIntPoint kCameraSize(960, 540), kCameraSizeSlow(640, 360), kCameraSizeFilmed(1920, 1080);
	constexpr double kSlow = 1.0 / 40.0, kFast = 1.0 / 70.0;    // seconds a frame: smaller pictures beyond the one, the usual size again below the other
	constexpr double kSizeHolds = 10.0;                         // seconds a size stays: a change starts a camera's picture anew
}

bool ULvScreenFeeds::Take(const FString& Kind, const FString& Value, UMediaPlayer*& OutPlayer, UMediaTexture*& OutTexture)
{
	const FString Key = Kind + TEXT("|") + Value;
	if (FLvScreenFeed* Open = Feeds.Find(Key))
	{
		++Open->Users;
		OutPlayer = Open->Player;
		OutTexture = Open->Texture;
		return true;
	}
	const bool bStream = Kind == TEXT("ndi");
	if (Value.IsEmpty() || (!bStream && !FPaths::FileExists(Value)))
	{
		return false;
	}
	FLvScreenFeed Feed;
	Feed.Player = NewObject<UMediaPlayer>(this);
	Feed.Player->PlayOnOpen = true;
	Feed.Player->SetLooping(!bStream);
	Feed.Texture = NewObject<UMediaTexture>(this);
	Feed.Texture->AutoClear = true;
	Feed.Texture->ClearColor = FLinearColor::Black;
	Feed.Texture->NewStyleOutput = true;
	Feed.Texture->SetMediaPlayer(Feed.Player);
	Feed.Texture->UpdateResource();
	if (!(bStream ? Feed.Player->OpenUrl(TEXT("ndi://") + Value) : Feed.Player->OpenFile(Value)))
	{
		Feed.Player->Close();
		return false;
	}
	Feed.Users = 1;
	OutPlayer = Feed.Player;
	OutTexture = Feed.Texture;
	Feeds.Add(Key, MoveTemp(Feed));
	return true;
}

void ULvScreenFeeds::GiveBack(const FString& Kind, const FString& Value)
{
	if (Kind == TEXT("citp"))
	{
		GiveStreamBack(Value);
		return;
	}
	if (Kind == TEXT("view"))
	{
		FLvStageCamera* Used = Cameras.Find(Value);
		if (Used && --Used->Users <= 0)
		{
			if (Used->Camera)
			{
				Used->Camera->Destroy();
			}
			Cameras.Remove(Value);
		}
		return;
	}
	if (FFilm* Film = Kind == TEXT("film") ? Films.Find(Value) : nullptr)
	{
		if (--Film->Users <= 0)
		{
			Films.Remove(Value);
			FilmPictures.Remove(Value);
		}
		return;
	}
	const FString Key = Kind + TEXT("|") + Value;
	FLvScreenFeed* Open = Feeds.Find(Key);
	if (Open && --Open->Users <= 0)
	{
		if (Open->Player)
		{
			Open->Player->Close();
		}
		Feeds.Remove(Key);
	}
}

UTexture* ULvScreenFeeds::TakeFilm(const FString& Path)
{
	if (FFilm* Taken = Films.Find(Path))
	{
		++Taken->Users;
		return FilmPictures.FindRef(Path);
	}
	FString Rendering;
	if (!FParse::Value(FCommandLine::Get(), TEXT("LvRender="), Rendering))
	{
		return nullptr;
	}
	FFilm Film;
	Film.Reader = TSharedPtr<FLvFilmReader>(FLvFilmReader::Open(Path).Release());
	UTexture2D* Picture = Film.Reader ? UTexture2D::CreateTransient(Film.Reader->GetSize().X, Film.Reader->GetSize().Y, PF_B8G8R8A8) : nullptr;
	if (!Picture)
	{
		return nullptr;
	}
	Picture->SRGB = true;
	Picture->NeverStream = true;    // or the engine declines to redraw it
	Picture->Filter = TF_Bilinear;
	Picture->AddressX = TA_Clamp;
	Picture->AddressY = TA_Clamp;
	Picture->UpdateResource();
	Film.Users = 1;
	FilmPictures.Add(Path, Picture);
	DrawFilm(Path, Films.Add(Path, MoveTemp(Film)));
	return Picture;
}

void ULvScreenFeeds::DrawFilm(const FString& Path, FFilm& Film)
{
	UTexture2D* Picture = FilmPictures.FindRef(Path);
	TArray<uint8> Points;
	if (!Picture || !Film.Reader || !Film.Reader->PictureAt(FMath::Max(FilmTime - FilmStarts.FindRef(Path), 0.0), Points))
	{
		return;
	}
	const FIntPoint Size = Film.Reader->GetSize();
	uint8* Copy = static_cast<uint8*>(FMemory::Malloc(Points.Num()));    // handed over, and freed once it has been drawn
	FMemory::Memcpy(Copy, Points.GetData(), Points.Num());
	FUpdateTextureRegion2D* Region = new FUpdateTextureRegion2D(0, 0, 0, 0, Size.X, Size.Y);
	Picture->UpdateTextureRegions(0, 1, Region, Size.X * 4, 4, Copy,
		[](uint8* Data, const FUpdateTextureRegion2D* Regions) { FMemory::Free(Data); delete Regions; });
}

void ULvScreenFeeds::SetFilmTime(double Seconds)
{
	FilmTime = Seconds;
	for (TPair<FString, FFilm>& Film : Films)
	{
		DrawFilm(Film.Key, Film.Value);
	}
}

void ULvScreenFeeds::SetFilmClock(bool bFollow, bool bPlaying, double At, double Epoch, double Until)
{
	if (FilmClock.bFollow && !bFollow)
	{
		for (TPair<FString, FLvScreenFeed>& Entry : Feeds)
		{
			if (Entry.Value.Order != -1 && Entry.Value.Player)
			{
				Entry.Value.Player->Play();
				Entry.Value.Order = -1;
			}
		}
	}
	FilmClock = FFilmClock{bFollow, bPlaying, At, Epoch, Until, FilmClock.Order + 1};
}

void ULvScreenFeeds::SetFilmStart(const FString& Path, double Start)
{
	if (FMath::IsNearlyEqual(FilmStarts.FindRef(Path), Start, 1e-6))
	{
		return;
	}
	FilmStarts.Add(Path, Start);
	if (FLvScreenFeed* Film = Feeds.Find(TEXT("film|") + Path))
	{
		Film->Order = FilmClock.bFollow ? -2 : Film->Order;    // to be sent where it now belongs
	}
}

void ULvScreenFeeds::KeepFilmsToClock()
{
	if (!FilmClock.bFollow)
	{
		return;
	}
	const double Now = (FDateTime::UtcNow() - FDateTime(1970, 1, 1)).GetTotalSeconds();
	for (TPair<FString, FLvScreenFeed>& Entry : Feeds)
	{
		FLvScreenFeed& Film = Entry.Value;
		UMediaPlayer* Player = Film.Player;
		if (!Player || !Entry.Key.StartsWith(TEXT("film|")) || Player->IsPreparing() || Player->HasError())
		{
			continue;
		}
		const double Length = Player->GetDuration().GetTotalSeconds();
		if (Length <= 0.0)
		{
			continue;
		}
		const double Place = FilmClock.At + (FilmClock.bPlaying ? FMath::Max(Now - FilmClock.Epoch, 0.0) : 0.0);
		const bool bRuns = FilmClock.bPlaying && Now >= FilmClock.Epoch && Place < FilmClock.Until;
		const double Wanted = FMath::Fmod(FMath::Max(FMath::Min(Place, FilmClock.Until) - FilmStarts.FindRef(Entry.Key.Mid(5)), 0.0), Length);    // its key is "film|" and its path
		if (Film.Order != FilmClock.Order || Film.bRuns != bRuns)
		{
			// Told where to be a little ahead: finding a place in a film takes it a moment.
			Film.Order = FilmClock.Order;
			Film.bRuns = bRuns;
			Film.Tries = 0;
			Film.bParks = !bRuns;
			Film.LookAt = Now + (bRuns ? 0.7 : 2.0);
			Player->Play();
			// Where it is to stand it is sent to a third of a second early and stopped on arrival: it says that it is
			// at a place as soon as it is sent there, and has not drawn anything yet.
			Player->Seek(FTimespan::FromSeconds(bRuns ? FMath::Fmod(Wanted + Film.Lead, Length) : FMath::Max(Wanted - 0.35, 0.0)));
		}
		else if (Film.bParks)
		{
			if ((Player->GetTime().GetTotalSeconds() >= Wanted - 0.02 && Now >= Film.LookAt - 1.8) || Now >= Film.LookAt)
			{
				Player->Pause();
				Film.bParks = false;
			}
		}
		else if (bRuns && Now >= Film.LookAt)
		{
			// Looked at while it runs: where it is off it is sent on once more, by as much more or less as it was off.
			const double Off = FMath::UnwindDegrees((Player->GetTime().GetTotalSeconds() - Wanted) / Length * 360.0) / 360.0 * Length;
			if (FMath::Abs(Off) > 0.05 && Film.Tries < 6)
			{
				Film.Lead = FMath::Clamp(Film.Lead - Off, 0.0, 1.5);
				++Film.Tries;
				Film.LookAt = Now + 0.7;
				Player->Seek(FTimespan::FromSeconds(FMath::Fmod(Wanted + Film.Lead, Length)));
			}
			else
			{
				Film.Tries = 0;
				Film.LookAt = Now + 5.0;
			}
		}
	}
}

void ULvScreenFeeds::RewindPlayingFilms()
{
	for (TPair<FString, FLvScreenFeed>& Feed : Feeds)
	{
		if (Feed.Key.StartsWith(TEXT("film|")) && Feed.Value.Player)
		{
			Feed.Value.Player->Rewind();
		}
	}
}

bool ULvScreenFeeds::HasPlayingFilms() const
{
	for (const TPair<FString, FLvScreenFeed>& Feed : Feeds)
	{
		if (Feed.Key.StartsWith(TEXT("film|")))
		{
			return true;
		}
	}
	return false;
}

bool ULvScreenFeeds::ReadView(const FString& Value, int32& OutView, float& OutLens)
{
	FString Place = Value, Number, Lens;
	Value.Split(TEXT(">"), &Place, nullptr);    // whom it follows comes after that
	Number = Place;
	Place.Split(TEXT("@"), &Number, &Lens);
	OutView = Number.IsNumeric() ? FCString::Atoi(*Number) : 0;
	OutLens = Lens.IsNumeric() ? FCString::Atof(*Lens) : 30.0f;
	return OutView >= 1 && OutView <= 9 && OutLens >= 1.0f && OutLens <= 120.0f;
}

UTexture* ULvScreenFeeds::TakeView(const FString& Value)
{
	if (FLvStageCamera* Used = Cameras.Find(Value))
	{
		++Used->Users;
		return Used->Picture;
	}
	FLvStageCamera Made;
	UWorld* World = GetWorld();
	if (!World || !ReadView(Value, Made.View, Made.Lens))
	{
		return nullptr;
	}
	FActorSpawnParameters How;
	How.ObjectFlags |= RF_Transient;
	How.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	Made.Camera = World->SpawnActor<ASceneCapture2D>(How);
	const FIntPoint Size = FApp::UseFixedTimeStep() ? kCameraSizeFilmed : bSmallPictures ? kCameraSizeSlow : kCameraSize;
	Made.Picture = UKismetRenderingLibrary::CreateRenderTarget2D(this, Size.X, Size.Y, RTF_RGBA8_SRGB, FLinearColor::Black);
	USceneCaptureComponent2D* Eye = Made.Camera ? Made.Camera->GetCaptureComponent2D() : nullptr;
	if (!Eye || !Made.Picture)
	{
		return nullptr;
	}
	// What the window shows, seen from there: the same exposure, haze and beams (the stage's post-process
	// volume holds everywhere). It is told when to look, and remembers its last pictures between two
	// looks, which much of what the engine draws is built up over.
	Eye->TextureTarget = Made.Picture;
	Eye->CaptureSource = ESceneCaptureSource::SCS_FinalColorLDR;
	Eye->FOVAngle = Made.Lens;
	FString Whom;
	if (Value.Split(TEXT(">"), nullptr, &Whom))
	{
		if (const std::optional<viz::Follow> Told = viz::parse_follow(LvToStd(Whom)))
		{
			Made.Follow = *Told;
		}
	}
	Eye->bCaptureEveryFrame = false;
	Eye->bCaptureOnMovement = false;
	Eye->bAlwaysPersistRenderingState = true;
	Eye->bUseRayTracingIfEnabled = true;
	Eye->ShowFlags.SetMotionBlur(false);    // over the time between two looks it would smear
	Made.Users = 1;
	UTexture* Picture = Made.Picture;
	Cameras.Add(Value, MoveTemp(Made));
	return Picture;
}

void ULvScreenFeeds::SetView(int32 Number, bool bStored, const FVector& Location, const FRotator& Rotation)
{
	if (Number < 1 || Number > 9)
	{
		return;
	}
	const bool bLost = Places[Number - 1].bStored && !bStored;
	Places[Number - 1] = FPlace{bStored, Location, Rotation};
	for (TPair<FString, FLvStageCamera>& Entry : Cameras)
	{
		if (Entry.Value.View == Number && bLost && Entry.Value.Picture)
		{
			UKismetRenderingLibrary::ClearRenderTarget2D(this, Entry.Value.Picture, FLinearColor::Black);
		}
	}
}

void ULvScreenFeeds::SetPerformer(const FString& Id, const FVector& Foot, double Height, const FVector& Home)
{
	Performers.Add(Id, FPerformer{Foot, Home, Height});
}

TArray<FString> ULvScreenFeeds::WantedPerformers() const
{
	TArray<FString> Ids;
	for (const TPair<FString, FLvStageCamera>& Entry : Cameras)
	{
		if (Entry.Value.Follow.IsSet())
		{
			Ids.AddUnique(LvToFString(Entry.Value.Follow->who));
		}
	}
	return Ids;
}

void ULvScreenFeeds::Point(const viz::Follow& Follow, viz::Hand& Hand, const FVector& Foot, double Height, const FVector& Home, double Aspect, double Seconds, FVector& From, FRotator& OutTurn, double& LensNow)
{
	const viz::Framing Framing = viz::framing_of(Follow.shot, {Foot.X, Foot.Y, Foot.Z}, Height);
	const FVector Aim(Framing.aim[0], Framing.aim[1], Framing.aim[2]);
	if (Follow.along)
	{
		// As far from them as it was from their own place: it goes where the hand goes, so that it is no more hurried than that.
		const std::array<double, 3> At = Hand.step(Framing.aim, Seconds, Follow.pace, 0.0);
		const FVector Held(At[0], At[1], At[2]);
		From += FVector(Held.X - Home.X, Held.Y - Home.Y, Foot.Z - Home.Z);
		OutTurn = (Held - From).Rotation();
		LensNow = Framing.high > 0.0 ? viz::lens_for(Framing.high, FVector::Distance(Held, From), Aspect) : LensNow;
		return;
	}
	const double Away = FVector::Distance(Aim, From);
	const double Wide = Framing.high > 0.0 ? Framing.high * Aspect : 2.0 * Away * FMath::Tan(FMath::DegreesToRadians(LensNow * 0.5));
	const std::array<double, 3> At = Hand.step(Framing.aim, Seconds, Follow.pace, Wide * 0.18);
	const FVector Held(At[0], At[1], At[2]);
	OutTurn = (Held - From).Rotation();
	LensNow = Framing.high > 0.0 ? viz::lens_for(Framing.high, FVector::Distance(Held, From), Aspect) : LensNow;
}

void ULvScreenFeeds::StepCameras(float DeltaTime)
{
	if (Cameras.Num() == 0)
	{
		return;
	}
	// The one that has waited longest, if its time has come. A video rendered frame by frame waits for every one.
	const bool bFilmed = FApp::UseFixedTimeStep();
	const double Now = FPlatformTime::Seconds();
	const double Took = FMath::Clamp(static_cast<double>(DeltaTime), 0.0, 0.25);
	FrameTime += (Took - FrameTime) * FMath::Min(1.0, Took);    // over about the last second
	const bool bSmaller = !bFilmed && (bSmallPictures ? FrameTime > kFast : FrameTime > kSlow);
	if (bSmaller != bSmallPictures && Now - SizedAt > kSizeHolds)
	{
		bSmallPictures = bSmaller;
		SizedAt = Now;
	}
	const FIntPoint Size = bFilmed ? kCameraSizeFilmed : bSmallPictures ? kCameraSizeSlow : kCameraSize;
	FLvStageCamera* Next = nullptr;
	for (TPair<FString, FLvStageCamera>& Entry : Cameras)
	{
		FLvStageCamera& One = Entry.Value;
		if (!One.Camera || !HasView(One.View))
		{
			continue;
		}
		const FPlace& Place = Places[One.View - 1];
		FVector From = Place.Location;
		FRotator Turn = Place.Rotation;
		const FPerformer* Whom = One.Follow.IsSet() ? Performers.Find(LvToFString(One.Follow->who)) : nullptr;
		if (Whom)
		{
			double Lens = One.Lens;
			Point(*One.Follow, One.Hand, Whom->Foot, Whom->Height, Whom->Home, static_cast<double>(Size.X) / Size.Y, DeltaTime, From, Turn, Lens);
			One.Camera->GetCaptureComponent2D()->FOVAngle = static_cast<float>(Lens);
		}
		One.Camera->SetActorLocationAndRotation(From, Turn);
		if (One.Picture && (One.Picture->SizeX != Size.X || One.Picture->SizeY != Size.Y))
		{
			One.Picture->ResizeTarget(Size.X, Size.Y);
		}
		if (bFilmed)
		{
			One.Camera->GetCaptureComponent2D()->CaptureSceneDeferred();
		}
		else if (Now - One.Taken >= FMath::Max(kCameraInterval * 0.9, FrameTime * 1.5) && (!Next || One.Taken < Next->Taken))
		{
			Next = &One;
		}
	}
	if (Next && (!bSmallPictures || Now - LastTaken >= FrameTime * 1.5))    // several cameras of a slow show share every other frame
	{
		Next->Taken = LastTaken = Now;
		Next->Camera->GetCaptureComponent2D()->CaptureSceneDeferred();
	}
}

void ULvScreenFeeds::Deinitialize()
{
	Cameras.Reset();
	Films.Reset();
	FilmPictures.Reset();
	for (TPair<FString, FLvScreenFeed>& Feed : Feeds)
	{
		if (Feed.Value.Player)
		{
			Feed.Value.Player->Close();
		}
	}
	Feeds.Reset();
	Streams.Reset();
	Pictures.Reset();
	CloseSocket();
	Super::Deinitialize();
}
