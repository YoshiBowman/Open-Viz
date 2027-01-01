#pragma once

#include "CoreMinimal.h"
#include "LvRig.h"
#include "Subsystems/WorldSubsystem.h"
#include "vizcore/camera_path.h"
#include "vizcore/follow.h"
#include "LvShowSubsystem.generated.h"

class ALvFixtureActor;
class ALvScreenActor;
class APlayerController;

/** Fired when a show has been laid out in the editor's level; the box encloses its fixtures. */
DECLARE_MULTICAST_DELEGATE_OneParam(FLvShowReadyToEdit, const FBox&);

/**
 * Opens a show when the process is started with -LvShow or -LvShowGdtf: builds a bare stage,
 * spawns the rig and listens for DMX.
 *
 * Started with -game it is the visualizer: a window for watching the rig under live DMX.
 * Nothing can be changed there. The camera is flown like the Unreal Editor's own viewport:
 * the pointer stays free, and the view turns only while the right mouse button is held.
 *
 *   right button + move     look around
 *   W A S D, Q and E        move; down and up
 *   Shift                   four times as fast
 *   wheel                   forward and back
 *   middle button + move    slide the view sideways and up and down
 *   Tab                     switch to game-style mouse (always looking, no pointer) and back
 *
 * Started in the Unreal Editor it is where a show is edited. The rig appears in the level as
 * fixtures that can be selected, moved and turned with the editor's tools; universe, address
 * and mode are in each one's Details panel. Whatever differs from the rig file is saved, as it
 * happens, to an edits file beside the MVR (vizcore/show_edits.h), and both the editor and the
 * visualizer lay that over the MVR the next time the show is opened. Pressing Play in the
 * editor shows the rig as the visualizer would.
 *
 *   -LvShow=<.mvr>            the rig to open
 *   -LvShowGdtf=<.gdtf>       or: a row of one fixture type, to look at it
 *   -LvShowGdtfMode=<name>    its DMX mode (default: the file's first)
 *   -LvShowCount=<n>          how many of it (default 6)
 *   -LvScenery=0|1            also put the rig file's stage, trusses and set pieces on stage (default 1)
 *   -LvProtocol=artnet|sacn   default artnet
 *   -LvDmxAddress=<ip>        the network address to listen on (default 127.0.0.1)
 *   -LvDmxVia=<name>@<ip>     only changes what is reported: the data really comes from there, through Openviz's relay
 *   -LvExposure=<stops>       default -8, which suits photometric fixtures
 *   -LvHaze=<density>         fog density, 0 to 0.5 (default 0.06)
 *   -LvAmbient=<0..1>         house lights: an even light on everything (default 0, off)
 *   -LvFloor=<0..1>           how rough the stage floor is: 0 a mirror, 1 matte (default 0.8)
 *   -LvWet=<0..1>             water on the stage: 0 dry, a third damp, two thirds puddles, 1 under water
 *   -LvFloorBeams=0           beams in haze do not show in a smooth or wet floor
 *   -LvRain=1                 raindrops draw rings in the puddles
 *   -LvFloorShade=<0..1>      its colour, black to white (default 0.14, a dark grey)
 *   -LvBloom=<0..4>           how far bright parts glow into what is around them (default 0.675, the engine's)
 *   -LvMotionBlur=0|1         what moves fast is blurred along its path (default 1)
 *   -LvCameraAt=<x,y,z>       where the view starts, in centimetres (default: in front of the rig)
 *   -LvCameraLook=<x,y,z>     and what it looks at
 *   -LvView=<1..9>            start at that stored view; -LvStoreView=<1..9> stores the starting view under that number
 *   -LvMouseLook=hold|always  hold: look while the right button is held (default); always: game style
 *   -LvLookSpeed=<0.2..3>     how far the view turns for a given mouse movement (default 1)
 *   -LvMoveSpeed=<cm/s>       flying speed (default 600)
 *   -LvInvertY=0|1            mouse up looks down
 *   -LvBeams=cone|fog         cone: every beam drawn on its own cone (default); fog: beams only light the fog
 *   -LvBeamShadows=0|1        whether what stands in a beam cuts the part of it behind (default 1)
 *   -LvHazers=0|1             whether fog and haze machines in the rig, driven by DMX, add to the haze (default 1)
 *   -LvHazeDrift=<0..1>       how unevenly the haze hangs in the beams: 0 even, 1 thinning to nothing in places (default 0.4)
 *   -LvShadows=0|1            default 0
 *   -LvMegaLights=0|1         default: whatever the project is set to
 *   -LvBeamRes=<25..100>      draw beams in haze at this percentage of the picture's resolution (default 100)
 *   -LvAdaptBeams=0|1         lower that by itself while the picture runs slower than 30 frames a second, and put it back when it does not (default 1)
 *   -LvShowUnplaced=0|1       also show fixtures the rig file gives no place: they all stand in one spot (default 0)
 *   -LvPicture=<file>         Openviz's picture settings as JSON, looked at twice a second: what changes there is taken up
 *                             while the show is open (exposure, haze and its drifts, house lights, beam style, detail and
 *                             shadows, shadows on surfaces, MegaLights, hazers, the camera's mouse mode and speeds)
 *   -LvIdleLook=0|1           light fixtures at their defaults until DMX arrives (default 1)
 *   -LvDmx=<slot:level,...>   with the idle look: these levels in these slots of every fixture, slots counted
 *                             from the fixture's own first. For seeing a gobo or a prism without a console
 *   -LvSelection=<file>       the fixtures selected in Openviz or on the console, as JSON {"fixtures": [uuid, ...]}, looked at
 *                             five times a second: each is marked with a box round its housing while watching
 *   -LvPictures=<folder>      where the P key saves pictures (default: the project's Saved/Screenshots)
 *   -LvShot=<file>            save a screenshot, -LvShotAfter=<seconds> in (default 8)
 *   -LvViewSelfTest           press the view keys the way a hand would (through the engine's input), check what they do, then quit
 *   -LvShotQuit               and quit once it is saved
 *   -LvProjection=orthographic  start with the orthographic camera, two seconds in, for checks and pictures
 *   -LvPanorama=<width>       take a 360-degree picture's six views by itself, -LvPanoramaAfter=<seconds> in (default 10);
 *                             with -LvShotQuit, quit once they are saved. Openviz asks with the word "panorama" and a width
 *   -LvShowDump=<file>        write where every fixture is and how it is patched, for checks
 *   -LvQuitAfter=<seconds>    quit by itself, for checks
 *   -LvExec=<command>@<s>     run an engine console command that many seconds in, for looking into the picture's cost ("ProfileGPU@30")
 *   -LvFixtureLibrary=<dir>   the folder of GDTF files that fixtures added in Openviz take their types from
 *   -LvScreens=<file>         what the show's screens show, and screens added in Openviz (default: "<show>.screens.json" beside the show)
 *   -LvPieces=<file>          the set pieces added in Openviz: decks, drapes, trusses (default: "<show>.pieces.json" beside the show)
 *   -LvProjectors=<file>      the show's projectors and what they throw (default: "<show>.projectors.json" beside the show)
 *   -LvProjectorSquare        projectors throw the square their light function is drawn in (red across, green down), for checks
 *   -LvEditSelfTest           in the editor: move, re-patch and re-mode three fixtures and move an added screen, then quit
 *   -LvEditDeleteTest         in the editor: delete the last fixture of the rig file and the last added one, then quit
 *
 * While watching: 1 to 9 go to a stored view, Shift with 1 to 9 stores the present one (kept
 * beside the show), 0 goes back to where the view began, P saves a picture. O switches between a
 * perspective and an orthographic camera (seen from so far off through so narrow a lens that nothing
 * leans); there the right mouse button turns the view about its middle, the wheel zooms, and W A S D
 * and the middle button slide it. T, F and L show the rig as a plot does, orthographic: from above,
 * from the house, and from stage left.
 *
 *   -LvCommands=<file>        Openviz's word to a visualizer that is open, as JSON {"serial", "command", "value"}, and under
 *                             "all" the last dozen of them: looked at several times a second, and each done whose serial is new. "view" with "1" to "9", "0", "top",
 *                             "front" or "side"; "store" with "1" to "9"; "projection" with "orthographic", "perspective" or "toggle"; "follow" with whom and how ("piece-3:waist:smooth:stay", vizcore/follow.h) or "off"; "picture" with "" (as on screen) or "3840x2160";
 *                             "panorama" with the stitched picture's width ("8192"): six views, logged "panorama: views saved";
 *                             "record" with "start" or "stop": a video of the window, into -LvVideos.
 *   -LvVideos=<folder>        where videos recorded while watching go
 *   -LvRender=<file.dmxrec>   render this DMX recording into the movie -LvRenderOut=<file.mov>, frame by frame at
 *                             -LvRenderRate=<n> frames a second (default 30), every frame drawn in full at a fixed clock,
 *                             with only the recording's levels heard; then quit. The camera is at -LvRenderView=<0..9>
 *                             (a stored view, 0 the start), or follows -LvRenderPath=<view@seconds,...>, easing from
 *                             each view to the next ("1@0,1@4,3@8": view 1, held four seconds, then to view 3 by eight).
 *                             -LvRenderFollow=<whom and how@seconds,...>: from there on it is turned to a performer, or travels along with them
 *                             ("piece-3:waist:smooth:stay@0,off@12")
 *   -LvFollow=<whom and how>  follow a performer from two seconds in on, for checks
 *
 * What happened is logged in lines starting "LvShow:", which the launcher reads.
 *
 * While a show is open, in the visualizer or in the editor, the files Openviz keeps beside it are
 * looked at twice a second and what changed in them is taken up at once: fixtures moved,
 * re-patched, renamed, added or taken out (the edits), fixture files that stand in for types and
 * which way a type's pan and tilt run (the types), layers and classes shown or not (the hidden
 * list), and what the screens show.
 */
