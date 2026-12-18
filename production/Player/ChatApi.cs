using Deskpet.Core;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;

internal sealed record ChatMessage(string role, string content);
internal sealed record ChatProvider(string Name, string Endpoint, string Model)
{
    public static readonly ChatProvider[] Options =
    [
        new("Offline", "", ""),
        new("DeepSeek", "https://api.deepseek.com/chat/completions", "deepseek-flash"),
        new("OpenAI", "https://api.openai.com/v1/chat/completions", "gpt-4.1-mini"),
        new("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "gemini-3.1-flash-lite"),
        new("Claude", "https://api.anthropic.com/v1/messages", "claude-haiku-5-5"),
        new("OpenRouter", "https://openrouter.ai/api/v1/chat/completions", "openrouter/auto"),
        new("Ollama", "http://localhost:11434/v1/chat/completions", ""),
        new("LM Studio", "http://localhost:1234/v1/chat/completions", ""),
        new("Custom", "", "")
    ];
    public override string ToString() => AppLanguage.Get(Name);
}

internal static class ChatApi
{
    private static readonly HttpClient Client = new(new HttpClientHandler { AllowAutoRedirect = false })
        { Timeout = TimeSpan.FromSeconds(45) };

    public static async Task<string> ReplyAsync(ChatProvider provider, string endpoint, string model, string key,
        string nickname, string address, string personality, IReadOnlyList<ChatMessage> messages, CancellationToken cancellation)
    {
        if (!Uri.TryCreate(endpoint.Trim(), UriKind.Absolute, out var uri) ||
            (uri.Scheme != Uri.UriSchemeHttps && !(uri.Scheme == Uri.UriSchemeHttp && uri.IsLoopback)) ||
            uri.UserInfo.Length != 0 || uri.Query.Length != 0 || uri.Fragment.Length != 0 || string.IsNullOrWhiteSpace(model)
            || (string.IsNullOrWhiteSpace(key) && provider.Name is not ("Custom" or "LM Studio" or "Ollama")))
            throw new InvalidOperationException("Enter a model and an HTTPS or loopback HTTP endpoint.");
        var system = $"You are a friendly desktop pet. Keep replies short, kind, and casual. Your pet nickname is {nickname}. Your personality is {personality}. Address the user as {address} when appropriate.";
        var claude = provider.Name == "Claude";
        var suffix = claude ? "/messages" : "/chat/completions";
        if (!uri.AbsolutePath.TrimEnd('/').EndsWith(suffix, StringComparison.Ordinal))
            uri = new UriBuilder(uri) { Path = uri.AbsolutePath.TrimEnd('/') + suffix }.Uri;
        var context = new[] { new ChatMessage("system", system) }.Concat(messages.TakeLast(13));
        object body = claude
            ? new { model, system, max_tokens = 256, messages = messages.TakeLast(13) }
            : provider.Name == "DeepSeek"
                ? new { model, messages = context, thinking = new { type = "disabled" } }
                : new { model, messages = context };
        using var request = new HttpRequestMessage(HttpMethod.Post, uri);
        if (!string.IsNullOrWhiteSpace(key))
        {
            if (claude) request.Headers.Add("x-api-key", key);
            else request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", key);
        }
        if (claude) request.Headers.Add("anthropic-version", "2023-06-01");
        request.Content = new StringContent(JsonSerializer.Serialize(body), Encoding.UTF8, "application/json");
        using var result = await Client.SendAsync(request, cancellation);
        result.EnsureSuccessStatusCode();
        using var response = JsonDocument.Parse(await result.Content.ReadAsStringAsync(cancellation));
        var root = response.RootElement;
        var reply = claude
            ? string.Join("\n", root.GetProperty("content").EnumerateArray().Where(item => item.TryGetProperty("text", out _)).Select(item => item.GetProperty("text").GetString()))
            : root.GetProperty("choices")[0].GetProperty("message").GetProperty("content").GetString();
        return string.IsNullOrWhiteSpace(reply) ? throw new InvalidOperationException("Empty reply.") : reply.Trim();
    }
}
