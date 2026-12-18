using Microsoft.Win32;
using System.Globalization;
using System.Text.Json;

namespace Deskpet.Core;

public static class AppLanguage
{
    private const string RegistryPath = @"Software\Kingdom Pots\Kantan Deskpet";
    private static readonly Dictionary<string, string[]> Languages =
        JsonSerializer.Deserialize<Dictionary<string, string[]>>(Read("Deskpet.languages.json"))!;
    private static readonly Dictionary<string, string[]> Text = Load();
    public static readonly string[] Choices = ["system", .. Languages.Keys];
    public static string Preference { get; private set; } = ReadPreference();
    public static string Language => Preference == "system" ? SystemLanguage() : Preference;
    public static string ProductName => Languages[Language][1];
    public static string About(string framework)
    {
        var version = typeof(AppLanguage).Assembly.GetName().Version!.ToString(2);
        return string.Join("\n\n", ProductName + " " + Get("Version {version}").Replace("{version}", version),
            Get("Draw, rig and animate interactive desktop pets with frame-by-frame or skeletal animation."),
            Get("Produced by Kingdom Pots"), Get("Co-developer") + " · Сосиска", Get("AI assistance: Codex"),
            Get("Application and interface") + " · C# / .NET 10 / " + framework);
    }

    private static string Read(string resource)
    {
        using var stream = typeof(AppLanguage).Assembly.GetManifestResourceStream(resource)!;
        using var reader = new StreamReader(stream);
        return reader.ReadToEnd();
    }

    private static Dictionary<string, string[]> Load()
    {
        var result = new Dictionary<string, string[]>(StringComparer.Ordinal);
        foreach (var name in typeof(AppLanguage).Assembly.GetManifestResourceNames().Order())
        {
            if (!name.EndsWith(".tsv", StringComparison.Ordinal)) continue;
            foreach (var line in Read(name).Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries))
            {
                var row = line.Replace("\\n", "\n").Split('\t');
                if (row.Length != Languages.Count) throw new InvalidDataException(name);
                result.TryAdd(row[0], row);
            }
        }
        return result;
    }

    private static string ReadPreference()
    {
        if (!OperatingSystem.IsWindows()) return "system";
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(RegistryPath);
            return key?.GetValue("language") is string value && Choices.Contains(value) ? value : "system";
        }
        catch (Exception error) when (error is System.Security.SecurityException or UnauthorizedAccessException)
        {
            return "system";
        }
    }

    private static string SystemLanguage()
    {
        var culture = CultureInfo.CurrentUICulture;
        if (culture.TwoLetterISOLanguageName == "zh")
            return culture.Name is "zh-TW" or "zh-HK" or "zh-MO" or "zh-Hant" ? "zh_TW" : "zh_CN";
        return Languages.ContainsKey(culture.TwoLetterISOLanguageName) ? culture.TwoLetterISOLanguageName : "en";
    }

    public static void SetPreference(string value)
    {
        if (!Choices.Contains(value)) return;
        Preference = value;
        if (!OperatingSystem.IsWindows()) return;
        try
        {
            using var key = Registry.CurrentUser.CreateSubKey(RegistryPath);
            key.SetValue("language", value, RegistryValueKind.String);
        }
        catch (Exception error) when (error is System.Security.SecurityException or UnauthorizedAccessException)
        {
            // The selected language still applies for this session.
        }
    }

    public static string ActionName(string name) =>
        name is "Idle" or "Wave" or "Sleep" or "Wake up" or "Active" ? Get(name) : name;

    public static string Get(string source)
    {
        if (source == "system") return Get("System default");
        if (Languages.TryGetValue(source, out var choice)) return choice[0];
        return Text.TryGetValue(source, out var row) ? row[Array.IndexOf(Choices, Language) - 1] : source;
    }
}
