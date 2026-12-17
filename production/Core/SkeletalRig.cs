using System.Buffers.Binary;
using System.Text.Json;
using System.Numerics;

namespace Deskpet.Core;

public readonly record struct JointAngles(double Swing, double Bend);
public sealed record PaintLayer(string Name, byte[] Png, bool Visible);
public readonly record struct CanvasGeometry(int Width, int Height, int PivotX, int PivotY, double Bend)
{
    public bool IsValid(bool limb) =>
        Width is >= 1 and <= 512 && Height is >= 1 and <= 512 &&
        PivotX >= 0 && PivotX <= Width && PivotY >= 0 && PivotY <= Height &&
        (limb ? Bend >= 1 && Bend <= Height - PivotY - 1 : Bend == 0);

    internal void ValidatePng(byte[] png)
    {
        if (png.Length < 33 || !png.AsSpan(0, 8).SequenceEqual(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }) ||
            !png.AsSpan(12, 4).SequenceEqual("IHDR"u8) ||
            BinaryPrimitives.ReadInt32BigEndian(png.AsSpan(16)) != Width ||
            BinaryPrimitives.ReadInt32BigEndian(png.AsSpan(20)) != Height)
            throw new InvalidDataException(AppLanguage.Get("Invalid Deskpet project file."));
    }
}

public sealed class RigComponent(string name, double scale, CanvasGeometry geometry, IReadOnlyList<PaintLayer> layers)
{
    public string Name { get; } = name;
    public double Scale { get; internal set; } = scale;
    public CanvasGeometry Geometry { get; internal set; } = geometry;
    public IReadOnlyList<PaintLayer> Layers { get; internal set; } = layers;
}

public readonly record struct RigBox(float X, float Y, float Width, float Height,
                                     float PivotX, float PivotY, float Bend, float Length);
public readonly record struct LimbJoints(Vector2 Root, Vector2 Middle, Vector2 Tip);
public readonly record struct LimbBand(Vector2 Center, float Angle);

public sealed class SkeletalRig
{
    private static readonly string[] Limbs = ["Left arm", "Right arm", "Left leg", "Right leg"];
    private sealed record Clip(int Length, bool Loops, SortedDictionary<int, Dictionary<string, JointAngles>> Keys);
    private readonly Dictionary<string, Clip> clips = new(StringComparer.Ordinal);
    private readonly Dictionary<string, Vector2> attachments = new(StringComparer.Ordinal);
    // Back to front, independent of the order of properties in a saved project.
    private static readonly string[] Stack = ["Left leg", "Right leg", "Body", "Left arm", "Right arm", "Head", "Hair"];
    public IReadOnlyDictionary<string, Vector2> JointPositions => attachments;
    public RigComponent Component(string name) => Components.Single(part => part.Name == name);
    public IReadOnlyDictionary<string, JointAngles> RestPose { get; }
    public IReadOnlyList<RigComponent> Components { get; }
    public IEnumerable<string> Actions => clips.Keys;

    internal SkeletalRig(SkeletalRig source)
    {
        RestPose = source.RestPose;
        attachments = new(source.attachments);
        Components = source.Components.Select(p => new RigComponent(p.Name, p.Scale, p.Geometry, p.Layers)).ToArray();
        foreach (var (name, clip) in source.clips)
            clips.Add(name, clip with { Keys = new(clip.Keys) });
    }

