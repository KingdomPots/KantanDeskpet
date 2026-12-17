using System.Numerics;
using System.Text.Json.Nodes;

namespace Deskpet.Core;

public sealed class SkeletalEditSession
{
    private readonly record struct Operation(Action Undo, Action Redo);
    private readonly List<Operation> history = [];
    private readonly HashSet<(string Action, int Frame)> keyedFrames = [];
    private readonly PetDocument document;
    private readonly Dictionary<string, string?> behaviours;
    private int index;
    private int savedIndex;

    public SkeletalEditSession(PetDocument document)
    {
        Rig = document.Rig ?? throw new ArgumentException(AppLanguage.Get("A skeletal document is required."), nameof(document));
        this.document = document;
        behaviours = new Dictionary<string, string?>(document.Behaviours);
    }

    public SkeletalRig Rig { get; private init; }
    public bool CanUndo => index > 0;
    public bool CanRedo => index < history.Count;
    public bool IsDirty => index != savedIndex;
    public IReadOnlyDictionary<string, string?> Behaviours => behaviours;

    public bool AssignBehaviour(string trigger, string? action)
    {
        var rule = BehaviourRules.Triggers.Single(rule => rule.Key == trigger);
        if (action == null ? !rule.Optional : !Rig.Actions.Contains(action))
            throw new ArgumentException(AppLanguage.Get("Choose an existing clip for this behaviour."), nameof(action));
        var before = behaviours[trigger];
        if (before == action)
            return false;
        Record(new Operation(() => behaviours[trigger] = before, () => behaviours[trigger] = action));
        return true;
    }

    public SkeletalEditSession PreviewCopy()
    {
        var copy = new SkeletalEditSession(document) { Rig = new SkeletalRig(Rig) };
        return copy;
    }

    public byte[] Image(string component, int layer) => Rig.Component(component).Layers[layer].Png;

    public bool ReplaceImage(string component, int layer, byte[] png)
    {
        var part = Rig.Component(component);
        var layers = part.Layers;
        if (layers[layer].Png.AsSpan().SequenceEqual(png))
            return false;
        part.Geometry.ValidatePng(png);
        var next = layers.ToArray();
        next[layer] = layers[layer] with { Png = png };
        Record(new Operation(() => part.Layers = layers, () => part.Layers = next));
        return true;
    }

    public int DuplicateArtwork(string component, int layer, byte[] png)
    {
        var part = Rig.Component(component);
        part.Geometry.ValidatePng(png);
        if (!Rig.FitsBudget(part, part.Geometry, 1))
            throw new InvalidDataException(AppLanguage.Get("Canvas is too large."));
        var original = part.Layers;
        var updated = original.ToList();
        updated.Insert(layer + 1, new PaintLayer($"{original[layer].Name} {original.Count + 1}", png, true));
        Record(new Operation(() => part.Layers = original, () => part.Layers = updated));
        return layer + 1;
    }

    public bool SetScale(string name, double scale, bool moveJoints = false)
    {
        var part = Rig.Component(name);
        if (!double.IsFinite(scale) || scale is < 0.6 or > 1.35)
            throw new ArgumentOutOfRangeException(nameof(scale));
        if (part.Scale == scale)
            return false;
        ApplySize(part, part.Geometry, scale, part.Layers, moveJoints);
        return true;
    }

    public bool ResizeCanvas(string name, CanvasGeometry geometry, IReadOnlyList<byte[]> pngs, bool moveJoints = false)
    {
        var part = Rig.Component(name);
        if (geometry == part.Geometry)
            return false;
        if (!geometry.IsValid(Rig.JointPositions.ContainsKey(name)) || pngs.Count != part.Layers.Count)
            throw new InvalidDataException(AppLanguage.Get("Invalid Deskpet project file."));
        if (!Rig.FitsBudget(part, geometry))
            throw new InvalidDataException(AppLanguage.Get("Canvas is too large."));
        foreach (var png in pngs)
            geometry.ValidatePng(png);
        var layers = part.Layers.Select((layer, i) => layer with { Png = pngs[i] }).ToArray();
        ApplySize(part, geometry, part.Scale, layers, moveJoints);
        return true;
    }

