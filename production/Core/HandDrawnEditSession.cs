using System.Text.Json;
using System.Text.Json.Nodes;

namespace Deskpet.Core;

public sealed class HandDrawnEditSession
{
    private sealed record Edit(string Action, int Frame, byte[] Before, byte[] After);
    private readonly PetDocument document;
    private readonly Dictionary<string, byte[][]> frames;
    private readonly List<Edit> history = [];
    private int index;
    private int savedIndex;

    public HandDrawnEditSession(PetDocument document)
    {
        if (document.Kind != PetKind.HandDrawn)
            throw new ArgumentException(AppLanguage.Get("A hand-drawn document is required."), nameof(document));
        this.document = document;
        frames = document.FrameClips.ToDictionary(clip => clip.Key, clip => clip.Value.Frames.ToArray());
    }

    public bool IsDirty => index != savedIndex;
    public bool CanUndo => index > 0;
    public bool CanRedo => index < history.Count;

    public byte[] Image(string action, int frame) => frames[action][frame];

    public bool ReplaceImage(string action, int frame, byte[] png)
    {
        var previous = Image(action, frame);
        if (previous.AsSpan().SequenceEqual(png))
            return false;
        if (savedIndex > index)
            savedIndex = -1;
        history.RemoveRange(index, history.Count - index);
        history.Add(new Edit(action, frame, previous, png));
        Redo();
        return true;
    }

    public void Undo()
    {
        if (!CanUndo) return;
        var change = history[--index];
        frames[change.Action][change.Frame] = change.Before;
    }

    public void Redo()
    {
        if (!CanRedo) return;
        var change = history[index++];
        frames[change.Action][change.Frame] = change.After;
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
        foreach (var (action, images) in frames)
        {
            var values = root["actions"]![action]!.AsArray();
            for (var frame = 0; frame < images.Length; frame++)
                values[frame] = Convert.ToBase64String(images[frame]);
        }
        ProjectFile.WriteNew(path, root);
    }
}
