using System.Numerics;
using System.Text.Json.Nodes;
using Deskpet.Core;
using Deskpet.Studio;

CheckPen();
Require(OfflineChat.Intent("what's your name?") == "identity");
Require(OfflineChat.Intent("/help") == "help");
Require(OfflineChat.Intent("What time is it?") == "time");
Require(OfflineChat.Intent("Explain how to mute my phone") == null);
Require(OfflineChat.Reply("name_set", "Mochi").Contains("Mochi"));
Require(OfflineChat.Reply("intro").Contains("/name"));

Require(AppLanguage.Choices.Contains("zh_TW"));
Require(AppLanguage.About("WinUI").Contains("Kingdom Pots"));
Require(AppLanguage.About("WPF").Contains("Codex"));
Require(AppLanguage.Get("Head").Length > 0);
Require(AppLanguage.ActionName("custom") == "custom");
var fixtures = args.Length == 1 ? args[0] : Path.GetFullPath("fixtures");
var handDrawn = PetDocument.Open(Path.Combine(fixtures, "hand-drawn.deskpet"));
Require(handDrawn.Kind == PetKind.HandDrawn && handDrawn.Version == 1);
var wave = handDrawn.FrameClips["Wave"];
Require(wave.FrameAt(TimeSpan.FromMilliseconds(399)) == 0);
Require(wave.FrameAt(TimeSpan.FromMilliseconds(400)) == 1);
Require(wave.FrameAt(TimeSpan.FromSeconds(9)) == 1);
Require(!wave.Loops && wave.Holds.SequenceEqual(new[] { 2, 4 }));
Require(handDrawn.Data.GetProperty("ground")[0].GetInt32() == 118);
var skeletal = PetDocument.Open(Path.Combine(fixtures, "skeletal.deskpet"));
Require(skeletal.Kind == PetKind.Skeletal && skeletal.Version == 3);
Require(!skeletal.Rig!.Components.Single(component => component.Name == "Right arm").Layers[2].Visible);
Require(skeletal.Rig.PoseAt("Wave", 6)["Right arm"].Bend == -105);
Require(skeletal.Rig.PoseAt("Wave", 3)["Right arm"].Bend == -87.5);
Require(skeletal.Rig!.Components.Select(part => part.Name).SequenceEqual(
    new[] { "Left leg", "Right leg", "Body", "Left arm", "Right arm", "Head", "Hair" }));
var activity = new DesktopActivity();
Require(activity.Update(TimeSpan.Zero, TimeSpan.Zero, TimeSpan.FromSeconds(2)) == "Idle");
Require(activity.Update(TimeSpan.FromSeconds(15), TimeSpan.FromSeconds(15), TimeSpan.FromSeconds(2)) == "Sleep");
Require(activity.Update(TimeSpan.FromSeconds(16), TimeSpan.Zero, TimeSpan.FromSeconds(2)) == "Wake up");
Require(activity.Update(TimeSpan.FromSeconds(17), TimeSpan.Zero, TimeSpan.FromSeconds(2)) == "Wake up");
Require(activity.Update(TimeSpan.FromSeconds(18), TimeSpan.Zero, TimeSpan.FromSeconds(2)) == "Idle");
Console.WriteLine("2D holds and current layered skeletal data passed.");

