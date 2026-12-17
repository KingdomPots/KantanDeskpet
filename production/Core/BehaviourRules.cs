using System.Text.Json;

namespace Deskpet.Core;

public sealed record BehaviourTrigger(string Key, string Label, bool Optional = false);

public static class BehaviourRules
{
    public static IReadOnlyList<BehaviourTrigger> Triggers { get; } =
    [
        new("Idle", "Awake"), new("Sleep", "Inactive"), new("Wake up", "Input resumes"),
        new("Active", "Sustained typing"), new("Typing paused", "Typing paused", true),
        new("Carried", "Carried", true), new("Falling", "Falling", true),
        new("Landing", "Landing", true), new("Walking", "Walking", true),
        new("Hopping", "Hopping", true), new("Climbing", "Climbing", true),
        new("Inspecting icon", "Inspecting icon", true)
    ];

    internal static Dictionary<string, string?> Read(JsonElement document, IEnumerable<string> actions)
    {
        var names = actions.ToHashSet(StringComparer.Ordinal);
        var source = document.GetProperty("animation").GetProperty("rules");
        var rules = new Dictionary<string, string?>(StringComparer.Ordinal);
        foreach (var trigger in Triggers)
        {
            var selected = source.GetProperty(trigger.Key).GetString();
            rules[trigger.Key] = selected != null && names.Contains(selected) ? selected
                : trigger.Optional ? null : "Idle";
        }
        return rules;
    }

    public static string Resolve(IReadOnlyDictionary<string, string?> rules, string trigger) =>
        rules.GetValueOrDefault(trigger) ?? rules["Idle"] ?? "Idle";
}

public sealed class DesktopActivity
{
    private TimeSpan wakeStarted;
    public string Trigger { get; private set; } = "Idle";

    public string Update(TimeSpan now, TimeSpan inactivity, TimeSpan wakeDuration)
    {
        if (inactivity >= TimeSpan.FromSeconds(15))
            Trigger = "Sleep";
        else if (Trigger == "Sleep")
        {
            Trigger = "Wake up";
            wakeStarted = now;
        }
        else if (Trigger == "Wake up" && now - wakeStarted >= wakeDuration)
            Trigger = "Idle";
        return Trigger;
    }
}
