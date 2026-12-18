using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal sealed class ChatProfile
{
    private sealed record Settings(string Nickname = "", string Address = "", string Personality = "friendly");
    private readonly string path;
    private Settings settings = new();
    public string Nickname => settings.Nickname;
    public string Address => settings.Address;
    public string Personality => settings.Personality;

    public ChatProfile(string identity)
    {
        var normalized = Path.GetFullPath(identity).ToUpperInvariant();
        var hash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(normalized)));
        path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Kantan", "Deskpet", "Chat", hash + ".json");
        try
        {
            if (!File.Exists(path)) return;
            using var document = JsonDocument.Parse(File.ReadAllText(path));
            settings = document.RootElement.ValueKind == JsonValueKind.String
                ? new Settings(document.RootElement.GetString() ?? "")
                : document.RootElement.Deserialize<Settings>() ?? new();
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException) { }
    }

    public void Name(string name) { settings = settings with { Nickname = name.Trim() }; Save(); }
    public void CallUser(string name) { settings = settings with { Address = name.Trim() }; Save(); }
    public void SetPersonality(string value) { settings = settings with { Personality = value }; Save(); }

    private void Save()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            File.WriteAllText(path, JsonSerializer.Serialize(settings));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
    }
}