var folder = Directory.CreateTempSubdirectory("deskpet-check-");
try
{
    var invalidPath = Path.Combine(folder.FullName, "invalid.deskpet");
    foreach (var invalid in new[]
    {
        Changed(skeletal, root => root["version"] = 1),
        Changed(skeletal, root => root["version"] = 2),
        Changed(skeletal, root => root.Remove("geometry")),
        Changed(skeletal, root => root["geometry"]!["Head"]![0] = 100),
        Changed(skeletal, root => root["geometry"]!["Right arm"]![4] = 66),
        Changed(skeletal, root => root["geometry"]!["Right arm"]![2] = -1),
        Changed(handDrawn, root => root["version"] = 2),
        Changed(handDrawn, root => root["version"] = 99),
        Changed(skeletal, root => root["layers"]!.AsObject().Remove("Body")),
        Changed(skeletal, root => root["attachments"]!["Left arm"] = new JsonArray(97)),
        Changed(skeletal, root => root["animation"]!["lengths"]!.AsObject().Remove("Idle")),
        Changed(skeletal, root => root["animation"]!["rules"]!.AsObject().Remove("Walking")),
        Changed(handDrawn, root => root["actions"]!.AsObject().Remove("Idle")),
        Changed(handDrawn, root => root["animation"]!["holds"]!["Idle"] = new JsonArray(0)),
        Changed(handDrawn, root => root.Remove("animation"))
    })
    {
        File.WriteAllText(invalidPath, invalid);
        try
        {
            PetDocument.Open(invalidPath);
        }
        catch (Exception error) when (PetDocument.IsOpenError(error))
        {
            continue;
        }
        throw new InvalidOperationException("Invalid project accepted by the loader.");
    }
    Console.WriteLine("Studio and Player recognize unsupported versions, missing Idle and invalid timing as open errors.");

    var frameEdit = new HandDrawnEditSession(handDrawn);
    Require(frameEdit.ReplaceImage("Wave", 1, wave.Frames[0]) && frameEdit.IsDirty);
    frameEdit.Undo();
    Require(!frameEdit.IsDirty && frameEdit.Image("Wave", 1).SequenceEqual(wave.Frames[1]));
    frameEdit.Redo();
    var editedDrawing = Path.Combine(folder.FullName, "edited-frame.deskpet");
    frameEdit.SaveCopy(editedDrawing);
    Require(!frameEdit.IsDirty);
    var reopenedDrawing = PetDocument.Open(editedDrawing);
    Require(reopenedDrawing.FrameClips["Wave"].Frames[1].SequenceEqual(wave.Frames[0]));
    Require(reopenedDrawing.FrameClips["Wave"].Holds.SequenceEqual(wave.Holds));
    Require(reopenedDrawing.FrameClips["Idle"].Frames[0].SequenceEqual(handDrawn.FrameClips["Idle"].Frames[0]));

    CheckSizing(fixtures, folder.FullName);
    var edit = new SkeletalEditSession(skeletal);
    var original = edit.Image("Right arm", 1);
    var paint = edit.Image("Right arm", 0);
    var duplicate = new SkeletalEditSession(PetDocument.Open(Path.Combine(fixtures, "skeletal.deskpet")));
    int priorCount = duplicate.Rig.Component("Right arm").Layers.Count;
    Require(duplicate.DuplicateArtwork("Right arm", 0, paint) == 1);
    Require(duplicate.Image("Right arm", 2).SequenceEqual(original));
    duplicate.Undo();
    Require(!duplicate.IsDirty && duplicate.Rig.Component("Right arm").Layers.Count == priorCount);
    duplicate.Redo();
    var duplicatePath = Path.Combine(folder.FullName, "duplicate.deskpet");
    duplicate.SaveCopy(duplicatePath);
    var layers = PetDocument.Open(duplicatePath).Rig!.Component("Right arm").Layers;
    Require(layers.Count == priorCount + 1 && layers[1].Visible && layers[1].Png.SequenceEqual(paint));
    Require(layers[2].Png.SequenceEqual(original));
    Require(edit.ReplaceImage("Right arm", 1, paint) && edit.IsDirty);
    edit.Undo();
    Require(!edit.IsDirty && edit.Image("Right arm", 1).SequenceEqual(original));
    edit.Redo();
    var keyedPose = new Dictionary<string, JointAngles>(skeletal.Rig.PoseAt("Wave", 9));
    keyedPose["Right arm"] = new JointAngles(-67, -42);
    Require(edit.SetKey("Wave", 9, keyedPose));
    edit.Undo();
    Require(skeletal.Rig.GetKey("Wave", 9) == null && edit.Image("Right arm", 1).SequenceEqual(paint));
    edit.Redo();
    Require(skeletal.Rig.PoseAt("Wave", 9)["Right arm"] == new JointAngles(-67, -42));
    Require(edit.AssignBehaviour("Idle", "Wave"));
    edit.Undo();
    Require(BehaviourRules.Resolve(edit.Behaviours, "Idle") == "Idle");
    edit.Redo();
    Require(BehaviourRules.Resolve(edit.Behaviours, "Idle") == "Wave");
    Require(BehaviourRules.Resolve(edit.Behaviours, "Inspecting icon") == "Wave");
    var snapshot = edit.WritePreview();
    try
    {
        Require(edit.IsDirty && PetDocument.Open(snapshot).Behaviours["Idle"] == "Wave");
    }
    finally { PreviewFiles.Release(snapshot); }
    Require(!File.Exists(snapshot));
    var upperArm = skeletal.Rig.Components.Single(component => component.Name == "Right arm");
    var joints = SkeletalRig.Joints(skeletal.Rig.Box(upperArm), default);
    Require(joints.Root == new System.Numerics.Vector2(143, 109));
    Require(joints.Tip == new System.Numerics.Vector2(143, 185));
    var copy = Path.Combine(folder.FullName, "edited.deskpet");
    edit.SaveCopy(copy);
    Require(!edit.IsDirty);
    var reopened = PetDocument.Open(copy);
    var arm = reopened.Rig!.Components.Single(component => component.Name == "Right arm");
    Require(arm.Layers[1].Png.SequenceEqual(paint) && !arm.Layers[2].Visible);
    Require(reopened.Rig.PoseAt("Wave", 6).SequenceEqual(skeletal.Rig.PoseAt("Wave", 6)));
    Require(reopened.Rig.GetKey("Wave", 9)!["Right arm"] == new JointAngles(-67, -42));
    Require(reopened.Behaviours["Idle"] == "Wave");
    var existing = File.ReadAllBytes(copy);
    try
    {
        edit.SaveCopy(copy);
        throw new InvalidOperationException("Save copy must preserve an existing file.");
    }
    catch (IOException)
    {
        Require(File.ReadAllBytes(copy).SequenceEqual(existing));
    }
    Console.WriteLine("Skeletal artwork, keyframe and behaviour history, activity timing, and preview snapshots passed.");
}
finally
{
    foreach (var file in folder.EnumerateFiles())
        file.Delete();
    folder.Delete();
}

