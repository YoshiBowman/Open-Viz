#include "LvFilmReader.h"

#include "Misc/Paths.h"

#if PLATFORM_MAC

#include "Apple/ScopeAutoreleasePool.h"
#include "Apple/PreAppleSystemHeaders.h"
// Apple's headers have an FVector, a check and a verify of their own (the engine does the same in MacSystemIncludes.h).
#pragma push_macro("check")
#pragma push_macro("verify")
#undef check
#undef verify
#define FVector FVectorWorkaround
#include <AVFoundation/AVFoundation.h>
#include <CoreMedia/CoreMedia.h>
#include <CoreVideo/CoreVideo.h>
#undef FVector
#pragma pop_macro("verify")
#pragma pop_macro("check")
#include "Apple/PostAppleSystemHeaders.h"

namespace
{
	class FMacFilmReader final : public FLvFilmReader
	{
	public:
		virtual ~FMacFilmReader() override
		{
			Close();
			[Track release];
			[Asset release];
		}

		bool Begin(const FString& Path)
		{
			SCOPED_AUTORELEASE_POOL;
			Asset = [[AVURLAsset alloc] initWithURL:[NSURL fileURLWithPath:Path.GetNSString()] options:@{AVURLAssetPreferPreciseDurationAndTimingKey : @YES}];
			PRAGMA_DISABLE_DEPRECATION_WARNINGS    // asked for at once: nothing else can go on without it
			Track = [[[Asset tracksWithMediaType:AVMediaTypeVideo] firstObject] retain];
			PRAGMA_ENABLE_DEPRECATION_WARNINGS
			if (!Track)
			{
				return false;
			}
			Size = FIntPoint(FMath::RoundToInt32(Track.naturalSize.width), FMath::RoundToInt32(Track.naturalSize.height));
			Seconds = CMTimeGetSeconds(Asset.duration);
			return Size.X > 0 && Size.Y > 0 && Size.X <= 16384 && Size.Y <= 16384 && FMath::IsFinite(Seconds) && Seconds > 0.0 && ReadFrom(0.0);
		}

		virtual bool PictureAt(double At, TArray<uint8>& OutPoints) override
		{
			SCOPED_AUTORELEASE_POOL;
			const double Local = FMath::Fmod(FMath::Max(At, 0.0), Seconds);
			if (Local < Asked && !ReadFrom(Local))    // it begins again
			{
				return false;
			}
			Asked = Local;
			// Every picture up to that moment is taken in turn, the last of them being the one that stands.
			CMSampleBufferRef Stands = nullptr;
			while (Next && NextAt <= Local + 0.0005)
			{
				if (Stands)
				{
					CFRelease(Stands);
				}
				Stands = Next;
				Next = nullptr;
				Fetch();
			}
			const bool bCopied = Stands && Copy(Stands, OutPoints);
			if (Stands)
			{
				CFRelease(Stands);
			}
			return bCopied;
		}

	private:
		AVURLAsset* Asset = nil;
		AVAssetTrack* Track = nil;
		AVAssetReader* Reader = nil;
		AVAssetReaderTrackOutput* Output = nil;
		CMSampleBufferRef Next = nullptr;    // the picture after the one that stands, and from when
		double NextAt = 0.0;
		double Asked = -1.0;

		void Close()
		{
			if (Next)
			{
				CFRelease(Next);
				Next = nullptr;
			}
			[Reader cancelReading];
			[Output release];
			[Reader release];
			Output = nil;
			Reader = nil;
		}

		bool ReadFrom(double From)
		{
			Close();
			Asked = -1.0;
			NSError* Error = nil;
			Reader = [[AVAssetReader alloc] initWithAsset:Asset error:&Error];
			if (!Reader)
			{
				return false;
			}
			Output = [[AVAssetReaderTrackOutput alloc] initWithTrack:Track outputSettings:@{(NSString*)kCVPixelBufferPixelFormatTypeKey : @(kCVPixelFormatType_32BGRA)}];
			Output.alwaysCopiesSampleData = NO;
			if (![Reader canAddOutput:Output])
			{
				return false;
			}
			[Reader addOutput:Output];
			Reader.timeRange = CMTimeRangeMake(CMTimeMakeWithSeconds(From, 90000), kCMTimePositiveInfinity);
			if (![Reader startReading])
			{
				return false;
			}
			Fetch();
			return Next != nullptr;
		}

		void Fetch()
		{
			// Samples without a picture say only that something ended: they are passed over.
			for (Next = [Output copyNextSampleBuffer]; Next && !CMSampleBufferGetImageBuffer(Next); Next = [Output copyNextSampleBuffer])
			{
				CFRelease(Next);
			}
			NextAt = Next ? CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(Next)) : 0.0;
		}

		bool Copy(CMSampleBufferRef Sample, TArray<uint8>& OutPoints)
		{
			CVImageBufferRef Image = CMSampleBufferGetImageBuffer(Sample);
			if (!Image || CVPixelBufferLockBaseAddress(Image, kCVPixelBufferLock_ReadOnly) != kCVReturnSuccess)
			{
				return false;
			}
			const uint8* From = static_cast<const uint8*>(CVPixelBufferGetBaseAddress(Image));
			const int32 Wide = static_cast<int32>(CVPixelBufferGetWidth(Image)), High = static_cast<int32>(CVPixelBufferGetHeight(Image));
			const SIZE_T Stride = CVPixelBufferGetBytesPerRow(Image);
			const bool bGood = From && Wide == Size.X && High == Size.Y;
			if (bGood)
			{
				OutPoints.SetNumUninitialized(Size.X * Size.Y * 4);
				for (int32 Row = 0; Row < High; ++Row)
				{
					FMemory::Memcpy(OutPoints.GetData() + static_cast<SIZE_T>(Row) * Size.X * 4, From + Row * Stride, static_cast<SIZE_T>(Wide) * 4);
				}
			}
			CVPixelBufferUnlockBaseAddress(Image, kCVPixelBufferLock_ReadOnly);
			return bGood;
		}
	};
}

TUniquePtr<FLvFilmReader> FLvFilmReader::Open(const FString& Path)
{
	TUniquePtr<FMacFilmReader> Made = MakeUnique<FMacFilmReader>();
	return FPaths::FileExists(Path) && Made->Begin(Path) ? TUniquePtr<FLvFilmReader>(MoveTemp(Made)) : nullptr;
}

#else

TUniquePtr<FLvFilmReader> FLvFilmReader::Open(const FString& Path)
{
	return nullptr;
}

#endif
