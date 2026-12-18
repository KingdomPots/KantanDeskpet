using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;

internal static class StudioLauncher
{
    public static void Open(string identity)
    {
        var path = Path.GetFullPath(identity);
        var property = "Kantan.Deskpet.Studio.Project." + Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(path.ToUpperInvariant())));
        IntPtr matchingWindow = IntPtr.Zero;
        EnumWindows((window, _) =>
        {
            if (GetProp(window, property) == IntPtr.Zero)
                return true;
            matchingWindow = window;
            return false;
        }, IntPtr.Zero);

        if (matchingWindow != IntPtr.Zero)
        {
            if (IsIconic(matchingWindow))
                ShowWindowAsync(matchingWindow, 9); // SW_RESTORE
            SetForegroundWindow(matchingWindow);
            return;
        }

        var exe = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "Deskpet.Studio.exe"));
        if (!File.Exists(exe))
            exe = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "studio", "Deskpet.Studio.exe"));
        if (!File.Exists(exe))
            throw new FileNotFoundException("Deskpet Studio executable could not be found.", exe);

        var launch = new ProcessStartInfo(exe) { UseShellExecute = false };
        launch.ArgumentList.Add(path);
        using var process = Process.Start(launch) ?? throw new InvalidOperationException("Unable to start Deskpet Studio.");
    }

    private delegate bool EnumWindowsCallback(IntPtr window, IntPtr parameter);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsCallback callback, IntPtr parameter);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr GetProp(IntPtr window, string name);

    [DllImport("user32.dll")]
    private static extern bool IsIconic(IntPtr window);

    [DllImport("user32.dll")]
    private static extern bool ShowWindowAsync(IntPtr window, int command);

    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr window);
}
