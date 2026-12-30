// The pictures of media servers' streams, as Openviz passes them on: the part of ULvScreenFeeds that
// is not the engine's media players.

#include "LvScreenFeeds.h"

#include "Async/Async.h"
#include "Engine/Texture2D.h"
#include "IImageWrapper.h"
#include "IImageWrapperModule.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Modules/ModuleManager.h"
#include "SocketSubsystem.h"
#include "Sockets.h"

#include <atomic>

DEFINE_LOG_CATEGORY_STATIC(LogLvStreams, Log, All);

namespace
{
	constexpr int32 kHeader = 30;                   // launcher/citp_video.py, PACKET: "<4sIHHIIHH4sH"
	constexpr int32 kLargestPicture = 16 << 20;     // bytes, as it is sent
	constexpr int32 kLargestSide = 8192;
	constexpr double kGoneAfter = 5.0;              // seconds without a picture before a screen goes dark
	constexpr int32 kDefaultPort = 56567;

	template <typename T>
	T ReadAt(const uint8* Data, int32 At)
	{
		T Out;
		FMemory::Memcpy(&Out, Data + At, sizeof(T));    // little-endian, as every machine this runs on is
		return Out;
	}

	// A picture on its way from the bytes sent to pixels, blue first; made on a thread of its own.
	struct FDecoding
	{
		TArray<uint8> Sent;
		uint32 Form = 0;
		int32 Width = 0;
		int32 Height = 0;
		TArray<uint8> Pixels;
		bool bGood = false;
		std::atomic<bool> bDone{false};
	};

	constexpr uint32 Letters(char A, char B, char C, char D)
	{
		return static_cast<uint32>(A) | static_cast<uint32>(B) << 8 | static_cast<uint32>(C) << 16 | static_cast<uint32>(D) << 24;
	}

	void DecodePicture(FDecoding& Job)
	{
		if (Job.Form == Letters('R', 'G', 'B', '8'))
		{
			const int64 Count = static_cast<int64>(Job.Width) * Job.Height;
			if (Count > 0 && Job.Width <= kLargestSide && Job.Height <= kLargestSide && Count * 3 <= Job.Sent.Num())
			{
				Job.Pixels.SetNumUninitialized(static_cast<int32>(Count * 4));
				for (int64 At = 0; At < Count; ++At)
				{
					Job.Pixels[At * 4] = Job.Sent[At * 3 + 2];
					Job.Pixels[At * 4 + 1] = Job.Sent[At * 3 + 1];
					Job.Pixels[At * 4 + 2] = Job.Sent[At * 3];
					Job.Pixels[At * 4 + 3] = 255;
				}
				Job.bGood = true;
			}
			return;
		}
		IImageWrapperModule& Wrappers = FModuleManager::GetModuleChecked<IImageWrapperModule>(TEXT("ImageWrapper"));
		const TSharedPtr<IImageWrapper> Wrapper = Wrappers.CreateImageWrapper(Job.Form == Letters('J', 'P', 'E', 'G') ? EImageFormat::JPEG : EImageFormat::PNG);
		if (Wrapper && Wrapper->SetCompressed(Job.Sent.GetData(), Job.Sent.Num()) && Wrapper->GetWidth() > 0 && Wrapper->GetHeight() > 0
			&& Wrapper->GetWidth() <= kLargestSide && Wrapper->GetHeight() <= kLargestSide && Wrapper->GetRaw(ERGBFormat::BGRA, 8, Job.Pixels))
		{
			Job.Width = static_cast<int32>(Wrapper->GetWidth());    // the picture's own word, whatever the packet said
			Job.Height = static_cast<int32>(Wrapper->GetHeight());
			Job.bGood = Job.Pixels.Num() == Job.Width * Job.Height * 4;
		}
	}
}

struct FLvPictureStream
{
	int32 Users = 0;

	// The picture being put together.
	uint32 Number = 0;
	int32 Pieces = 0;
	int32 Got = 0;
	TBitArray<> Has;
	TSharedPtr<FDecoding> Coming;

	TSharedPtr<FDecoding> Next;       // whole, waiting for the one before it to be decoded: only the newest waits
	TSharedPtr<FDecoding> Decoding;
	double LastDrawn = -1e9;
	bool bSaidBad = false;
};

ULvScreenFeeds::ULvScreenFeeds() = default;
ULvScreenFeeds::~ULvScreenFeeds() = default;

