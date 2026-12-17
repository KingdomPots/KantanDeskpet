using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Deskpet.Core;

internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        var app = new Application();
        if (args.Length == 0)
        {
            MessageBox.Show(AppLanguage.Get("Launch the player from Deskpet Studio or pass a .deskpet file."));
            return;
        }
        try
        {
            string? previewClip = null;
            var temporary = false;
            for (var index = 1; index < args.Length; index++)
            {
                if (args[index] == "--temporary")
                    temporary = true;
                else if (args[index] == "--clip" && index + 1 < args.Length)
                    previewClip = args[++index];
                else
                    throw new InvalidDataException($"{AppLanguage.Get("Unknown player option")}: {args[index]}.");
            }
            PetDocument document;
            try { document = PetDocument.Open(args[0]); }
            finally
            {
                if (temporary)
                    PreviewFiles.Release(args[0]);
            }
            if (previewClip != null && !document.Actions.Contains(previewClip))
                throw new InvalidDataException($"{AppLanguage.Get("Unknown clip")}: {previewClip}.");
            app.Run(CreateWindow(document, previewClip));
        }
        catch (Exception error) when (PetDocument.IsOpenError(error) || error is NotSupportedException)
        {
            MessageBox.Show(error.Message, $"{AppLanguage.ProductName} {AppLanguage.Get("Player")}");
        }
    }

    private static Window CreateWindow(PetDocument document, string? previewClip)
    {
        var rig = document.Rig is { } skeleton ? new SkeletalVisual(skeleton) : null;
        var flat = rig == null ? new Image() : null;
        FrameworkElement art = (FrameworkElement?)rig ?? flat!;
        var window = new Window
        {
            Title = $"{AppLanguage.ProductName} {AppLanguage.Get("Player")}", AllowsTransparency = true, Background = Brushes.Transparent,
            WindowStyle = WindowStyle.None, ResizeMode = ResizeMode.NoResize, ShowInTaskbar = false,
            Topmost = true, Width = 240, Height = 240, Content = art,
            WindowStartupLocation = WindowStartupLocation.CenterScreen
        };
        var activity = new DesktopActivity();
        var sessionClock = Stopwatch.StartNew();
        var clipClock = new Stopwatch();
        var animation = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(33) };
        var activityTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(250) };
        var cache = new Dictionary<string, BitmapImage[]>(StringComparer.Ordinal);
        string action = "Idle";
        string? lastTrigger = null;
        var lastFrame = -1;
        var oneShot = false;

        void DrawFrame()
        {
            var elapsed = clipClock.Elapsed;
            int sample;
            if (rig != null)
            {
                var frames = document.Rig!.FrameCount(action);
                var raw = elapsed.TotalSeconds * 12;
                sample = (int)((!oneShot && document.Loops(action)) ? raw % frames : Math.Min(raw, frames - 1));
                if (sample != lastFrame)
                    rig.RenderPose(action, sample);
                if (sample == frames - 1 && (oneShot || !document.Loops(action)))
                    animation.Stop();
            }
            else
            {
                var clip = document.FrameClips[action];
                sample = clip.FrameAt(elapsed, oneShot);
                if (sample != lastFrame)
                    flat!.Source = cache[action][sample];
                if (sample == clip.Frames.Count - 1 && (oneShot || !clip.Loops))
                    animation.Stop();
            }
            lastFrame = sample;
        }

        void Play(string clip, bool once = false)
        {
            action = clip;
            oneShot = once;
            if (flat != null && !cache.ContainsKey(clip))
                cache[clip] = document.FrameClips[clip].Frames.Select(Decode).ToArray();
            lastFrame = -1;
            clipClock.Restart();
            if ((rig != null ? document.Rig!.FrameCount(action) : cache[action].Length) > 1)
                animation.Start();
            else
                animation.Stop();
            DrawFrame();
        }

        void CheckActivity()
        {
            var wake = BehaviourRules.Resolve(document.Behaviours, "Wake up");
            var trigger = activity.Update(sessionClock.Elapsed, Inactivity(), document.Duration(wake));
            if (trigger == lastTrigger)
                return;
            lastTrigger = trigger;
            Play(BehaviourRules.Resolve(document.Behaviours, trigger), trigger == "Wake up");
        }

        void FollowActivity()
        {
            activity = new DesktopActivity();
            lastTrigger = null;
            CheckActivity();
            activityTimer.Start();
        }

        art.ContextMenu = new ContextMenu();
        var follow = new MenuItem { Header = AppLanguage.Get("Follow activity"), ToolTip = AppLanguage.Get("Resume automatic behaviour based on desktop activity.") };
        follow.Click += (_, _) => FollowActivity();
        art.ContextMenu.Items.Add(follow);
        var clipsMenu = new MenuItem { Header = AppLanguage.Get("Play clip"), ToolTip = AppLanguage.Get("Choose an animation to play.") };
        foreach (var name in document.Actions)
        {
            var clip = new MenuItem { Header = AppLanguage.ActionName(name).Replace("_", "__") };
            clip.Click += (_, _) =>
            {
                activityTimer.Stop();
                Play(name);
            };
            clipsMenu.Items.Add(clip);
        }
        art.ContextMenu.Items.Add(clipsMenu);
        var quit = new MenuItem { Header = AppLanguage.Get("Quit pet"), ToolTip = AppLanguage.Get("Close the desktop pet.") };
        quit.Click += (_, _) => window.Close();
        art.ContextMenu.Items.Add(quit);
        var about = new MenuItem { Header = AppLanguage.Get("About") };
        about.Click += (_, _) => MessageBox.Show(AppLanguage.About("WPF"), AppLanguage.ProductName);
        art.ContextMenu.Items.Add(about);
        art.MouseLeftButtonDown += (_, e) =>
        {
            if (e.ButtonState == MouseButtonState.Pressed)
                window.DragMove();
        };
        animation.Tick += (_, _) => DrawFrame();
        activityTimer.Tick += (_, _) => CheckActivity();
        window.Closed += (_, _) =>
        {
            animation.Stop();
            activityTimer.Stop();
        };
        if (previewClip == null)
            FollowActivity();
        else
            Play(previewClip, once: true);
        return window;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct LastInputInfo
    {
        public uint Size;
        public uint Tick;
    }

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetLastInputInfo(ref LastInputInfo data);

    private static TimeSpan Inactivity()
    {
        var info = new LastInputInfo { Size = (uint)Marshal.SizeOf<LastInputInfo>() };
        return GetLastInputInfo(ref info)
            ? TimeSpan.FromMilliseconds(unchecked((uint)Environment.TickCount - info.Tick))
            : TimeSpan.Zero;
    }

    internal static BitmapImage Decode(byte[] png)
    {
        using var stream = new MemoryStream(png);
        var image = new BitmapImage();
        image.BeginInit();
        image.CacheOption = BitmapCacheOption.OnLoad;
        image.StreamSource = stream;
        image.EndInit();
        image.Freeze();
        return image;
    }
}