static void Require(bool condition)
{
    if (!condition)
        throw new InvalidOperationException("A prototype compatibility check failed.");
}

static string Changed(PetDocument original, Action<JsonObject> change)
{
    var document = JsonNode.Parse(original.Data.GetRawText())!.AsObject();
    change(document);
    return document.ToJsonString();
}

static void CheckSizing(string fixtures, string folder)
{
    var sized = PetDocument.Open(Path.Combine(fixtures, "sized.deskpet")).Rig!;
    void CheckBox(string name, int x, int y, int width, int height)
    {
        var box = sized.Box(sized.Component(name));
        Require((box.X, box.Y, box.Width, box.Height) == (x, y, width, height));
    }
    CheckBox("Body", 83, 92, 74, 87);
    CheckBox("Head", 70, 14, 99, 95);
    CheckBox("Hair", 70, 21, 100, 93);
    CheckBox("Right arm", 131, 105, 31, 90);
    var source = sized.Component("Right arm");
    var armBox = sized.Box(source);
    var joints = SkeletalRig.Joints(armBox, default);
    Require(joints == new LimbJoints(new(146, 111), new(146, 142.625f), new(146, 195)));
    var turned = SkeletalRig.Joints(armBox, new(0, 90));
    Require(Vector2.Distance(turned.Tip, new(93.625f, 142.625f)) < .001);
    var bands = SkeletalRig.Bands(armBox, new(0, 90)).ToArray();
    Require(bands.Length == 90 && bands[6].Center == joints.Root);
    Require(Vector2.Distance(bands[^1].Center, turned.Tip + Vector2.UnitX) < .001);
    var edit = new SkeletalEditSession(PetDocument.Open(Path.Combine(fixtures, "skeletal.deskpet")));
    var arm = edit.Rig.Component("Right arm");
    var initial = arm.Geometry;
    var images = source.Layers.Select(layer => layer.Png).ToArray();
    var preview = edit.PreviewCopy();
    Require(preview.ResizeCanvas(arm.Name, source.Geometry, images));
    Require(arm.Geometry == initial && !edit.IsDirty);
    foreach (var part in edit.Rig.Components)
    {
        var previous = part.Scale;
        var image = edit.Image(part.Name, 0);
        Require(edit.SetScale(part.Name, 1.21));
        Require(part.Scale == 1.21 && edit.Image(part.Name, 0) == image);
        edit.Undo();
        Require(part.Scale == previous && !edit.IsDirty);
    }
    var anchor = edit.Rig.JointPositions[arm.Name];
    Require(edit.SetScale("Body", 1.2) && anchor == edit.Rig.JointPositions[arm.Name]);
    edit.Undo();
    Require(edit.SetScale("Body", 1.2, true) && anchor != edit.Rig.JointPositions[arm.Name]);
    edit.Undo();
    Require(edit.Rig.JointPositions[arm.Name] == anchor);
    var body = sized.Component("Body");
    var torsoImages = body.Layers.Select(layer => layer.Png).ToArray();
    Require(edit.ResizeCanvas("Body", body.Geometry, torsoImages));
    Require(edit.Rig.JointPositions[arm.Name] == anchor);
    edit.Undo();
    Require(edit.ResizeCanvas("Body", body.Geometry, torsoImages, true));
    Require(edit.Rig.JointPositions[arm.Name] == new Vector2(146, 111));
    edit.Undo();
    Require(edit.Rig.JointPositions[arm.Name] == anchor);
    Require(edit.ResizeCanvas(arm.Name, source.Geometry, images));
    Require(arm.Geometry == source.Geometry && edit.Image(arm.Name, 2) == images[2]);
    edit.Undo();
    Require(arm.Geometry == initial && !edit.IsDirty);
    edit.Redo();
    Require(edit.SetScale("Hair", .9));
    var copy = Path.Combine(folder, "sized-copy.deskpet");
    edit.SaveCopy(copy);
    var saved = PetDocument.Open(copy).Rig!;
    Require(saved.Component("Hair").Scale == .9);
    var reopened = saved.Component(arm.Name);
    Require(reopened.Geometry == source.Geometry && !reopened.Layers[2].Visible);
    Require(reopened.Layers[2].Png.SequenceEqual(images[2]));
    Console.WriteLine("Canvas geometry, limb bands, scale, preview, history and sizing persistence passed.");
}