    internal SkeletalRig(JsonElement data)
    {
        RestPose = ReadPose(data.GetProperty("rest_pose"));
        var anchors = data.GetProperty("attachments");
        foreach (var limb in Limbs)
        {
            var entry = anchors.GetProperty(limb);
            if (entry.GetArrayLength() != 2)
                throw new InvalidDataException(string.Format(AppLanguage.Get("Invalid attachment for {0}."), AppLanguage.Get(limb)));
            var position = new Vector2(entry[0].GetSingle(), entry[1].GetSingle());
            if (position.X is < 0 or >= 240 || position.Y is < 0 or >= 240)
                throw new InvalidDataException(string.Format(AppLanguage.Get("Invalid attachment for {0}."), AppLanguage.Get(limb)));
            attachments[limb] = position;
        }
        var artwork = data.GetProperty("layers");
        var geometry = data.GetProperty("geometry");
        long totalPixels = 0;
        Components = Stack.Select(name =>
        {
            var sizes = geometry.GetProperty(name);
            if (sizes.GetArrayLength() != 5)
                throw new InvalidDataException(AppLanguage.Get("Invalid Deskpet project file."));
            var canvas = new CanvasGeometry(sizes[0].GetInt32(), sizes[1].GetInt32(),
                sizes[2].GetInt32(), sizes[3].GetInt32(), sizes[4].GetDouble());
            if (!canvas.IsValid(attachments.ContainsKey(name)))
                throw new InvalidDataException(AppLanguage.Get("Invalid Deskpet project file."));
            if (!artwork.TryGetProperty(name, out var pixels))
                throw new InvalidDataException(string.Format(AppLanguage.Get("Missing artwork for {0}."), AppLanguage.Get(name)));
            var scale = data.GetProperty("scales").GetProperty(name).GetDouble();
            if (scale is < 0.6 or > 1.35)
                throw new InvalidDataException(string.Format(AppLanguage.Get("Invalid proportion for {0}."), AppLanguage.Get(name)));
            totalPixels += (long)canvas.Width * canvas.Height * pixels.GetArrayLength();
            if (totalPixels > PixelLimit)
                throw new InvalidDataException(AppLanguage.Get("Canvas is too large."));
            PaintLayer[] layers = pixels.EnumerateArray().Select(layer => new PaintLayer(
                layer.GetProperty("name").GetString() ?? "Layer", layer.GetProperty("image").GetBytesFromBase64(),
                layer.GetProperty("visible").GetBoolean())).ToArray();
            if (layers.Length == 0)
                throw new InvalidDataException(string.Format(AppLanguage.Get("{0} is missing its paint layers."), AppLanguage.Get(name)));
            foreach (var layer in layers)
                canvas.ValidatePng(layer.Png);
            return new RigComponent(name, scale, canvas, layers);
        }).ToArray();

        var animation = data.GetProperty("animation");
        var loops = animation.GetProperty("loops");
        var lengths = animation.GetProperty("lengths");
        foreach (var action in data.GetProperty("clips").EnumerateObject())
        {
            var loop = loops.GetProperty(action.Name).GetBoolean();
            var length = lengths.GetProperty(action.Name).GetInt32();
            if (length is < 1 or > 7200)
                throw new InvalidDataException(string.Format(AppLanguage.Get("Invalid duration for {0}."), AppLanguage.ActionName(action.Name)));
            var keys = new SortedDictionary<int, Dictionary<string, JointAngles>>();
            foreach (var key in action.Value.EnumerateObject())
            {
                if (!int.TryParse(key.Name, out var frame) || frame < 0 || frame >= length)
                    throw new InvalidDataException(string.Format(AppLanguage.Get("Invalid keyframe in {0}."), AppLanguage.ActionName(action.Name)));
                keys[frame] = ReadPose(key.Value);
            }
            clips[action.Name] = new Clip(length, loop, keys);
        }
        if (!clips.ContainsKey("Idle"))
            throw new InvalidDataException(AppLanguage.Get("The pet has no Idle animation."));
    }

    public int FrameCount(string action) => clips[action].Length;

    internal bool Loops(string action) => clips[action].Loops;

    public IReadOnlyDictionary<string, JointAngles>? GetKey(string action, int frame) =>
        clips[action].Keys.GetValueOrDefault(frame);

    internal void WriteKey(string action, int frame, IReadOnlyDictionary<string, JointAngles>? pose)
    {
        var clip = clips[action];
        if (frame < 0 || frame >= clip.Length)
            throw new ArgumentOutOfRangeException(nameof(frame));
        if (pose == null)
        {
            clip.Keys.Remove(frame);
            return;
        }
        var angles = RestPose.Keys.ToDictionary(name => name, name => pose[name]);
        if (angles.Values.Any(angle => !double.IsFinite(angle.Swing) || !double.IsFinite(angle.Bend) ||
                                       angle.Swing is < -150 or > 150 || angle.Bend is < -150 or > 150))
            throw new ArgumentException(AppLanguage.Get("Joint angles must be between −150° and 150°."), nameof(pose));
        clip.Keys[frame] = angles;
    }

