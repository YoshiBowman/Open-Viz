using UnrealBuildTool;

public class LightingVizEditorTarget : TargetRules
{
	public LightingVizEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		// The engine's own newest, by name: with an older one Unreal 5.9 asks for an upgrade every time the project is opened,
		// and the one it asks for does not exist in 5.8.
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_8;
		ExtraModuleNames.Add("LightingViz");
	}
}
