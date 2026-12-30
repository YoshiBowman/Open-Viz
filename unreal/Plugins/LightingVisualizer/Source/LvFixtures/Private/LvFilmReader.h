#pragma once

#include "CoreMinimal.h"

/**
 * A film read picture by picture, at whatever moment is asked for: for videos rendered frame by frame,
 * where the engine's media player would play it by the clock on the wall and not by the video's.
 * On a Mac through AVFoundation, as the media player's films are; elsewhere there is none yet.
 */
class FLvFilmReader
{
public:
	virtual ~FLvFilmReader() = default;

	/** Null if the film cannot be read this way. */
	static TUniquePtr<FLvFilmReader> Open(const FString& Path);

	FIntPoint GetSize() const { return Size; }
	double GetSeconds() const { return Seconds; }

	/**
	 * The picture that stands at `At` seconds, the film beginning again when it is over: four bytes a
	 * point, blue first, row by row from the top. False if it is the one that was given last.
	 */
	virtual bool PictureAt(double At, TArray<uint8>& OutPoints) = 0;

protected:
	FIntPoint Size = FIntPoint::ZeroValue;
	double Seconds = 0.0;
};