    private const int PixelLimit = 4_194_304;
    public bool FitsBudget(RigComponent part, CanvasGeometry geometry, int extraLayers = 0) =>
        Components.Sum(p =>
        {
            var g = p == part ? geometry : p.Geometry;
            return (long)g.Width * g.Height * (p.Layers.Count + (p == part ? extraLayers : 0));
        }) <= PixelLimit;

    public RigBox Box(RigComponent part) => Box(part, part.Geometry, part.Scale);

    public RigBox Box(RigComponent part, CanvasGeometry geometry, double scale)
    {
        if (part.Name == "Hair")
            scale *= Component("Head").Scale;
        var limb = attachments.TryGetValue(part.Name, out var anchor);
        if (!limb)
            anchor = new Vector2(120, 100);
        var xScale = limb ? 1 : scale;
        var px = (float)Math.Round(geometry.PivotX * xScale);
        var py = (float)Math.Round(geometry.PivotY * scale);
        var width = Math.Max(1, (float)Math.Round(geometry.Width * xScale));
        var length = limb ? (float)Math.Round((geometry.Height - geometry.PivotY) * scale) : 0;
        var height = limb ? py + length : Math.Max(1, (float)Math.Round(geometry.Height * scale));
        var bend = limb ? Math.Min(length - 0.5f, (float)(geometry.Bend * scale)) : 0;
        return new RigBox(anchor.X - px, anchor.Y - py, width, height, px, py, bend, length);
    }

    internal void SetJoints(IReadOnlyDictionary<string, Vector2> anchors)
    {
        foreach (var (name, point) in anchors)
            attachments[name] = point;
    }

    public static LimbJoints Joints(RigBox box, JointAngles angles)
    {
        var root = new Vector2(box.X + box.PivotX, box.Y + box.PivotY);
        var middle = root + Down(angles.Swing) * box.Bend;
        return new LimbJoints(root, middle, middle + Down(angles.Swing + angles.Bend) * (box.Length - box.Bend));
    }

    public static Vector2 Down(double degrees)
    {
        var radians = (float)(degrees * Math.PI / 180);
        return new Vector2(-MathF.Sin(radians), MathF.Cos(radians));
    }

    public static IEnumerable<LimbBand> Bands(RigBox box, JointAngles angles)
    {
        var joints = Joints(box, angles);
        var transition = 0.5f * Math.Min(box.Bend, box.Length - box.Bend);
        var upper = Down(angles.Swing);
        var lower = Down(angles.Swing + angles.Bend);
        for (var row = 0; row < box.Height; row++)
        {
            var offset = row - box.PivotY;
            var weight = Math.Clamp(0.5f + (offset - box.Bend) / transition, 0, 1);
            var center = Vector2.Lerp(joints.Root + offset * upper, joints.Middle + (offset - box.Bend) * lower, weight);
            yield return new LimbBand(center, (float)(angles.Swing + angles.Bend * weight));
        }
    }

    public IReadOnlyDictionary<string, JointAngles> PoseAt(string action, double frame)
    {
        if (!clips.TryGetValue(action, out var clip) || clip.Keys.Count == 0)
            return RestPose;
        frame = Math.Clamp(frame, 0, clip.Length - 1);
        var left = clip.Keys.First();
        var right = clip.Keys.Last();
        foreach (var key in clip.Keys)
        {
            if (key.Key <= frame)
                left = key;
            if (key.Key >= frame)
            {
                right = key;
                break;
            }
        }
        var factor = left.Key == right.Key ? 0 : (frame - left.Key) / (right.Key - left.Key);
        return left.Value.ToDictionary(joint => joint.Key, joint =>
        {
            var end = right.Value[joint.Key];
            return new JointAngles(joint.Value.Swing + (end.Swing - joint.Value.Swing) * factor,
                                   joint.Value.Bend + (end.Bend - joint.Value.Bend) * factor);
        });
    }

    private static Dictionary<string, JointAngles> ReadPose(JsonElement data) =>
        Limbs.ToDictionary(name => name, name =>
        {
            var joint = data.GetProperty(name);
            var angles = joint.EnumerateArray().Select(angle => angle.GetDouble()).ToArray();
            if (angles.Length != 2 || angles.Any(angle => angle is < -150 or > 150))
                throw new InvalidDataException(string.Format(AppLanguage.Get("Invalid joint angles for {0}."), AppLanguage.Get(name)));
            return new JointAngles(angles[0], angles[1]);
        });

}