static void CheckPen()
{
    Require(PenTip.Tool(PaintTool.Brush, true) == PaintTool.Eraser);
    Require(PenTip.Tool(PaintTool.Pencil, true) == PaintTool.Eraser);
    Require(PenTip.Tool(PaintTool.Move, true) == PaintTool.Move);
    Require(PenTip.Tool(PaintTool.Lasso, true) == PaintTool.Lasso);
    Require(PenTip.Diameter(24, PaintTool.Pencil, .1f) == 24);
    foreach (var (width,height) in new[] { (240,240), (78,74) })
    foreach (var tool in new[] { PaintTool.Brush, PaintTool.Eraser })
    {
        var data = new byte[width*height*4];
        if (tool == PaintTool.Eraser) Array.Fill(data,(byte)255);
        var surface = new PaintPixels(data,width,height);
        var light = PenTip.Diameter(24,tool,0);
        var firm = PenTip.Diameter(24,tool,1);
        Require(light == 6 && firm == 24 && PenTip.Diameter(24,tool,.5f) == 15);
        bool Changed(int x,int y) => tool == PaintTool.Brush ? surface.Sample(x,y).A > 0 : surface.Sample(x,y).A < 255;
        surface.Stroke(new(15.5f,25.5f),new(60.5f,25.5f),light,firm,1,tool,System.Drawing.Color.White);
        Require(Changed(15,25) && !Changed(15,31) && Changed(60,34));
        Require(Enumerable.Range(15,46).All(x => Changed(x,25)));
        Require(surface.TakeChanges() != null && surface.TakeChanges() == null);
        surface.Mask = new bool[width*height];
        surface.Mask[50*width+30] = true;
        surface.Stroke(new(30,50),new(30,50),firm,firm,1,tool,System.Drawing.Color.White);
        Require(Changed(30,50) && !Changed(31,50));
    }
    Console.WriteLine("Brush and eraser pressure, interpolation, selection and inverted pen checks passed.");
}
