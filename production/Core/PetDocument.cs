using System.Text.Json;

namespace Deskpet.Core;

public enum PetKind { HandDrawn, Skeletal }

public sealed record FrameClip(IReadOnlyList<byte[]> Frames, IReadOnlyList<int> Holds, bool Loops)
{
    public int FrameAt(TimeSpan elapsed, bool oneShot = false)
    {
        var duration = Holds.Sum();
        var tick = Math.Max(0, elapsed.TotalMilliseconds / 200.0);
        if (Loops && !oneShot)
            tick %= duration;
        for (var index = 0; index < Holds.Count; index++)
        {
            if (tick < Holds[index])
                return index;
            tick -= Holds[index];
        }
        return Holds.Count - 1;
    }
}

public sealed class PetDocument
{
    private PetDocument(PetKind kind, int version, JsonElement data, IReadOnlyDictionary<string, FrameClip> clips,
                        SkeletalRig? rig)
    {
        Kind = kind;
        Version = version;
        Data = data;
        FrameClips = clips;
        Rig = rig;
        Behaviours = BehaviourRules.Read(data, Actions);
    }

    public PetKind Kind { get; }
    public int Version { get; }
    public JsonElement Data { get; }
    public IReadOnlyDictionary<string, FrameClip> FrameClips { get; }
    public SkeletalRig? Rig { get; }
    public IEnumerable<string> Actions => Rig?.Actions ?? FrameClips.Keys;
    public IReadOnlyDictionary<string, string?> Behaviours { get; }

    public bool Loops(string action) => Rig?.Loops(action) ?? FrameClips[action].Loops;

    public TimeSpan Duration(string action) => Rig == null
        ? TimeSpan.FromMilliseconds(FrameClips[action].Holds.Sum() * 200.0)
        : TimeSpan.FromSeconds(Rig.FrameCount(action) / 12.0);

    public static bool IsOpenError(Exception error) =>
        error is InvalidDataException or IOException or UnauthorizedAccessException or FormatException
            or JsonException or KeyNotFoundException or InvalidOperationException;

    public static PetDocument Open(string path)
    {
        using var file = File.OpenRead(path);
        using var json = JsonDocument.Parse(file);
        var root = json.RootElement;
        var version = root.GetProperty("version").GetInt32();
        var kind = root.GetProperty("mode").GetString() switch
        {
            "2D" => PetKind.HandDrawn,
            "Skeletal" => PetKind.Skeletal,
            _ => throw new InvalidDataException(AppLanguage.Get("Unknown pet type."))
        };
        if (version != (kind == PetKind.HandDrawn ? 1 : 3))
            throw new InvalidDataException(string.Format(AppLanguage.Get("Unsupported Deskpet format version {0}."), version));
        var clips = new Dictionary<string, FrameClip>(StringComparer.Ordinal);
        if (!root.TryGetProperty("ground", out _))
            throw new InvalidDataException(AppLanguage.Get("Invalid Deskpet project file."));
        var animationData = root.GetProperty("animation");
        if (kind == PetKind.HandDrawn)
        {
            var holdsRules = animationData.GetProperty("holds");
            var loopsRules = animationData.GetProperty("loops");
            foreach (var action in root.GetProperty("actions").EnumerateObject())
            {
                var frames = action.Value.EnumerateArray().Select(frame => frame.GetBytesFromBase64()).ToArray();
                var holds = holdsRules.GetProperty(action.Name).EnumerateArray().Select(tick => tick.GetInt32()).ToArray();
                if (frames.Length == 0 || holds.Length != frames.Length || holds.Any(hold => hold is < 1 or > 300))
                    throw new InvalidDataException(string.Format(AppLanguage.Get("Invalid timing for {0}."), AppLanguage.ActionName(action.Name)));
                var loops = loopsRules.GetProperty(action.Name).GetBoolean();
                clips.Add(action.Name, new FrameClip(frames, holds, loops));
            }
            if (!clips.ContainsKey("Idle"))
                throw new InvalidDataException(AppLanguage.Get("The pet has no Idle animation."));
        }
        var rig = kind == PetKind.Skeletal ? new SkeletalRig(root) : null;
        return new PetDocument(kind, version, root.Clone(), clips, rig);
    }
}