    private void ApplySize(RigComponent part, CanvasGeometry geometry, double scale,
                           IReadOnlyList<PaintLayer> layers, bool moveJoints)
    {
        var previous = (part.Geometry, part.Scale, part.Layers);
        Dictionary<string, Vector2>? before = null, after = null;
        if (moveJoints && part.Name == "Body")
        {
            before = new(Rig.JointPositions);
            var old = Rig.Box(part);
            var next = Rig.Box(part, geometry, scale);
            static float Map(float point, float origin, float size, float target, float extent) =>
                Math.Clamp((float)Math.Round(target + (point - origin) * (double)extent / size), 0, 239);
            after = before.ToDictionary(pair => pair.Key, pair => new Vector2(
                Map(pair.Value.X, old.X, old.Width, next.X, next.Width),
                Map(pair.Value.Y, old.Y, old.Height, next.Y, next.Height)));
        }
        Record(new Operation(() =>
        {
            (part.Geometry, part.Scale, part.Layers) = previous;
            if (before != null) Rig.SetJoints(before);
        }, () =>
        {
            (part.Geometry, part.Scale, part.Layers) = (geometry, scale, layers);
            if (after != null) Rig.SetJoints(after);
        }));
    }

    public bool SetKey(string action, int frame, IReadOnlyDictionary<string, JointAngles> pose)
    {
        var before = Rig.GetKey(action, frame);
        if (before != null && before.Count == pose.Count &&
            before.All(joint => pose.TryGetValue(joint.Key, out var angles) && angles == joint.Value))
            return false;
        var after = new Dictionary<string, JointAngles>(pose);
        Record(new Operation(() => Rig.WriteKey(action, frame, before),
                             () => Rig.WriteKey(action, frame, after)));
        keyedFrames.Add((action, frame));
        return true;
    }

    private void Record(Operation operation)
    {
        operation.Redo();
        if (savedIndex > index)
            savedIndex = -1;
        history.RemoveRange(index, history.Count - index);
        history.Add(operation);
        index++;
    }

    public void Undo()
    {
        if (!CanUndo)
            return;
        history[--index].Undo();
    }

    public void Redo()
    {
        if (!CanRedo)
            return;
        history[index++].Redo();
    }

    public void SaveCopy(string path)
    {
        WriteFile(path);
        savedIndex = index;
    }

    public string WritePreview()
    {
        var path = PreviewFiles.CreatePath();
        WriteFile(path);
        return path;
    }

    private void WriteFile(string path)
    {
        var root = JsonNode.Parse(document.Data.GetRawText())!.AsObject();
        foreach (var part in Rig.Components)
        {
            var g = part.Geometry;
            root["scales"]![part.Name] = part.Scale;
            root["geometry"]![part.Name] = new JsonArray(g.Width, g.Height, g.PivotX, g.PivotY, g.Bend);
            var layers = root["layers"]![part.Name]!.AsArray();
            for (var i = 0; i < part.Layers.Count; i++)
            {
                var layer = part.Layers[i];
                if (i == layers.Count) layers.Add(new JsonObject());
                layers[i]!["image"] = Convert.ToBase64String(layer.Png);
                layers[i]!["name"] = layer.Name;
                layers[i]!["visible"] = layer.Visible;
            }
        }
        foreach (var (name, point) in Rig.JointPositions)
            root["attachments"]![name] = new JsonArray((int)point.X, (int)point.Y);
        foreach (var address in keyedFrames)
        {
            var pose = Rig.GetKey(address.Action, address.Frame);
            var frame = FrameKey(address.Frame);
            var keys = root["clips"]![address.Action]!.AsObject();
            if (pose == null)
                keys.Remove(frame);
            else
                keys[frame] = WritePose(pose);
        }
        var rules = root["animation"]!["rules"]!.AsObject();
        foreach (var behaviour in behaviours)
            rules[behaviour.Key] = behaviour.Value;

        ProjectFile.WriteNew(path, root);
    }

    private static string FrameKey(int frame) => frame.ToString(System.Globalization.CultureInfo.InvariantCulture);

    private static JsonObject WritePose(IReadOnlyDictionary<string, JointAngles> pose) =>
        new(pose.Select(joint => KeyValuePair.Create<string, JsonNode?>(
            joint.Key, new JsonArray(joint.Value.Swing, joint.Value.Bend))));
}
