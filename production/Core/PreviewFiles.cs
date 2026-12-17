namespace Deskpet.Core;

public static class PreviewFiles
{
    private static string Folder => Path.Combine(Path.GetTempPath(), "Kantan Deskpet Preview");

    internal static string CreatePath()
    {
        Directory.CreateDirectory(Folder);
        return Path.Combine(Folder, $"{Guid.NewGuid():N}.deskpet");
    }

    public static void Release(string path)
    {
        var fullPath = Path.GetFullPath(path);
        if (!string.Equals(Path.GetDirectoryName(fullPath), Path.GetFullPath(Folder), StringComparison.OrdinalIgnoreCase)
            || !string.Equals(Path.GetExtension(fullPath), ".deskpet", StringComparison.OrdinalIgnoreCase)
            || !Guid.TryParseExact(Path.GetFileNameWithoutExtension(fullPath), "N", out _))
            return;
        try { File.Delete(fullPath); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}
