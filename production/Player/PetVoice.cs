using System.Runtime.InteropServices;

internal sealed class PetVoice : IDisposable
{
    private object? voice;
    public bool Speak(string message)
    {
        try
        {
            voice ??= Activator.CreateInstance(Type.GetTypeFromProgID("SAPI.SpVoice")!);
            ((dynamic)voice!).Speak(message, 19); // Async, purge queued speech, always treat replies as plain text.
            return true;
        }
        catch (Exception) { return false; }
    }
    public void Stop()
    {
        if (voice == null) return;
        try { ((dynamic)voice).Speak("", 3); } catch (Exception) { }
    }
    public void Dispose()
    {
        Stop();
        if (voice != null && Marshal.IsComObject(voice)) Marshal.FinalReleaseComObject(voice);
        voice = null;
    }
}
