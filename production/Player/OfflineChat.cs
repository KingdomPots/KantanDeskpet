using System.Text.Json;
using Deskpet.Core;

internal static class OfflineChat
{
    private static readonly JsonDocument Dialogue = JsonDocument.Parse(typeof(OfflineChat).Assembly.GetManifestResourceStream("Deskpet.dialogue.json")!);

    public static string Reply(string key, string nickname = "")
    {
        var response = Dialogue.RootElement.GetProperty("responses");
        if (!response.TryGetProperty(key, out var choices)) choices = response.GetProperty("fallback");
        if (!choices.TryGetProperty(AppLanguage.Language, out var localized)) localized = choices.GetProperty("en");
        return localized[Random.Shared.Next(localized.GetArrayLength())].GetString()!
            .Replace("{name}", nickname).Replace("{nickname}", nickname);
    }

    public static string? Intent(string message)
    {
        var input = message.Trim().TrimEnd('?', '!', '.', '？', '！', '。').Replace('’', (char)39);
        if (input.ToLowerInvariant() is "/help" or "/mute" or "/unmute" or "/jump" or "/name")
            return input[1..].ToLowerInvariant();
        foreach (var intent in Dialogue.RootElement.GetProperty("intents").EnumerateObject())
            foreach (var language in new[] { AppLanguage.Language, "en" })
                foreach (var phrase in intent.Value.GetProperty(language).EnumerateArray())
                    if (string.Equals(input, phrase.GetString(), StringComparison.OrdinalIgnoreCase))
                        return intent.Name;
        return null;
    }
}
