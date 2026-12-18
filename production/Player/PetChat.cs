using System.Windows;
using System.Runtime.InteropServices;
using System.Windows.Interop;
using System.Text.RegularExpressions;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;
using Deskpet.Core;

internal sealed class PetChat : IDisposable
{
    private readonly Window pet;
    private readonly Action refreshLabels;
    private readonly List<(TextBlock Label, string Key)> labels = [];

    private TextBlock Label(string source)
    {
        var label = new TextBlock { Text = AppLanguage.Get(source), TextWrapping = TextWrapping.Wrap };
        labels.Add((label, source));
        return label;
    }

    public void RefreshLanguage()
    {
        window.Title = AppLanguage.Get("Pet chat");
        speak.Content = AppLanguage.Get("Speak replies");
        settings.Header = AppLanguage.Get("Chat settings");
        send.ToolTip = AppLanguage.Get(request == null ? "Send" : "Stop");
        expand.ToolTip = AppLanguage.Get(expanded ? "Collapse chat" : "Expand chat");
        input.ToolTip = AppLanguage.Get("Type a message");
        foreach (var (label, key) in labels) label.Text = AppLanguage.Get(key);
        refreshLabels();
    }

    private readonly ContextMenu menu;
    private readonly ChatProfile profile;
    private readonly PetVoice voice = new();
    private readonly Action jump;
    private readonly Action<string?> animate;
    private readonly Queue<string> speechPages = new();
    private readonly CancellationTokenSource lifetime = new();
    private readonly List<ChatMessage> history = [];
    private readonly Window window;
    private readonly Window speech;
    private readonly TextBlock speechText = new() { TextWrapping = TextWrapping.Wrap, MaxWidth = 220 };
    private readonly DispatcherTimer speechTimer = new() { Interval = TimeSpan.FromSeconds(4) };
    private readonly StackPanel messages = new();
    private readonly ScrollViewer scroll;
    private readonly TextBox input = new() { MaxLength = 8000, AcceptsReturn = true, MaxLines = 4, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 3, 6, 0) };
    private readonly Button send = new() { Content = AppLanguage.Get("Send"), Padding = new Thickness(12, 3, 12, 3) };
    private readonly CheckBox speak = new() { Content = AppLanguage.Get("Speak replies"), Margin = new Thickness(0, 8, 0, 4) };
    private readonly ComboBox providers = new() { ItemsSource = ChatProvider.Options, SelectedIndex = 0 };
    private readonly TextBox endpoint = new(), model = new();
    private readonly PasswordBox key = new();
    private readonly StackPanel remoteFields = new() { Visibility = Visibility.Collapsed };
    private readonly TextBlock status = new() { TextWrapping = TextWrapping.Wrap, Foreground = Brushes.DimGray, Margin = new Thickness(0, 4, 0, 0) };
    private readonly Button expand = new() { Content = "↗", Width = 30 };
    private readonly Expander settings;
    private readonly StackPanel toolbar;
    private readonly DockPanel root;
    private readonly Border chrome;
    private bool naming, busy, closing, expanded, composing;
    private CancellationTokenSource? request;
    private static readonly Brush Mint = new SolidColorBrush(Color.FromRgb(152, 235, 200));
    private static readonly Brush Dark = new SolidColorBrush(Color.FromRgb(28, 38, 38));

    public PetChat(Window pet, ContextMenu menu, string identity, Action jump, Action<string?> animate)
    {
        this.pet = pet;
        this.menu = menu;
        this.jump = jump;
        this.animate = animate;
        profile = new ChatProfile(identity);
        window = new Window
        {
            Title = AppLanguage.Get("Pet chat"), Width = 320, Height = 44, WindowStyle = WindowStyle.None, AllowsTransparency = true,
            ShowInTaskbar = false, Topmost = true, ResizeMode = ResizeMode.NoResize,
            WindowStartupLocation = WindowStartupLocation.Manual, Background = Brushes.Transparent, SizeToContent = SizeToContent.Height
        };
        speech = new Window { AllowsTransparency = true, Background = Brushes.Transparent, WindowStyle = WindowStyle.None,
            ShowInTaskbar = false, ShowActivated = false, Topmost = true, SizeToContent = SizeToContent.WidthAndHeight,
            IsHitTestVisible = false, ResizeMode = ResizeMode.NoResize };
        speechText.Foreground = Brushes.WhiteSmoke;
        speech.Content = new Border { Background = Dark, CornerRadius = new CornerRadius(12), BorderBrush = Brushes.LightGray,
            BorderThickness = new Thickness(1), Padding = new Thickness(10), Child = speechText };
        speechTimer.Tick += (_, _) => NextSpeechPage();
        root = new DockPanel { Margin = new Thickness(5) };
        toolbar = new StackPanel { Orientation = Orientation.Horizontal };
        var options = new Button { Content = AppLanguage.Get("Pet menu"), Padding = new Thickness(8, 3, 8, 3) };
        options.Click += (_, _) => { menu.PlacementTarget = options; menu.IsOpen = true; };
        toolbar.Children.Add(options);
        var clear = new Button { Content = AppLanguage.Get("New chat"), Margin = new Thickness(6, 0, 0, 0), Padding = new Thickness(8, 3, 8, 3) };
        clear.Click += (_, _) => { if (!busy) { history.Clear(); messages.Children.Clear(); Greet(); } };
        toolbar.Children.Add(clear);
        DockPanel.SetDock(toolbar, Dock.Top);
        root.Children.Add(toolbar);
        settings = new Expander { Header = AppLanguage.Get("Chat settings"), Margin = new Thickness(0, 7, 0, 7) };
        var settingsContent = new StackPanel();
        settingsContent.Children.Add(speak);
        settingsContent.Children.Add(Label("Pet personality"));
        string[] personalities = ["friendly", "playful", "calm", "shy", "sleepy", "energetic", "tsundere"];
        var personality = new ComboBox { ItemsSource = personalities.Select(value =>
            new { Id = value, Label = AppLanguage.Get(char.ToUpperInvariant(value[0]) + value[1..]) }),
            DisplayMemberPath = "Label", SelectedValuePath = "Id", SelectedValue = profile.Personality };
        personality.SelectionChanged += (_, _) => { if (personality.SelectedValue is string value) profile.SetPersonality(value); };
        settingsContent.Children.Add(personality);
        speak.Unchecked += (_, _) => voice.Stop();
        settingsContent.Children.Add(Label("Reply provider"));
        settingsContent.Children.Add(providers);
        remoteFields.Children.Add(Label("Selecting a provider sends the pet nickname, your preferred name, personality and recent chat to its endpoint when you send a message. Credentials and chat history are kept in this session only."));
        remoteFields.Children.Add(Label("Endpoint")); remoteFields.Children.Add(endpoint);
        remoteFields.Children.Add(Label("Model")); remoteFields.Children.Add(model);
        remoteFields.Children.Add(Label("API key (session only)")); remoteFields.Children.Add(key);
        settingsContent.Children.Add(remoteFields);
        var test = new Button { Content = AppLanguage.Get("Test connection"), Margin = new Thickness(0, 4, 0, 0) };
        remoteFields.Children.Add(test);
        refreshLabels = () =>
        {
            test.Content = AppLanguage.Get("Test connection");
            options.Content = AppLanguage.Get("Pet menu");
            clear.Content = AppLanguage.Get("New chat");
            personality.ItemsSource = personalities.Select(value =>
                new { Id = value, Label = AppLanguage.Get(char.ToUpperInvariant(value[0]) + value[1..]) });
            personality.SelectedValue = profile.Personality;
            providers.Items.Refresh();
        };
        test.Click += async (_, _) =>
        {
            if (busy || providers.SelectedItem is not ChatProvider provider) return;
            busy = true; send.IsEnabled = providers.IsEnabled = test.IsEnabled = endpoint.IsEnabled = model.IsEnabled = key.IsEnabled = false;
            status.Text = AppLanguage.Get("Waiting for reply…");
            try { await ChatApi.ReplyAsync(provider, endpoint.Text, model.Text, key.Password, "Pet", "", "friendly", [new("user", "Reply with OK.")], lifetime.Token); status.Text = AppLanguage.Get("Connection successful."); }
            catch (Exception) { if (!closing) status.Text = AppLanguage.Get("Connection failed."); }
            finally { busy = false; send.IsEnabled = providers.IsEnabled = test.IsEnabled = endpoint.IsEnabled = model.IsEnabled = key.IsEnabled = true; }
        };
        endpoint.TextChanged += (_, _) => { key.Clear(); history.Clear(); };
        key.PasswordChanged += (_, _) => history.Clear();
        model.TextChanged += (_, _) => history.Clear();
        settings.Content = new ScrollViewer { Content = settingsContent, MaxHeight = 180, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        providers.SelectionChanged += (_, _) =>
        {
            if (providers.SelectedItem is not ChatProvider selected) return;
            remoteFields.Visibility = selected.Name == "Offline" ? Visibility.Collapsed : Visibility.Visible;
            endpoint.Text = selected.Endpoint; model.Text = selected.Model; key.Clear(); history.Clear();
        };
        DockPanel.SetDock(settings, Dock.Top);
        root.Children.Add(settings);
        var compose = new DockPanel { LastChildFill = true };
        DockPanel.SetDock(send, Dock.Right);
        DockPanel.SetDock(expand, Dock.Right);
        var field = new Grid();
        var hint = Label("Message your pet");
        hint.IsHitTestVisible = false;
        hint.VerticalAlignment = VerticalAlignment.Center;
        hint.Foreground = Brushes.LightGray;
        hint.Margin = new Thickness(8, 0, 0, 0);
        hint.TextWrapping = TextWrapping.NoWrap;
        input.TextChanged += (_, _) => hint.Visibility = input.Text.Length == 0 ? Visibility.Visible : Visibility.Collapsed;
        field.Children.Add(input);
        field.Children.Add(hint);
        compose.Children.Add(expand);
        compose.Children.Add(send);
        compose.Children.Add(field);
        send.Content = "➤"; send.Width = 32; send.Padding = new Thickness(0);
        send.ToolTip = AppLanguage.Get("Send");
        expand.ToolTip = AppLanguage.Get("Expand chat");
        foreach (var button in new[] { send, expand })
        {
            button.Background = Dark; button.Foreground = Mint; button.BorderThickness = new Thickness(0);
            button.FontSize = 16;
            button.Focusable = false;
        }
        input.Background = Dark; input.Foreground = Brushes.White; input.CaretBrush = Mint;
        input.BorderThickness = new Thickness(0); input.Padding = new Thickness(6, 5, 6, 5);
        input.Margin = new Thickness(0); input.FontSize = 14; input.MinHeight = 32;
        input.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
        input.ToolTip = AppLanguage.Get("Type a message");
        expand.Click += (_, _) => SetExpanded(!expanded);
        var footer = new StackPanel(); footer.Children.Add(compose); footer.Children.Add(status);
        DockPanel.SetDock(footer, Dock.Bottom);
        root.Children.Add(footer);
        scroll = new ScrollViewer { Content = messages, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        root.Children.Add(scroll);
        chrome = new Border { Background = Dark, BorderBrush = Mint, BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(9), Child = root };
        window.Content = chrome;
        SetExpanded(false);
        window.SizeChanged += (_, _) =>
        {
            if (window.IsVisible) Position();
            if (speech.IsVisible) PositionSpeech();
        };
        TextCompositionManager.AddPreviewTextInputStartHandler(input, (_, _) => composing = true);
        TextCompositionManager.AddPreviewTextInputUpdateHandler(input, (_, _) => composing = true);
        TextCompositionManager.AddPreviewTextInputHandler(input, (_, _) => composing = false);
        input.LostKeyboardFocus += (_, _) => composing = false;
        send.Click += async (_, _) => { if (request != null) request.Cancel(); else await Submit(); };
        input.PreviewKeyDown += async (_, e) => { if (e.Key == Key.Enter && !composing && !Keyboard.Modifiers.HasFlag(ModifierKeys.Shift)) { e.Handled = true; if (!e.IsRepeat) await Submit(); } };
        window.Closing += (_, e) => { if (!closing) { e.Cancel = true; naming = false; DismissSpeech(); window.Hide(); } };
        window.PreviewKeyDown += (_, e) => { if (e.Key == Key.E && Keyboard.Modifiers == ModifierKeys.Control) { e.Handled = true; SetExpanded(!expanded); } else if (e.Key == Key.Escape) { e.Handled = true; naming = false; DismissSpeech(); window.Hide(); } };
        pet.PreviewKeyDown += (_, e) => { if (e.Key == Key.Escape) DismissSpeech(); };
        pet.LocationChanged += (_, _) => { if (window.IsVisible) Position(); if (speech.IsVisible) PositionSpeech(); };
    }

    private void SetExpanded(bool value)
    {
        expanded = value;
        toolbar.Visibility = settings.Visibility = scroll.Visibility = status.Visibility = value ? Visibility.Visible : Visibility.Collapsed;
        expand.Content = value ? "↙" : "↗";
        expand.ToolTip = AppLanguage.Get(value ? "Collapse chat" : "Expand chat");
        chrome.Background = Dark;
        settings.Foreground = speak.Foreground = Brushes.WhiteSmoke;
        status.Foreground = Mint;
        foreach (var (label, _) in labels) label.Foreground = Brushes.LightGray;
        if (!value) settings.IsExpanded = false;
        window.Width = value ? 340 : 320;
        window.SizeToContent = value ? SizeToContent.Manual : SizeToContent.Height;
        if (value) window.Height = 415;
        else window.Height = 44;
        if (window.IsVisible) { window.UpdateLayout(); Position(); input.Focus(); }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeRect { public int Left, Top, Right, Bottom; }

    [StructLayout(LayoutKind.Sequential)]
    private struct MonitorInfo
    {
        public int Size;
        public NativeRect Monitor, Work;
        public uint Flags;
    }

    [DllImport("user32.dll")]
    private static extern IntPtr MonitorFromWindow(IntPtr hwnd, uint flags);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetMonitorInfo(IntPtr monitor, ref MonitorInfo info);

    private Rect PetWorkArea()
    {
        var source = PresentationSource.FromVisual(pet);
        if (source?.CompositionTarget == null) return SystemParameters.WorkArea;
        var monitor = MonitorFromWindow(new WindowInteropHelper(pet).Handle, 2);
        var info = new MonitorInfo { Size = Marshal.SizeOf<MonitorInfo>() };
        if (monitor == IntPtr.Zero || !GetMonitorInfo(monitor, ref info)) return SystemParameters.WorkArea;
        var transform = source.CompositionTarget.TransformFromDevice;
        return new Rect(transform.Transform(new Point(info.Work.Left, info.Work.Top)),
            transform.Transform(new Point(info.Work.Right, info.Work.Bottom)));
    }

    private void Position()
    {
        var work = PetWorkArea();
        var height = Math.Max(window.ActualHeight, 44);
        window.Left = Math.Clamp(pet.Left + (pet.Width - window.Width) / 2, work.Left, Math.Max(work.Left, work.Right - window.Width));
        if (expanded)
        {
            var x = pet.Left + pet.Width + 10;
            if (x + window.Width > work.Right) x = pet.Left - window.Width - 10;
            window.Left = Math.Clamp(x, work.Left, Math.Max(work.Left, work.Right - window.Width));
            window.Top = Math.Clamp(pet.Top + (pet.Height - height) / 2, work.Top, Math.Max(work.Top, work.Bottom - height));
            return;
        }
        var below = pet.Top + pet.Height + 8;
        window.Top = Math.Clamp(below + height <= work.Bottom ? below : pet.Top - height - 8,
            work.Top, Math.Max(work.Top, work.Bottom - height));
    }

    public bool IsVisible => window.IsVisible;
    public bool SpeakReplies { get => speak.IsChecked == true; set => speak.IsChecked = value; }
    public void StopSpeech() { voice.Stop(); DismissSpeech(); }

    public void Open(bool expanded = false)
    {
        if (window.Owner == null) window.Owner = pet;
        SetExpanded(expanded);
        Position();
        window.Show();
        window.UpdateLayout();
        Position();
        window.Activate();
        input.Focus();
        if (messages.Children.Count == 0) Greet();
    }

    public void OpenSettings()
    {
        Open(true); settings.IsExpanded = true;
    }

    public void Toggle()
    {
        if (window.IsVisible) { window.Hide(); naming = false; DismissSpeech(); return; }
        Open();
    }
    private void Greet()
    {
        naming = false;
        Bubble(profile.Nickname.Length == 0 ? OfflineChat.Reply("intro") : Greeting(), false);
    }

    private string Greeting() => OfflineChat.Reply(profile.Personality == "friendly" ? "hello" : "hello_" + profile.Personality, profile.Nickname);
    private void Bubble(string text, bool user)
    {
        messages.Children.Add(new Border
        {
            Background = new SolidColorBrush(user ? Color.FromRgb(51, 84, 75) : Color.FromRgb(47, 58, 63)),
            CornerRadius = new CornerRadius(10), Padding = new Thickness(10, 7, 10, 7), Margin = new Thickness(4),
            HorizontalAlignment = user ? HorizontalAlignment.Right : HorizontalAlignment.Left, MaxWidth = 255,
            Child = new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, Foreground = Brushes.WhiteSmoke }
        });
        scroll.ScrollToBottom();
        if (!user && pet.IsVisible) ShowSpeech(text);
        if (!user && speak.IsChecked == true && !voice.Speak(text)) status.Text = AppLanguage.Get("Windows voice is unavailable.");
    }

    private void PositionSpeech()
    {
        var work = PetWorkArea();
        speech.Left = Math.Clamp(pet.Left + (pet.Width - 230) / 2, work.Left, Math.Max(work.Left, work.Right - 230));
        var height = Math.Max(speech.ActualHeight, 45);
        var above = pet.Top - height - 8 >= work.Top;
        var y = above ? pet.Top - height - 8 : pet.Top + pet.Height + 8;
        if (!expanded && window.IsVisible && y < window.Top + window.ActualHeight && y + height > window.Top)
            y = above ? window.Top - height - 6 : window.Top + window.ActualHeight + 6;
        speech.Top = Math.Clamp(y, work.Top, Math.Max(work.Top, work.Bottom - height));
    }

    private void ShowSpeech(string text)
    {
        speechPages.Clear();
        // Keep each page comfortably readable and split long words as needed.
        while (text.Length > 140)
        {
            var limit = text.LastIndexOf(' ', 139, 140);
            if (limit < 50) limit = char.IsHighSurrogate(text[139]) ? 139 : 140;
            speechPages.Enqueue(text[..limit]);
            text = text[limit..].TrimStart();
        }
        if (text.Length > 0) speechPages.Enqueue(text);
        if (speech.Owner == null) speech.Owner = pet;
        animate("Talking");
        NextSpeechPage();
    }

    private void NextSpeechPage()
    {
        speechTimer.Stop();
        if (!speechPages.TryDequeue(out var next)) { DismissSpeech(); return; }
        speechText.Text = next;
        speech.Show(); speech.UpdateLayout(); PositionSpeech();
        speechTimer.Interval = TimeSpan.FromSeconds(Math.Clamp(next.Length / 15.0, 3, 10));
        speechTimer.Start();
    }

    private void DismissSpeech()
    {
        speechTimer.Stop(); speechPages.Clear(); speech.Hide();
        animate(null);
    }
    private async Task Submit()
    {
        var text = input.Text.Trim();
        if (text.Length == 0 || busy) return;
        input.Clear(); Bubble(text, true); status.Text = "";
        if (text.Equals("/cancel", StringComparison.OrdinalIgnoreCase)) { naming = false; Bubble(AppLanguage.Get("Cancelled"), false); return; }
        if (text.Equals("/name", StringComparison.OrdinalIgnoreCase) || OfflineChat.Intent(text) == "name")
        { naming = true; Bubble(OfflineChat.Reply("name_prompt"), false); return; }
        var rename = Regex.Match(text, @"^(?:/name\s+|your name is now\s+|i(?:'ll| will) call you\s+)(.+)$", RegexOptions.IgnoreCase);
        if (naming && OfflineChat.Intent(text) != null) naming = false;
        if (naming || rename.Success)
        {
            var name = (rename.Success ? rename.Groups[1].Value : text).Trim().Trim('"', (char)39, '.', '!', '?');
            if (name.Length == 0) { Bubble(OfflineChat.Reply("name_prompt"), false); return; }
            if (name.Length > 60) { Bubble(AppLanguage.Get("Please choose a nickname under 60 characters."), false); return; }
            profile.Name(name); naming = false; history.Clear(); Bubble(OfflineChat.Reply("name_set", profile.Nickname), false); return;
        }
        var address = Regex.Match(text, @"^(?:call me\s+|зови меня\s+|叫我)(.+)$", RegexOptions.IgnoreCase);
        if (!address.Success) address = Regex.Match(text, @"^(.+)と呼んで$");
        if (address.Success)
        {
            var name = address.Groups[1].Value.Trim();
            if (name.Length > 60) { Bubble(AppLanguage.Get("Please choose a nickname under 60 characters."), false); return; }
            profile.CallUser(name); history.Clear(); Bubble(OfflineChat.Reply("user_name_set", name), false); return;
        }
        var intent = OfflineChat.Intent(text);
        switch (intent)
        {
            case "identity": Bubble(OfflineChat.Reply(profile.Nickname.Length == 0 ? "intro" : "identity", profile.Nickname), false); return;
            case "help": Bubble(OfflineChat.Reply("help", profile.Nickname), false); return;
            case "time": Bubble(DateTime.Now.ToShortTimeString(), false); return;
            case "date": Bubble(DateTime.Now.ToLongDateString(), false); return;
            case "jump": jump(); Bubble(OfflineChat.Reply("jump", profile.Nickname), false); return;
            case "mute": speak.IsChecked = false; Bubble(OfflineChat.Reply("mute", profile.Nickname), false); return;
            case "unmute": speak.IsChecked = true; Bubble(OfflineChat.Reply("unmute", profile.Nickname), false); return;
        }
        if (providers.SelectedItem is not ChatProvider provider || provider.Name == "Offline")
        { Bubble(intent == "hello" ? Greeting() : OfflineChat.Reply(intent ?? "fallback", profile.Nickname), false); return; }
        busy = true; request = CancellationTokenSource.CreateLinkedTokenSource(lifetime.Token); send.Content = "■"; send.ToolTip = AppLanguage.Get("Stop"); providers.IsEnabled = false; endpoint.IsEnabled = model.IsEnabled = key.IsEnabled = false;
        status.Text = AppLanguage.Get("Waiting for reply…");
        try
        {
            DismissSpeech();
            speechText.Text = "…";
            speech.Owner ??= pet;
            speech.Show(); speech.UpdateLayout(); PositionSpeech();
            animate("Thinking");
            var context = history.Append(new ChatMessage("user", text)).ToArray();
            var reply = await ChatApi.ReplyAsync(provider, endpoint.Text, model.Text, key.Password, profile.Nickname, profile.Address, profile.Personality, context, request.Token);
            if (closing) return;
            history.Add(context[^1]);
            history.Add(new("assistant", reply));
            if (history.Count > 12) history.RemoveRange(0, history.Count - 12);
            Bubble(reply, false); status.Text = "";
        }
        catch (OperationCanceledException) when (request.IsCancellationRequested) { if (!closing) DismissSpeech(); }
        catch (Exception)
        {
            if (!closing) { status.Text = AppLanguage.Get("Provider unavailable. Using an offline reply."); Bubble(intent == "hello" ? Greeting() : OfflineChat.Reply(intent ?? "fallback", profile.Nickname), false); }
        }
        finally { request?.Dispose(); request = null; busy = false; send.Content = "➤"; send.ToolTip = AppLanguage.Get("Send"); send.IsEnabled = true; providers.IsEnabled = true; endpoint.IsEnabled = model.IsEnabled = key.IsEnabled = true; }
    }

    public void Dispose()
    {
        closing = true; lifetime.Cancel(); lifetime.Dispose(); voice.Dispose();
        speechTimer.Stop();
        if (speech.IsLoaded) speech.Close();
        if (window.IsLoaded) window.Close();
    }
}