class FLvVideo;
class FLvLightMeter;
namespace viz { class DmxRecordingReader; class MovieWriter; }

UCLASS()
class LVSHOW_API ULvShowSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual bool ShouldCreateSubsystem(UObject* Outer) const override;
	virtual void OnWorldBeginPlay(UWorld& InWorld) override;
	virtual void Deinitialize() override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;
	virtual bool IsTickableInEditor() const override { return true; }

	/** For editor-only code that wants to react, such as framing the viewport on the rig. */
	static FLvShowReadyToEdit& OnReadyToEdit();

protected:
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:
	void Start(UWorld& World);
	void SpawnRig(UWorld& World, const FString& MvrPath);
	void SpawnAmbient(UWorld& World, float Level);
	void ApplyMouseMode(APlayerController& Controller);
	void UpdateCamera();
	TArray<ALvFixtureActor*> LiveFixtures() const;
	void SaveEdits();
	void StepSelfTest();
	void WriteDump(const FString& Path) const;
	void SpawnPreview(UWorld& World, const FString& GdtfPath);
	TArray<ALvScreenActor*> SpawnScreens(UWorld& World, const FString& MvrPath);
	void ReportScreens();
	void FollowScreensFile(UWorld& World);
	void LeaveWallsToScreens(const TArray<struct FLvScreenSetting>& Settings);
	void HideByLayerAndClass(AActor& Actor) const;
	/** Gives a fixture the picture settings every fixture of the show has: for those built at the start and those built later. */
	void DressFixture(ALvFixtureActor& Fixture);
	/** The one place that says whether a fixture is to be seen, lit and ticking: its layer and class, a screen in its place, and whether it has a place at all. */
	void ShowOrHide(ALvFixtureActor& Fixture);
	bool IsHiddenByChoice(const FString& Layer, const FString& Class) const;
	bool ReadHidden();
	void ApplyHidden(UWorld& World);
	void FollowShowFiles(UWorld& World);
	void GiveLooks();
	void WatchFrameRate(float DeltaTime);
	void FollowPictureFile(UWorld& World);
	void FollowCommands();
	void PlanView(const FString& Which);
	/** "orthographic", "perspective" or "toggle": the O key, Openviz's command "projection". */
	void SetProjection(const FString& Which);
	/** Back to the perspective camera, framed as the orthographic view was at the stage's middle. */
	void LeaveOrtho();
	FBox StageBounds() const;
	/** The middle of what is on stage, the floor under it included: what views are framed on. */
	FVector ViewCentre() const;
	/** The orthographic view framed as a perspective view from `From` shows the stage's middle, and back. */
	void OrthoFromView(const FVector& From, const FRotator& Turn, FVector& OutPivot, double& OutWidth) const;
	FVector ViewFromOrtho() const;
	void PlaceOrtho();
	/** The haze and the engine's reach set for the camera's distance (LvStage::SetViewRange), or put back. */
	void SetOrthoRange(bool bOn);
	void UpdateOrthoCamera(APlayerController& Controller, APawn& Pawn);
	void SpawnPieces(UWorld& World);
	void FollowPiecesFile(UWorld& World);
	// Projectors (<show>.projectors.json): built, changed where they stand and taken away as the file says, twice a second.
	void SpawnProjectors(UWorld& World);
	void FollowProjectorsFile(UWorld& World);
	void ReportProjectors();
	// PosiStageNet (-LvPsnPort): what Openviz's receiver passes on, on this computer's own address, of
	// a tracking system's trackers. Set pieces given a tracker follow it, only while watching.
	void OpenPsn(int32 Port);
	void ClosePsn();
	void FollowTrackers();
	struct FFollower
	{
		TWeakObjectPtr<class ALvSceneryActor> Actor;
		int32 Tracker = 0;
		bool bHeight = false;        // its height too; otherwise it keeps its own
		double Z = 0.0;              // its own height and turn, in the rig file's terms
		double Turn = 0.0;
		double RotationX = 0.0;
		double RotationY = 0.0;
		FString Name;
		bool bSaid = false;          // logged once that it follows
	};
	TArray<FFollower> Followers;
	// Performers: every set piece added in Openviz, by its id, for cameras to follow; those with a path of their
	// own (vizcore/follow.h) walk it while watched, by the timeline's clock where one plays, and in a video by its own.
	struct FPerformer
	{
		TWeakObjectPtr<class ALvSceneryActor> Actor;
		FString Name;
		viz::WalkPath Walk;
		double X = 0.0;              // their own place and turn, in the rig file's terms
		double Y = 0.0;
		double Z = 0.0;
		double Turn = 0.0;
		double Facing = 0.0;         // the turn they have now
		double RotationX = 0.0;      // a thing that moves tipped over stays so
		double RotationY = 0.0;
		double Height = 175.0;       // centimetres
		bool bPerson = false;        // turns the way it walks; anything else is moved as it stands
		bool bTracked = false;       // a tracking system moves it instead
		// Somebody in clothes takes steps: the figure standing, then at each moment of a stride, and how far they have walked.
		TArray<UStaticMesh*> Steps;    // kept alive by the fixture library, which has them all
		FVector2D Was = FVector2D::ZeroVector;
		double Walked = 0.0;
		double Still = 1.0;          // seconds since they last moved
		int32 Shown = 0;
	};
	TMap<FString, FPerformer> Performers;
	double WalkTime() const;
	void WalkPerformers(double Seconds, double DeltaTime);
	void TellPerformers();
	FVector HomeOf(const FPerformer& Performer) const;
	// The window's own camera following one of them (Openviz's word "follow", -LvFollow=, and in a video -LvRenderFollow=).
	TOptional<viz::Follow> Following;
	viz::Hand FollowHand;
	FVector FollowFrom = FVector::ZeroVector;    // where the camera stands, or for one that travels along, would if they were at home
	double FollowLens = 90.0;                    // degrees across, eased from the lens it had
	double FollowLensBefore = 90.0;
	FString FollowOnStart;
	TArray<TPair<double, FString>> RenderFollows;    // in a video: from when on whom ("off": nobody), in the order of their times
	int32 RenderFollowing = -1;                  // which of them holds
	FVector RenderFollowShift = FVector::ZeroVector;    // for one that travels along: where they stood when it began, back to their own place
	double RenderFollowed = -1.0;                // the video's moment the camera was last pointed for
	void BeginFollow(const viz::Follow& Follow, const FPerformer& Whom, const FVector& From, const FRotator& Turn, bool bCut);
	void StartFollowing(const FString& Value);
	void StopFollowing();
	void PointAtPerformer(APlayerController& Controller, APawn& Pawn, const viz::Follow& Follow, FVector From, double Seconds, bool bEaseLens);
	TArray<TWeakObjectPtr<class ALvSceneryActor>> People;    // added pieces that are people: not surfaces to read light on

	// Light levels (the M key, or Openviz's word "meter"): what the beams give on the floor and on
	// what stands on it, in lux, drawn over it in false colour (LvLightMeter.h).
	TSharedPtr<FLvLightMeter> Meter;
	double NextMeterSay = 0.0;
	bool bMeterOnStart = false;      // -LvMeter=1: on once the stage has settled
	bool bOrthoOnStart = false;      // -LvProjection=orthographic: likewise
	void SetMeter(const FString& How);
	void FollowMeter();
	class FSocket* PsnSocket = nullptr;
	TMap<int32, FVector> Trackers;   // where each tracker was last heard, in the rig file's terms (millimetres)
	TMap<int32, FString> TrackerNames;
	TSet<int32> TrackersSaid;
	void ApplyHaze();
	void SetBeamDetail(float Percent);
	bool PlaceCamera(UWorld& World);
	FString ViewsPath() const;
	void LoadViews();
	void SaveViews() const;
	void TellViews() const;
	void FollowViewsFile();
	void TidyRenderThread();         // on a Mac: lets go of what the engine's RHI thread has been lent
	double NextTidy = 10.0;
	bool bKeepTemporaries = false;
	mutable FDateTime ViewsStamp;    // the views file as last read or written here
	void GlideTo(const FVector& Location, const FRotator& Rotation);
	void TakePicture(int32 Width = 0, int32 Height = 0);
	// Has the engine draw the present view once at that size and write it to `Path` (a PNG).
	void RequestPicture(const FString& Path, int32 Width, int32 Height);
	// A 360-degree picture: six square views 90 degrees wide, taken one after another from where the
	// camera stands (ahead, right, behind, left, up, down), which Openviz stitches.
	void StartPanorama(int32 Width);
	void StepPanorama();
	void AimPanorama();
	void FinishPanorama(bool bSaved);

	// Video: what the window shows, into a movie (LvVideo.h). Live while watching, on Openviz's word;
	// or a DMX recording rendered frame by frame at a fixed time step (-LvRender).
	TSharedPtr<FLvVideo> Video;
	FString VideosFolder;            // -LvVideos: where live recordings go
	void StartVideo();
	void FollowVideo();
	bool IsFilming() const;
	FString RenderRecording;         // -LvRender: the recording to render
	FString RenderOut;               // -LvRenderOut: the movie it goes into
	int32 RenderRate = 30;           // -LvRenderRate: frames a second
	int32 RenderView = 0;            // -LvRenderView: the stored view to render from, 0 the start
	TArray<TPair<int32, double>> RenderPath;    // -LvRenderPath=1@0,1@4,3@8: the views the camera is at, and when; it eases from one to the next
	bool ViewOf(int32 Index, FVector& OutLocation, FRotator& OutRotation) const;
	void PlaceRenderCamera(double Seconds);
	int32 RenderWarmup = 60;         // frames drawn at the recording's start before the movie begins, for things to settle
	int32 RenderStage = 0;           // 0 not rendering, 1 waiting for the stage, 2 settling, 3 recording, 4 finishing
	int64 RenderFrame = 0;
	int64 RenderFrames = 0;          // how many the movie will have
	double RenderSaidAt = 0.0;
	double RenderBegan = 0.0;     // by the clock on the wall, for films that go by it
	TSharedPtr<viz::DmxRecordingReader> Reader;
	void StepRender();
	// A render at a size of its own (-LvRenderSize=3840x2160), larger than the window can be: each
	// frame is the engine's high-resolution shot of it, taken while the clock stands nearly still,
	// and written into the movie here rather than by FLvVideo.
	FIntPoint RenderSize = FIntPoint::ZeroValue;
	int32 SizedStep = 0;             // 0 give the frame its DMX and camera, 1 ask for its shot, 2 wait for the shot
	FString SizedShot;
	int64 SizedSeenSize = -1;
	double SizedSeenAt = 0.0;
	double SizedAskedAt = 0.0;
	TSharedPtr<viz::MovieWriter> SizedMovie;
	bool StepSizedRender();

	/** Views stored with the number keys, kept beside the show as "<show>.views.txt". */
	struct FView
	{
		bool bStored = false;
		FVector Location = FVector::ZeroVector;
		FRotator Rotation = FRotator::ZeroRotator;
	};
	FView Views[9];
	FView StartView;             // where the view began: the 0 key goes back to it
	bool bGliding = false;       // on the way to a recalled view
	double GlideStarted = 0.0;
	double GlideSeconds = 0.5;      // how long the glide under way takes
	double GlideWanted = 0.5;       // and the next one will
	int32 GlideThen = -1;           // the view it is to go on to without resting at that one, and in how long; -1: none
	double GlideThenSeconds = 0.5;
	static constexpr double kCoast = 0.5;    // seconds it goes on by itself, waiting to be told of that view
	viz::CameraKey GlideFrom, GlideEnd;     // the glide under way, by the subsystem's own clock
	viz::CameraSpeed GlideLeaving, GlideReaching;
	bool GlidesOn() const;
	static viz::CameraKey CameraKeyOf(const FVector& Location, const FRotator& Rotation, double Seconds);
	static void PlaceCamera(APlayerController& Controller, APawn& Pawn, const viz::CameraKey& Key);
	FString PicturesFolder;      // where the P key saves pictures

	TArray<TWeakObjectPtr<ALvFixtureActor>> Fixtures;
	TArray<TWeakObjectPtr<class ALvSceneryActor>> Pieces;
	TArray<TWeakObjectPtr<ALvScreenActor>> Screens;
	// The show's files as last seen: when each was changed, and what the two that say how the rig stands held.
	FDateTime EditsStamp;
	FDateTime TypesStamp;
	FDateTime HiddenStamp;
	FString EditsSeen;
	FString TypesSeen;
	double NextFilesLook = 0.0;
	double NextPictureLook = 0.0;
	bool bReconciling = false;       // fixtures are being taken away by us, not by someone in the editor
	TArray<TWeakObjectPtr<class ALvSceneryActor>> AddedPieces;    // the set pieces added in Openviz
	FString PiecesFile;
	FDateTime PiecesStamp;
	TArray<TWeakObjectPtr<class ALvProjectorActor>> Projectors;
	TMap<FString, FString> ProjectorsSaid;    // what was last logged about each projector's picture, by id
	TMap<TWeakObjectPtr<class ALvProjectorActor>, FTransform> ProjectorsPlaced;    // where each was put: one moved in the editor is written back (SaveProjectorMoves)
	void SaveProjectorMoves();
	FString ProjectorsFile;
	FDateTime ProjectorsStamp;
	FString SelectionFile;           // what is selected in Openviz or on the console (-LvSelection): those fixtures are marked
	FDateTime SelectionStamp;
	double NextSelectionLook = 0.0;
	TArray<TWeakObjectPtr<ALvFixtureActor>> Selected;
	bool bSelectionSaid = false;
	void FollowSelection();
	void MarkSelected();
	FString CommandsFile;            // Openviz's word to an open visualizer: views to go to, pictures to take
	FString CommandsText;            // the file as last read: its time only says in which second it changed
	int64 CommandSerial = -1;        // the last of them that was done
	void DoCommand(const FString& Command, const FString& Value);
	double NextCommandsLook = 0.0;
	// Orthographic (2026-10-28): not the engine's orthographic camera, whose parallel rays the beam shader
	// does not know, but the ordinary one far back along the view through a lens so narrow that nothing
	// leans: framed on a middle (OrthoPivot), looking OrthoTurn, OrthoWidth across. The flat views are
	// orthographic views from set directions; bOrthoChosen says the O key (or Openviz) asked for it, so
	// that a stored view is gone to orthographically, while a flat view taken from a perspective view
	// gives way to perspective again.
	bool bOrtho = false;
	bool bOrthoChosen = false;
	FVector OrthoPivot = FVector::ZeroVector;
	FRotator OrthoTurn = FRotator::ZeroRotator;
	double OrthoWidth = 2000.0;
	float PerspectiveFov = 90.0f;
	bool bOrthoGliding = false;
	FVector OrthoGlideFrom = FVector::ZeroVector;
	FVector OrthoGlideTo = FVector::ZeroVector;
	FQuat OrthoGlideFromTurn = FQuat::Identity;
	FQuat OrthoGlideToTurn = FQuat::Identity;
	double OrthoGlideFromWidth = 2000.0;
	double OrthoGlideToWidth = 2000.0;
	float OrthoNear = 0.0f;          // the view range last set for it
	float OrthoFar = 0.0f;
	float NearClipBefore = 10.0f;    // the engine's near clipping plane while perspective
	bool bNearClipSaved = false;
	// The perspective view the orthographic one was made from, given back as it was if the
	// orthographic view has not been moved since (it may have been levelled on the way in).
	FVector PerspectiveFrom = FVector::ZeroVector;
	FRotator PerspectiveTurn = FRotator::ZeroRotator;
	bool bOrthoMoved = true;
	FString FilmClockFile;           // how a timeline that Openviz plays runs, for the films on screens; and what it said last
	FString FilmClockText;
	void FollowFilmClock();

	/** What a timeline has screens show, from when on, in the order of their times; and what of it holds now, by the screen's id in capitals. */
	struct FScreenMark
	{
		double At = 0.0;
		FString Screen;    // its id, or a section's
		FString Source;
		FString Value;
	};
	TArray<FScreenMark> ScreenMarks;
	TMap<FString, FScreenMark> ScreensByTimeline;
	bool bScreensByTimelineChanged = false;
	bool bFilmClockFollows = false, bFilmClockPlays = false;
	double FilmClockAt = 0.0, FilmClockEpoch = 0.0, FilmClockUntil = 0.0;
	void ReadScreenMarks(const TArray<TSharedPtr<class FJsonValue>>& From);
	void ShowScreensAt(double Place, bool bFollows);
	FString PictureFile;             // Openviz's picture settings, taken up while the show is open
	FDateTime PictureStamp;
	float ExposureNow = -8.0f;
	float AmbientNow = 0.0f;
	float FloorShade = 0.14f;        // the floor's colour, 0 black to 1 white
	float FloorRoughness = 0.8f;     // 0 a mirror, 1 matte
	float Wet = 0.0f;                // water on the stage: 0 dry to 1 under water
	bool bRain = false;              // drops fall into it
	float BloomNow = 0.675f;         // how far bright parts glow: the engine's bloom
	bool bMotionBlur = true;
	TWeakObjectPtr<class ASkyLight> AmbientLight;
	bool bShowUnplaced = false;
	// The picture settings every fixture gets, kept for fixtures that are built later.
	bool bSurfaceShadows = false;
	bool bBeamShadowsOn = true;
	bool bFloorBeams = true;         // beams in haze show in a floor that mirrors
	float HazeDriftSetting = 0.4f;
	TArray<TPair<int32, uint8>> Poked;
	// How fast the picture runs, and the beam detail that is lowered while it runs too slowly.
	bool bAdaptBeams = true;
	float BeamDetailSetting = 100.0f;    // what was asked for
	float BeamDetailNow = 100.0f;        // what it is drawn at
	double FrameSeconds = 0.0;
	int32 FrameCount = 0;
	double SlowestFrame = 0.0;
	double NextFrameLook = 0.0;
	double NextFrameSay = 0.0;
	double LastRaised = -100.0;
	TArray<FString> ScreensSaid;     // what was last logged about each screen's picture
	TSet<TWeakObjectPtr<ALvFixtureActor>> BehindScreens;    // fixtures left out because a screen stands in for them
	bool bScreensSettled = true;     // nothing more to say about them
	FString ScreensFile;             // where Openviz keeps what the screens show; watched while the show runs
	FDateTime ScreensStamp;          // when that file was last changed, as last seen
	// In the editor: where each screen added in Openviz was put, so that one moved, turned or
	// scaled there is written back into the screens file (SaveScreenMoves), as fixtures are into the edits.
	TMap<TWeakObjectPtr<ALvScreenActor>, FTransform> ScreensPlaced;
	void SaveScreenMoves();
	FString ScreensShape;            // which screens there are and where: if this changes they are built again
	double NextScreensLook = 0.0;
	TSet<FString> HiddenLayers;      // chosen in Openviz not to be shown
	TSet<FString> HiddenClasses;
	TSet<FString> HiddenFixtureIds;  // the fixtures of groups hidden in Openviz, by uuid in capitals
	bool IsFixtureHiddenByChoice(const ALvFixtureActor& Fixture) const;
	TSet<int32> LiveUniverses;
	FString Listening;
	FString ShowPath;            // the MVR being shown; empty for a fixture preview
	FString LibraryFolder;       // where Openviz keeps its fixture types, for fixtures added to a show
	TArray<FString> RemovedUuids;    // fixtures of the MVR taken out of the show: kept when the edits are saved
	TArray<FLvObjectEdit> ObjectEdits;    // and what was changed about the MVR's scenery
	TArray<ALvSceneryActor*> LiveScenery() const;
	void FollowScenery(UWorld& World);
	FDelegateHandle ActorDeletedHandle;
	void OnActorDeleted(AActor* Actor);
	int32 SelfTestKind = 0;      // 0: move, re-patch and re-mode; 1: delete two fixtures
	FString LastSavedEdits;      // the edits file's text as last written, or as found
	double NextSave = 0.0;
	double QuitAfter = -1.0;
	FString ExecCommand;         // -LvExec: an engine console command, and when it is due
	double ExecAt = -1.0;
	int32 SelfTestStage = -1;    // -1: not asked for
	double SelfTestAt = 0.0;
	bool bEditing = false;       // in the editor's own world, as opposed to playing
	// Haze: the setting, and what the rig's own machines add to it, following their DMX with the
	// slowness of real haze (it builds over a quarter of a minute and clears over a minute).
	float HazeSetting = 0.06f;
	bool bRigHaze = true;
	bool bConeBeams = true;
	int32 Hazers = 0;            // fixtures with a fog or haze channel
	double HazeAdded = 0.0;      // density the machines have put into the air so far
	double HazeApplied = -1.0;   // what the fog and the cones were last set to
	double NextHazeLook = 0.0;
	void FollowHazers(float DeltaTime);
	bool bCameraControl = false; // the visualizer's camera is being flown by UpdateCamera
	// The number keys: when each was pressed (-1 while it is not), and whether holding it has stored a view already.
	double NumberHeldSince[10];
	bool bNumberStored[10];
	void StoreView(int32 Index);
	void RecallView(int32 Index);
	void AskView(const FString& Value);    // "3", "3:12", "3:12>5:8", "top", "front", "side"
	// -LvViewSelfTest: the keys pressed in turn and what was expected of them.
	int32 ViewTestStage = -1;
	double ViewTestAt = 0.0;
	double ViewTestBegan = 0.0;
	int32 ViewTestPassed = 0;
	int32 ViewTestFailed = 0;
	FVector ViewTestFrom = FVector::ZeroVector;
	FRotator ViewTestFromTurn = FRotator::ZeroRotator;
	void StepViewTest();
	void PressKey(const FKey& Key, bool bDown);
	bool bAlwaysLook = false;
	bool bInvertY = false;
	float LookSpeed = 1.0f;
	float MoveSpeed = 600.0f;
	FString ShotPath;
	int32 PanoramaStep = -1;         // the view being taken, 0 to 5; -1: no panorama under way
	int32 PanoramaWidth = 0;         // the stitched picture's width
	int32 PanoramaSide = 0;          // each view's pixels across and down
	FString PanoramaPrefix;          // the views are "<prefix>0.png" to "<prefix>5.png"
	double PanoramaAt = 0.0;         // when the view set up is taken; once asked for, when to give up
	bool bPanoramaAsked = false;
	int64 PanoramaSeenSize = -1;     // the present view's file size when last looked at
	double PanoramaSeenAt = 0.0;
	FRotator PanoramaFrom;           // where the camera looked before, to go back to
	int32 PanoramaOnStart = 0;       // -LvPanorama=<width>: one taken by itself, for checks
	double PanoramaOnStartAt = 10.0;
	double ShotAfter = 8.0;
	double Elapsed = 0.0;
	double NextStatus = 0.0;
	double QuitAt = -1.0;
	bool bIdleLook = true;
	bool bShotTaken = false;
	bool bCameraPlaced = false;
	bool bActive = false;
};
