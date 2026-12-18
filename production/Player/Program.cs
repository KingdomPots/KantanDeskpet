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
        var app = new Application { ShutdownMode = ShutdownMode.OnMainWindowClose };
        if (args.Length == 0)
        {
            MessageBox.Show(AppLanguage.Get("Launch the player from Deskpet Studio or pass a .deskpet file."));
            return;
        }
        try
        {
            string? previewClip = null;
            var temporary = false;
            var identity = args[0];
            bool? expanded = null;
            Point? position = null;
            for (var index = 1; index < args.Length; index++)
            {
                if (args[index] is "--chat" or "--chat-expanded" && expanded == null)
                    expanded = args[index] == "--chat-expanded";
                else if (args[index] == "--position" && index + 1 < args.Length)
                {
                    var parts = args[++index].Split(',');
                    if (parts.Length != 2 || !int.TryParse(parts[0], out var x) || !int.TryParse(parts[1], out var y)
                        || Math.Abs((long)x) > 1000000 || Math.Abs((long)y) > 1000000)
                        throw new InvalidDataException(AppLanguage.Get("Invalid position. Use X,Y."));
                    position = new Point(x, y);
                }
                else if (args[index] == "--stay")
                    continue; // This player is stationary by default.
                else if (args[index] == "--temporary")
                    temporary = true;
                else if (args[index] == "--identity" && index + 1 < args.Length)
                    identity = args[++index];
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
            app.Run(CreateWindow(document, previewClip, identity, position, expanded));
        }
        catch (Exception error) when (PetDocument.IsOpenError(error) || error is NotSupportedException)
        {
            MessageBox.Show(error.Message, $"{AppLanguage.ProductName} {AppLanguage.Get("Player")}");
        }
    }

    private static Window CreateWindow(PetDocument document, string? previewClip, string identity, Point? position, bool? expanded)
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
        if (position is Point origin)
        {
            window.WindowStartupLocation = WindowStartupLocation.Manual;
            window.Left = origin.X;
            window.Top = origin.Y;
        }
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

        (string Clip, bool Once)? beforeChat = null;
        void ChatAnimation(string? wanted)
        {
            var clip = document.Actions.FirstOrDefault(name => string.Equals(name, wanted, StringComparison.OrdinalIgnoreCase));
            if (clip == null)
            {
                if (beforeChat is { } previous) { beforeChat = null; Play(previous.Clip, previous.Once); }
                return;
            }
            beforeChat ??= (action, oneShot);
            Play(clip);
        }
        void PlayNormal(string clip, bool once = false)
        {
            if (beforeChat != null) beforeChat = (clip, once);
            else Play(clip, once);
        }
        void CheckActivity()
        {
            var wake = BehaviourRules.Resolve(document.Behaviours, "Wake up");
            var trigger = activity.Update(sessionClock.Elapsed, Inactivity(), document.Duration(wake));
            if (trigger == lastTrigger)
                return;
            lastTrigger = trigger;
            PlayNormal(BehaviourRules.Resolve(document.Behaviours, trigger), trigger == "Wake up");
        }

        void FollowActivity()
        {
            activity = new DesktopActivity();
            lastTrigger = null;
            CheckActivity();
            activityTimer.Start();
        }

        art.ContextMenu = new ContextMenu();
        var chat = new PetChat(window, art.ContextMenu, identity, () =>
        {
            var baseline = window.Top;
            var hop = new System.Windows.Media.Animation.DoubleAnimation(baseline, baseline - 36, TimeSpan.FromMilliseconds(160))
            { AutoReverse = true, FillBehavior = System.Windows.Media.Animation.FillBehavior.Stop };
            window.BeginAnimation(Window.TopProperty, hop);
        }, ChatAnimation);
        void EditPet()
        {
            try
            {
                StudioLauncher.Open(identity);
                window.Close();
            }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException
                or System.ComponentModel.Win32Exception or InvalidOperationException)
            {
                MessageBox.Show(window, error.Message, AppLanguage.Get("Open Studio"));
            }
        }

        void BuildMenu()
        {
            var items = art.ContextMenu.Items;
            items.Clear();
            MenuItem Item(string label, Action? click = null)
            {
                var item = new MenuItem { Header = AppLanguage.Get(label) };
                if (click != null) item.Click += (_, _) => click();
                return item;
            }
            items.Add(Item(chat.IsVisible ? "Close chat" : "Open chat", chat.Toggle));
            items.Add(Item("Open Studio", EditPet));
            items.Add(new Separator());
            var clips = Item("Animations");
            foreach (var name in document.Actions)
            {
                var clip = new MenuItem { Header = AppLanguage.ActionName(name).Replace("_", "__") };
                clip.Click += (_, _) => { activityTimer.Stop(); PlayNormal(name); };
                clips.Items.Add(clip);
            }
            items.Add(clips);
            var follow = Item("Follow activity");
            follow.IsCheckable = true;
            follow.IsChecked = activityTimer.IsEnabled;
            follow.Click += (_, _) =>
            {
                if (follow.IsChecked) FollowActivity();
                else { activityTimer.Stop(); PlayNormal("Idle"); }
            };
            items.Add(follow);
            items.Add(new Separator());
            var voice = Item("Voice");
            var speak = Item("Speak replies");
            speak.IsCheckable = true;
            speak.IsChecked = chat.SpeakReplies;
            speak.Click += (_, _) => chat.SpeakReplies = speak.IsChecked;
            voice.Items.Add(speak);
            voice.Items.Add(Item("Stop speech", chat.StopSpeech));
            items.Add(voice);
            items.Add(Item("Settings", chat.OpenSettings));
            var language = Item("Language");
            foreach (var code in AppLanguage.Choices)
            {
                var choice = Item(code, () => { AppLanguage.SetPreference(code); chat.RefreshLanguage(); });
                choice.IsChecked = code == AppLanguage.Preference;
                language.Items.Add(choice);
            }
            items.Add(language);
            items.Add(new Separator());
            items.Add(Item("About", () => MessageBox.Show(window, AppLanguage.About("WPF"), AppLanguage.ProductName)));
            items.Add(Item("Quit pet", window.Close));
        }
        BuildMenu();
        art.ContextMenu.Opened += (_, _) => BuildMenu();
        art.MouseLeftButtonDown += (_, e) =>
        {
            if (e.ClickCount == 2) EditPet();
            else if (e.ButtonState == MouseButtonState.Pressed) window.DragMove();
        };
        if (expanded.HasValue)
            window.ContentRendered += OpenInitialChat;
        void OpenInitialChat(object? sender, EventArgs e)
        {
            window.ContentRendered -= OpenInitialChat;
            chat.Open(expanded == true);
        }
        animation.Tick += (_, _) => DrawFrame();
        activityTimer.Tick += (_, _) => CheckActivity();
        window.Closed += (_, _) =>
        {
            chat.Dispose();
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