bool ULvScreenFeeds::OpenSocket()
{
	if (Socket)
	{
		return true;
	}
	ISocketSubsystem* Sockets = ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM);
	if (!Sockets)
	{
		return false;
	}
	int32 Port = kDefaultPort;
	FParse::Value(FCommandLine::Get(), TEXT("LvPicturesPort="), Port);
	FSocket* Made = Sockets->CreateSocket(NAME_DGram, TEXT("Openviz media server pictures"), FNetworkProtocolTypes::IPv4);
	const TSharedRef<FInternetAddr> Here = Sockets->CreateInternetAddr(FNetworkProtocolTypes::IPv4);
	bool bValid = false;
	Here->SetIp(TEXT("127.0.0.1"), bValid);
	Here->SetPort(Port);
	if (!Made || !Made->SetNonBlocking(true) || !Made->SetReuseAddr(true) || !Made->Bind(*Here))
	{
		UE_LOG(LogLvStreams, Warning, TEXT("cannot listen for media servers' pictures on 127.0.0.1:%d: another program may hold the port"), Port);
		if (Made)
		{
			Sockets->DestroySocket(Made);
		}
		return false;
	}
	int32 Room = 0;
	Made->SetReceiveBufferSize(4 << 20, Room);    // several pictures: they are only taken once a frame
	Socket = Made;
	return true;
}

void ULvScreenFeeds::CloseSocket()
{
	if (Socket)
	{
		Socket->Close();
		if (ISocketSubsystem* Sockets = ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM))
		{
			Sockets->DestroySocket(Socket);
		}
		Socket = nullptr;
	}
}

bool ULvScreenFeeds::TakeStream(const FString& Name)
{
	if (Name.IsEmpty())
	{
		return false;
	}
	if (const TSharedPtr<FLvPictureStream>* Open = Streams.Find(Name))
	{
		++(*Open)->Users;
		return true;
	}
	FModuleManager::LoadModuleChecked<IImageWrapperModule>(TEXT("ImageWrapper"));    // here, not first on a decoding thread
	if (!OpenSocket())
	{
		return false;
	}
	const TSharedPtr<FLvPictureStream> Stream = MakeShared<FLvPictureStream>();
	Stream->Users = 1;
	Streams.Add(Name, Stream);
	return true;
}

void ULvScreenFeeds::GiveStreamBack(const FString& Name)
{
	const TSharedPtr<FLvPictureStream>* Open = Streams.Find(Name);
	if (Open && --(*Open)->Users <= 0)
	{
		Streams.Remove(Name);    // a picture still being decoded keeps itself until it is done, and is then nobody's
		Pictures.Remove(Name);
		if (Streams.Num() == 0)
		{
			CloseSocket();
		}
	}
}

UTexture2D* ULvScreenFeeds::StreamPicture(const FString& Name) const
{
	const TObjectPtr<UTexture2D>* Picture = Pictures.Find(Name);
	return Picture ? Picture->Get() : nullptr;
}

bool ULvScreenFeeds::TakePacket(const uint8* Data, int32 Size)
{
	if (Size < kHeader || FMemory::Memcmp(Data, "OVPX", 4) != 0)
	{
		return false;
	}
	const uint32 Number = ReadAt<uint32>(Data, 4);
	const int32 Pieces = ReadAt<uint16>(Data, 8);
	const int32 Piece = ReadAt<uint16>(Data, 10);
	const uint32 Whole = ReadAt<uint32>(Data, 12);
	const uint32 Offset = ReadAt<uint32>(Data, 16);
	const int32 Named = ReadAt<uint16>(Data, 28);
	const int32 Length = Size - kHeader - Named;
	if (Length < 0 || Piece >= Pieces || Whole == 0 || Whole > static_cast<uint32>(kLargestPicture) || Offset > Whole || static_cast<uint32>(Length) > Whole - Offset)
	{
		return false;
	}
	const FUTF8ToTCHAR Name(reinterpret_cast<const ANSICHAR*>(Data + kHeader), Named);
	const TSharedPtr<FLvPictureStream>* Found = Streams.Find(FString::ConstructFromPtrSize(Name.Get(), Name.Length()));
	if (!Found)
	{
		return false;
	}
	FLvPictureStream& Stream = **Found;
	if (!Stream.Coming || Stream.Number != Number || Stream.Pieces != Pieces || Stream.Coming->Sent.Num() != static_cast<int32>(Whole))
	{
		// The next picture has begun: one still missing a piece is let go.
		Stream.Number = Number;
		Stream.Pieces = Pieces;
		Stream.Got = 0;
		Stream.Has.Init(false, Pieces);
		Stream.Coming = MakeShared<FDecoding>();
		Stream.Coming->Sent.SetNumZeroed(static_cast<int32>(Whole));
		Stream.Coming->Width = ReadAt<uint16>(Data, 20);
		Stream.Coming->Height = ReadAt<uint16>(Data, 22);
		Stream.Coming->Form = ReadAt<uint32>(Data, 24);
	}
	if (Stream.Has[Piece])
	{
		return true;
	}
	Stream.Has[Piece] = true;
	FMemory::Memcpy(Stream.Coming->Sent.GetData() + Offset, Data + kHeader + Named, Length);
	if (++Stream.Got == Pieces)
	{
		Stream.Next = Stream.Coming;
		Stream.Coming.Reset();
	}
	return true;
}

void ULvScreenFeeds::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	StepCameras(DeltaTime);
	KeepFilmsToClock();
	uint8 Buffer[16384];
	uint32 Pending = 0;
	for (int32 Datagrams = 0; Socket && Datagrams < 4000 && Socket->HasPendingData(Pending); ++Datagrams)
	{
		int32 Size = 0;
		if (!Socket->Recv(Buffer, sizeof(Buffer), Size) || Size <= 0)
		{
			break;
		}
		TakePacket(Buffer, Size);
	}
	for (const TPair<FString, TSharedPtr<FLvPictureStream>>& Stream : Streams)
	{
		Draw(Stream.Key, *Stream.Value);
	}
}

void ULvScreenFeeds::Draw(const FString& Name, FLvPictureStream& Stream)
{
	const double Now = FPlatformTime::Seconds();
	if (Stream.Decoding && Stream.Decoding->bDone.load(std::memory_order_acquire))
	{
		const TSharedPtr<FDecoding> Done = MoveTemp(Stream.Decoding);
		Stream.Decoding.Reset();
		if (!Done->bGood)
		{
			if (!Stream.bSaidBad)
			{
				Stream.bSaidBad = true;
				UE_LOG(LogLvStreams, Warning, TEXT("a picture of the stream %s cannot be read (%d bytes)"), *Name, Done->Sent.Num());
			}
		}
		else
		{
			UTexture2D* Texture = StreamPicture(Name);
			if (!Texture || Texture->GetSizeX() != Done->Width || Texture->GetSizeY() != Done->Height)
			{
				Texture = UTexture2D::CreateTransient(Done->Width, Done->Height, PF_B8G8R8A8);
				if (Texture && Texture->GetPlatformData() && Texture->GetPlatformData()->Mips.Num() > 0)
				{
					Texture->SRGB = true;
					Texture->NeverStream = true;    // or the engine declines to redraw it
					Texture->Filter = TF_Bilinear;
					Texture->AddressX = TA_Clamp;
					Texture->AddressY = TA_Clamp;
					void* Kept = Texture->GetPlatformData()->Mips[0].BulkData.Lock(LOCK_READ_WRITE);
					FMemory::Memcpy(Kept, Done->Pixels.GetData(), Done->Pixels.Num());
					Texture->GetPlatformData()->Mips[0].BulkData.Unlock();
					Texture->UpdateResource();
					Pictures.Add(Name, Texture);
				}
			}
			else
			{
				// The pixels are handed over, and freed once they have been drawn.
				TArray<uint8>* Handed = new TArray<uint8>(MoveTemp(Done->Pixels));
				FUpdateTextureRegion2D* Region = new FUpdateTextureRegion2D(0, 0, 0, 0, Done->Width, Done->Height);
				Texture->UpdateTextureRegions(0, 1, Region, Done->Width * 4, 4, Handed->GetData(),
					[Handed](uint8*, const FUpdateTextureRegion2D* Regions) { delete Handed; delete Regions; });
			}
			Stream.LastDrawn = Now;
			Stream.bSaidBad = false;
		}
	}
	if (!Stream.Decoding && Stream.Next)
	{
		Stream.Decoding = MoveTemp(Stream.Next);
		Stream.Next.Reset();
		const TSharedPtr<FDecoding> Job = Stream.Decoding;
		Async(EAsyncExecution::ThreadPool, [Job]()
		{
			DecodePicture(*Job);
			Job->bDone.store(true, std::memory_order_release);
		});
	}
	if (Now - Stream.LastDrawn > kGoneAfter && Pictures.Contains(Name))
	{
		Pictures.Remove(Name);    // the server has stopped sending: a wall with no signal is dark
	}
}
