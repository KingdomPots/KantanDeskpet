using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Deskpet.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Controls.Primitives;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Microsoft.Windows.Storage.Pickers;
using Windows.System;
using Windows.Storage.Streams;

namespace Deskpet.Studio;

internal sealed class StudioWindow : Window
{
    private readonly List<(ButtonBase Button, string Label, string Hint)> commands = new();
    private readonly List<(MenuBarItem Menu, string Label)> commandMenus = new();
    private readonly Grid workspace = new();
    private readonly Border dock = new() { Padding = new Thickness(12) };
    private readonly StackPanel layers = new() { Spacing = 8 };
    private readonly ScrollViewer layerScroll = new();
    private readonly Slider scale = PropertySlider.Create(60, 135);
    private readonly Button resize = new() { HorizontalAlignment = HorizontalAlignment.Stretch };
    private readonly CheckBox moveJoints = new() { Visibility = Visibility.Collapsed };
    private bool scaleDrag, syncingScale;
    private readonly Button floatButton = new() { Content = AppLanguage.Get("Float layers") };
    private readonly ToggleButton pin = new() { Content = AppLanguage.Get("Pin layers") };
    private readonly Button run = new() { Content = AppLanguage.Get("Run pet"), IsEnabled = false };
    private readonly Button paint = new() { Content = AppLanguage.Get("Paint"), IsEnabled = false };
    private readonly Button save = new() { Content = AppLanguage.Get("Save copy…"), IsEnabled = false };
    private readonly Button undo = new() { Content = AppLanguage.Get("Undo"), IsEnabled = false };
    private readonly Button redo = new() { Content = AppLanguage.Get("Redo"), IsEnabled = false };
    private readonly ComboBox language = new() { Width = 120 };
    private readonly ListView components = new() { SelectionMode = ListViewSelectionMode.Single };
    private readonly ListView frameActions = new() { SelectionMode = ListViewSelectionMode.Single };
    private readonly Slider drawingFrame = new()
    {
        Minimum = 1, Maximum = 1, Value = 1, StepFrequency = 1, SnapsTo = SliderSnapsTo.StepValues,
        Padding = new Thickness(10, 6, 10, 6), Visibility = Visibility.Collapsed
    };
    private PetDocument? drawing;
    private HandDrawnEditSession? drawingEdit;
    private bool IsDirty => edit?.IsDirty == true || drawingEdit?.IsDirty == true;
    private string? DrawingAction => (frameActions.SelectedItem as ListViewItem)?.Tag as string;
    private int DrawingFrame => (int)drawingFrame.Value - 1;
    private int previewRevision;
    private readonly ComboBox paintLayers = new() { Header = AppLanguage.Get("Paint layer"), HorizontalAlignment = HorizontalAlignment.Stretch };
    private readonly TextBlock status = new() { Text = AppLanguage.Get("Open a .deskpet project"), TextWrapping = TextWrapping.Wrap };
    private readonly Image preview = new() { MaxWidth = 450, MaxHeight = 450 };
    private readonly RigPreview rigPreview = new();
    private readonly StackPanel timeline = new() { Spacing = 6, Visibility = Visibility.Collapsed };
    private readonly ComboBox action = new() { Header = AppLanguage.Get("Clip"), MinWidth = 120 };
    private readonly Slider frame = new() { Minimum = 0, Maximum = 23, StepFrequency = 1, SnapsTo = SliderSnapsTo.StepValues, Header = AppLanguage.Get("Frame") };
    private readonly Slider swing = PropertySlider.Angle();
    private readonly Slider bend = PropertySlider.Angle();
    private readonly Button setKey = new() { Content = AppLanguage.Get("Set keyframe") };
    private readonly Button behaviours = new() { Content = AppLanguage.Get("Behaviours…") };
    private readonly TextBlock keyStatus = new() { VerticalAlignment = VerticalAlignment.Center };
    private Dictionary<string, JointAngles> pose = [];
    private bool syncingPose;
    private readonly string layoutPath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Kantan", "Deskpet", "ProductionTrial", "layout.json");
    private Window? floating;
    private PaintWindow? painter;
    private SkeletalEditSession? edit;
    private string? projectPath;
    private string? projectWindowProperty;
    private bool closing;
    private bool choosing;

    public StudioWindow(string? initialPath)
    {
        Title = $"{AppLanguage.ProductName} {AppLanguage.Get("Studio")}";
        AppWindow.Resize(new Windows.Graphics.SizeInt32(1020, 700));
        var root = new Grid { RowSpacing = 4, RequestedTheme = ElementTheme.Dark, Background = Brush(0x23272c) };
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        var toolbar = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 6, Padding = new Thickness(8, 4, 8, 4), Background = Brush(0x202429) };
        var open = new Button { Content = AppLanguage.Get("Open pet…") };
        open.Click += async (_, _) => await ChooseProject();
        paint.Click += (_, _) => OpenPaint();
        components.DoubleTapped += (_, _) => OpenPaint();
        frameActions.DoubleTapped += (_, _) => OpenPaint();
        components.SelectionChanged += (_, _) => SelectComponent();
        save.Click += async (_, _) => await SaveCopy();
        undo.Click += async (_, _) => await ChangeHistory(redoEdit: false);
        redo.Click += async (_, _) => await ChangeHistory(redoEdit: true);
        run.Click += (_, _) => RunPet();
        behaviours.Click += async (_, _) => await EditBehaviour();
        floatButton.Click += (_, _) => ToggleDock();
        pin.Checked += (_, _) => floatButton.IsEnabled = false;
        pin.Unchecked += (_, _) => floatButton.IsEnabled = true;
        var restore = new Button { Content = AppLanguage.Get("Restore layout") };
        var about = new Button { Content = AppLanguage.Get("About") };
        about.Click += async (_, _) => await new ContentDialog
        {
            Title = AppLanguage.ProductName,
            Content = AppLanguage.About("WinUI 3 / Win2D"),
            CloseButtonText = AppLanguage.Get("OK"), XamlRoot = ((FrameworkElement)Content).XamlRoot
        }.ShowAsync();
        language.ItemsSource = AppLanguage.Choices
            .Select(value => new ComboBoxItem { Content = AppLanguage.Get(value), Tag = value }).ToArray();
        language.SelectedItem = language.Items.Cast<ComboBoxItem>().SingleOrDefault(item => Equals(item.Tag, AppLanguage.Preference));
        language.SelectionChanged += (_, _) => { if (language.SelectedItem is ComboBoxItem item && item.Tag is string value) { AppLanguage.SetPreference(value); RefreshLanguage(); } };
        restore.Click += (_, _) =>
        {
            floating?.Close();
            pin.IsChecked = false;
        };
        commands.AddRange([
            (open, "Open pet…", "Open a project file."), (paint, "Paint", "Draw on selected layer."),
            (save, "Save copy…", "Save a copy of this project."), (undo, "Undo", "Undo the last edit."),
            (redo, "Redo", "Redo the last edit."), (run, "Run pet", "Launch the desktop pet."),
            (floatButton, "Float layers", "Float layers"), (pin, "Pin layers", "Pin layers"),
            (restore, "Restore layout", "Restore layout"), (about, "About", "About")
        ]);
        var menus = new MenuBar { Background = Brush(0x202429) };
        AddMenu(menus, "File", (open, async () => await ChooseProject()), (save, async () => await SaveCopy()));
        AddMenu(menus, "Edit", (undo, async () => await ChangeHistory(false)), (redo, async () => await ChangeHistory(true)), (paint, OpenPaint));
        AddMenu(menus, "Behaviour", (behaviours, async () => await EditBehaviour()), (run, () => RunPet()));
        AddMenu(menus, "View", (floatButton, ToggleDock), (pin, () => pin.IsChecked = pin.IsChecked != true),
            (restore, () => { floating?.Close(); pin.IsChecked = false; }));
        toolbar.Children.Add(new TextBlock
        {
            Text = AppLanguage.ProductName, VerticalAlignment = VerticalAlignment.Center,
            FontWeight = Microsoft.UI.Text.FontWeights.SemiBold, Margin = new Thickness(0, 0, 8, 0)
        });
        foreach (var button in new ButtonBase[] { open, save, undo, redo, paint, run })
            toolbar.Children.Add(button);
        run.Background = Brush(0x9cdac5);
        run.Foreground = Brush(0x182d27);
        AddShortcut(open, VirtualKey.O);
        AddShortcut(save, VirtualKey.S);
        AddShortcut(save, VirtualKey.S, VirtualKeyModifiers.Control | VirtualKeyModifiers.Shift);
        AddShortcut(undo, VirtualKey.Z);
        AddShortcut(redo, VirtualKey.Y);
        AddShortcut(redo, VirtualKey.Z, VirtualKeyModifiers.Control | VirtualKeyModifiers.Shift);
        AddShortcut(run, VirtualKey.Space);
        toolbar.Children.Add(language);
        toolbar.Children.Add(about);
        var header = new StackPanel();
        header.Children.Add(menus);
        header.Children.Add(Scrollable(toolbar));
        root.Children.Add(header);
        dock.Background = Brush(0x292e33);
        dock.BorderBrush = Brush(0x464e53);
        dock.BorderThickness = new Thickness(0, 0, 1, 0);
        workspace.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(230) });
        workspace.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        layerScroll.Content = layers;
        dock.Child = layerScroll;
        components.MaxHeight = 206;
        frameActions.MaxHeight = 300;
        scale.AddHandler(UIElement.PointerPressedEvent, new PointerEventHandler((_, _) => scaleDrag = true), true);
        scale.AddHandler(UIElement.PointerCaptureLostEvent, new PointerEventHandler((_, _) => FinishScale()), true);
        scale.AddHandler(UIElement.PointerReleasedEvent, new PointerEventHandler((_, _) => FinishScale()), true);
        scale.ValueChanged += (_, _) => ChangeScale();
        resize.Click += async (_, _) => await ResizeCanvas();
        workspace.Children.Add(dock);
        Grid.SetColumn(preview, 1);
        workspace.Children.Add(preview);
        rigPreview.View.Visibility = Visibility.Collapsed;
        rigPreview.ReportError = message => status.Text = $"{AppLanguage.Get("Error")}: {message}";
        rigPreview.JointDragged = angles =>
        {
            if (painter == null && rigPreview.Selected is string limb)
            {
                pose[limb] = angles;
                SyncAngles();
            }
        };
        Grid.SetColumn(rigPreview.View, 1);
        workspace.Children.Add(rigPreview.View);
        Grid.SetRow(workspace, 1);
        root.Children.Add(workspace);
        workspace.SizeChanged += (_, args) =>
        {
            if (floating == null)
                workspace.ColumnDefinitions[0].Width = new GridLength(args.NewSize.Width < 760 ? 170 : 230);
        };
        var posing = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 12 };
        foreach (var field in new FrameworkElement[] { action, swing, bend, setKey, keyStatus, behaviours })
            posing.Children.Add(field);
        timeline.Children.Add(Scrollable(posing));
        timeline.Children.Add(frame);
        timeline.Background = Brush(0x292e33);
        timeline.Padding = new Thickness(10, 6, 10, 6);
        action.SelectionChanged += (_, _) => SelectClip();
        frame.ValueChanged += (_, _) => { if (!syncingPose) LoadPose(); };
        drawingFrame.ValueChanged += async (_, _) => await ShowDrawingFrame();
        frameActions.SelectionChanged += async (_, _) =>
        {
            if (drawing == null || frameActions.SelectedItem is not ListViewItem { Tag: string clip })
                return;
            drawingFrame.Maximum = Math.Max(1, drawing.FrameClips[clip].Frames.Count);
            drawingFrame.Value = 1;
            await ShowDrawingFrame();
        };
        swing.ValueChanged += (_, _) => PreviewAngles();
        bend.ValueChanged += (_, _) => PreviewAngles();
        setKey.Click += (_, _) => StoreKey();
        Grid.SetRow(timeline, 2);
        root.Children.Add(timeline);
        Grid.SetRow(drawingFrame, 2);
        root.Children.Add(drawingFrame);
        Grid.SetRow(status, 3);
        status.Padding = new Thickness(8, 3, 8, 3);
        status.Foreground = Brush(0xb6c1cb);
        root.Children.Add(status);
        Content = root;
        RefreshLanguage();
        AppWindow.Closing += async (_, args) =>
        {
            if (closing || (!IsDirty && painter?.IsBusy != true))
                return;
            args.Cancel = true;
            if (painter?.IsBusy != true && await ConfirmDiscard())
            {
                closing = true;
                Close();
            }
        };
        Closed += (_, _) =>
        {
            SaveLayout();
            closing = true;
            floating?.Close();
            painter?.Close();
            rigPreview.Close();
        };
        var startup = initialPath ?? Path.Combine(AppContext.BaseDirectory, "fixtures", "hand-drawn.deskpet");
        if (initialPath != null || File.Exists(startup))
            DispatcherQueue.TryEnqueue(async () => await OpenProject(startup));
        DispatcherQueue.TryEnqueue(RestoreLayout);
    }

    private static ScrollViewer Scrollable(UIElement content) => new()
    {
        Content = content, HorizontalScrollMode = ScrollMode.Enabled,
        HorizontalScrollBarVisibility = ScrollBarVisibility.Auto,
        VerticalScrollBarVisibility = ScrollBarVisibility.Disabled
    };

    private static SolidColorBrush Brush(uint rgb)
        => new(Windows.UI.Color.FromArgb(255, (byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb));

    private void AddMenu(MenuBar bar, string label, params (ButtonBase Button, Action Invoke)[] commands)
    {
        var menu = new MenuBarItem();
        foreach (var (button, invoke) in commands)
        {
            var item = new MenuFlyoutItem();
            item.Click += (_, _) => invoke();
            var binding = new Microsoft.UI.Xaml.Data.Binding { Source = button, Path = new PropertyPath("IsEnabled") };
            item.SetBinding(Control.IsEnabledProperty, binding);
            item.SetBinding(MenuFlyoutItem.TextProperty, new Microsoft.UI.Xaml.Data.Binding
            {
                Source = button, Path = new PropertyPath("Content")
            });
            menu.Items.Add(item);
        }
        commandMenus.Add((menu, label));
        bar.Items.Add(menu);
    }

    private static void AddShortcut(ButtonBase button, VirtualKey key, VirtualKeyModifiers modifiers = VirtualKeyModifiers.Control)
        => button.KeyboardAccelerators.Add(new KeyboardAccelerator { Key = key, Modifiers = modifiers });

    private void RefreshLanguage()
    {
        foreach (var (menu, label) in commandMenus)
            menu.Title = AppLanguage.Get(label);
        foreach (var (button, label, hint) in commands)
        {
            button.Content = AppLanguage.Get(label);
            ToolTipService.SetToolTip(button, AppLanguage.Get(hint));
        }
        floatButton.Content = AppLanguage.Get(floating == null ? "Float layers" : "Redock layers");
        ToolTipService.SetToolTip(language, AppLanguage.Get("Language"));
        paintLayers.Header = AppLanguage.Get("Paint layer");
        moveJoints.Content = new TextBlock { Text = AppLanguage.Get("Move joints with body"), TextWrapping = TextWrapping.Wrap };
        action.Header = AppLanguage.Get("Clip");
        frame.Header = AppLanguage.Get("Frame");
        drawingFrame.Header = AppLanguage.Get("Frame");
        setKey.Content = AppLanguage.Get("Set keyframe");
        behaviours.Content = AppLanguage.Get("Behaviours…");
        foreach (var item in language.Items.OfType<ComboBoxItem>())
            if (item.Tag is string value) item.Content = AppLanguage.Get(value);
        if (projectPath == null) status.Text = AppLanguage.Get("Open a .deskpet project");
        if (floating != null) floating.Title = AppLanguage.Get("Deskpet Layers");
        foreach (var label in layers.Children.OfType<TextBlock>())
            if (label.Tag is string key)
                label.Text = label == layers.Children[0] ? AppLanguage.Get(key) : AppLanguage.ActionName(key);
        foreach (var item in components.Items.OfType<ListViewItem>())
            item.Content = AppLanguage.Get((string)item.Tag);
        foreach (var item in frameActions.Items.OfType<ListViewItem>())
            item.Content = AppLanguage.ActionName((string)item.Tag);
        foreach (var item in action.Items.OfType<ComboBoxItem>())
            item.Content = AppLanguage.ActionName((string)item.Tag);
        if (edit != null && SelectedPart != null)
        {
            var layer = paintLayers.SelectedIndex;
            SelectComponent();
            paintLayers.SelectedIndex = layer;
        }
        painter?.RefreshLanguage();
        RefreshKeyStatus();
        UpdateEditingButtons();
    }

    private string? SelectedPart => (components.SelectedItem as ListViewItem)?.Tag as string;
    private string? SelectedAction => (action.SelectedItem as ComboBoxItem)?.Tag as string;

    private void RestoreLayout()
    {
        try
        {
            if (!File.Exists(layoutPath) ||
                JsonSerializer.Deserialize<PanelLayout>(File.ReadAllText(layoutPath)) is not { } saved)
                return;
            pin.IsChecked = saved.Pinned;
            if (saved.Floating && !saved.Pinned)
                ToggleDock();
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException)
        {
            // Keep the default dock if settings cannot be read.
        }
    }

    private void SaveLayout()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(layoutPath)!);
            File.WriteAllText(layoutPath, JsonSerializer.Serialize(new PanelLayout(pin.IsChecked == true, floating != null)));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            // An unavailable settings folder should not keep the studio open.
        }
    }

    private sealed record PanelLayout(bool Pinned, bool Floating);

    private async Task ChooseProject()
    {
        if (painter != null || choosing || !await ConfirmDiscard())
            return;
        choosing = true;
        try
        {
            var picker = new FileOpenPicker(AppWindow.Id);
            picker.FileTypeFilter.Add(".deskpet");
            var file = await picker.PickSingleFileAsync();
            if (file != null)
                await OpenProject(file.Path);
        }
        finally
        {
            choosing = false;
        }
    }

    private async Task OpenProject(string path)
    {
        try
        {
            var pet = PetDocument.Open(path);
            previewRevision++;
            preview.Source = null;
            drawing = pet.Kind == PetKind.HandDrawn ? pet : null;
            drawingEdit = drawing == null ? null : new HandDrawnEditSession(drawing);
            edit = pet.Kind == PetKind.Skeletal ? new SkeletalEditSession(pet) : null;
            rigPreview.Session = edit;
            preview.Visibility = edit == null ? Visibility.Visible : Visibility.Collapsed;
            rigPreview.View.Visibility = timeline.Visibility = edit == null ? Visibility.Collapsed : Visibility.Visible;
            drawingFrame.Visibility = drawing == null ? Visibility.Collapsed : Visibility.Visible;
            layers.Children.Clear();
            layers.Children.Add(new TextBlock { Tag = pet.Kind == PetKind.HandDrawn ? "Actions" : "Components", Text = AppLanguage.Get(pet.Kind == PetKind.HandDrawn ? "Actions" : "Components"),
                                                FontSize = 20 });
            if (edit != null)
            {
                layers.Children.Add(components);
                layers.Children.Add(paintLayers);
                layers.Children.Add(scale);
                layers.Children.Add(moveJoints);
                layers.Children.Add(resize);
                components.ItemsSource = edit.Rig.Components.Reverse().Select(component => new ListViewItem { Tag = component.Name, Content = AppLanguage.Get(component.Name) }).ToArray();
                components.SelectedItem = components.Items.OfType<ListViewItem>().FirstOrDefault(i => Equals(i.Tag, "Head"));
                action.ItemsSource = edit.Rig.Actions.Select(name => new ComboBoxItem { Tag = name, Content = AppLanguage.ActionName(name) }).ToArray();
                action.SelectedItem = action.Items.OfType<ComboBoxItem>().First(i => Equals(i.Tag, "Idle"));
                SelectClip();
            }
            else
            {
                layers.Children.Add(frameActions);
                frameActions.ItemsSource = pet.FrameClips.Keys.Select(name =>
                    new ListViewItem { Tag = name, Content = AppLanguage.ActionName(name) }).ToArray();
                frameActions.SelectedItem = frameActions.Items.OfType<ListViewItem>().First(item => Equals(item.Tag, "Idle"));
            }
            status.Text = Path.GetFileName(path);
            projectPath = Path.GetFullPath(path);
            RegisterProjectWindow();
            UpdateEditingButtons();
            await rigPreview.Reload();
        }
        catch (Exception error) when (PetDocument.IsOpenError(error) || error is System.Runtime.InteropServices.COMException)
        {
            status.Text = $"{AppLanguage.Get("Error")}: {error.Message}";
        }
    }

    private void RegisterProjectWindow()
    {
        var window = WinRT.Interop.WindowNative.GetWindowHandle(this);
        if (projectWindowProperty != null)
            RemoveProp(window, projectWindowProperty);
        projectWindowProperty = "Kantan.Deskpet.Studio.Project." + Convert.ToHexString(
            SHA256.HashData(Encoding.UTF8.GetBytes(projectPath!.ToUpperInvariant())));
        SetProp(window, projectWindowProperty, new IntPtr(1));
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern bool SetProp(IntPtr window, string name, IntPtr value);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr RemoveProp(IntPtr window, string name);

    private async Task ShowDrawingFrame()
    {
        if (drawingEdit == null || drawing == null || DrawingAction is not string clip)
            return;
        var revision = ++previewRevision;
        try
        {
            var count = drawing.FrameClips[clip].Frames.Count;
            drawingFrame.Header = $"{AppLanguage.Get("Frame")} {DrawingFrame + 1} / {count}";
            using var stream = new InMemoryRandomAccessStream();
            using var writer = new DataWriter(stream);
            writer.WriteBytes(drawingEdit.Image(clip, DrawingFrame));
            await writer.StoreAsync();
            writer.DetachStream();
            stream.Seek(0);
            var image = new BitmapImage();
            await image.SetSourceAsync(stream);
            if (revision == previewRevision && !closing)
                preview.Source = image;
        }
        catch (Exception error) when (PetDocument.IsOpenError(error) || error is System.Runtime.InteropServices.COMException)
        {
            if (revision == previewRevision && !closing)
                status.Text = $"{AppLanguage.Get("Error")}: {error.Message}";
        }
    }

    private static string LayerName(string name) => name == "Base" ? AppLanguage.Get(name) : name;

    private void SelectComponent()
    {
        if (edit == null || SelectedPart is not string name)
            return;
        var part = edit.Rig.Components.Single(component => component.Name == name);
        // List the top layer first, but pass its original file index to Paint.
        var choices = part.Layers.Select((layer, index) => new ComboBoxItem
        {
            Content = layer.Visible ? LayerName(layer.Name) : string.Format(AppLanguage.Get("{0} (hidden)"), LayerName(layer.Name)),
            Tag = index
        }).Reverse().ToArray();
        paintLayers.ItemsSource = choices;
        paintLayers.SelectedIndex = Math.Max(0, Array.FindIndex(choices, item => part.Layers[(int)item.Tag].Visible));
        SyncSize();
        SyncAngles();
    }

    private void SyncSize()
    {
        if (edit == null || SelectedPart is not string name) return;
        var part = edit.Rig.Component(name);
        syncingScale = true;
        scale.Value = Math.Round(part.Scale * 100);
        syncingScale = false;
        PropertySlider.SetCaption(scale, AppLanguage.Get(part.Geometry.Bend > 0 ? "Length" : "Scale"), "%");
        ToolTipService.SetToolTip(scale, AppLanguage.Get(name == "Hair"
            ? "Hair scale is relative to Head." : "Stretch artwork without changing its canvas."));
        moveJoints.Visibility = name == "Body" ? Visibility.Visible : Visibility.Collapsed;
        resize.Content = new TextBlock
        {
            Text = $"{AppLanguage.Get("Resize canvas…")}  {part.Geometry.Width} × {part.Geometry.Height}",
            TextWrapping = TextWrapping.Wrap
        };
    }

    private void ChangeScale()
    {
        if (syncingScale || edit == null || SelectedPart is not string name) return;
        var target = scaleDrag ? edit.PreviewCopy() : edit;
        target.SetScale(name, scale.Value / 100, name == "Body" && moveJoints.IsChecked == true);
        rigPreview.Session = target;
        PropertySlider.SetCaption(scale, AppLanguage.Get(target.Rig.Component(name).Geometry.Bend > 0 ? "Length" : "Scale"), "%");
        rigPreview.View.Invalidate();
        if (!scaleDrag) UpdateEditingButtons();
    }

    private void FinishScale()
    {
        if (!scaleDrag) return;
        scaleDrag = false;
        if (rigPreview.Session != edit) ChangeScale();
    }

    private async Task ResizeCanvas()
    {
        if (choosing || painter != null || edit == null || SelectedPart is not string name) return;
        choosing = true;
        layerScroll.IsEnabled = false;
        try
        {
            if (await CanvasSizing.Show(edit, name, pose, ((FrameworkElement)Content).XamlRoot, moveJoints.IsChecked == true))
            {
                UpdateEditingButtons();
                await rigPreview.Reload();
            }
        }
        catch (Exception ex) { status.Text = $"{AppLanguage.Get("Error")}: {ex.Message}"; }
        finally { choosing = false; layerScroll.IsEnabled = true; }
    }

    private void SelectClip()
    {
        if (edit == null || SelectedAction is not string name)
            return;
        syncingPose = true;
        frame.Maximum = edit.Rig.FrameCount(name) - 1;
        frame.Value = 0;
        syncingPose = false;
        LoadPose();
    }

    private void LoadPose()
    {
        if (edit == null || SelectedAction is not string name)
            return;
        pose = new(edit.Rig.PoseAt(name, frame.Value));
        rigPreview.Pose = pose;
        SyncAngles();
    }

    private void SyncAngles()
    {
        rigPreview.Selected = SelectedPart;
        syncingPose = true;
        var angles = default(JointAngles);
        var limb = rigPreview.Selected != null && pose.TryGetValue(rigPreview.Selected, out angles);
        swing.IsEnabled = bend.IsEnabled = limb && painter == null;
        swing.Value = limb ? angles.Swing : 0;
        bend.Value = limb ? angles.Bend : 0;
        syncingPose = false;
        RefreshKeyStatus();
    }

    private void PreviewAngles()
    {
        if (syncingPose || rigPreview.Selected is not string limb ||
            !double.IsFinite(swing.Value) || !double.IsFinite(bend.Value) || !pose.ContainsKey(limb))
            return;
        pose[limb] = new JointAngles(Math.Clamp(swing.Value, -150, 150), Math.Clamp(bend.Value, -150, 150));
        RefreshKeyStatus();
    }

    private void StoreKey()
    {
        if (edit == null || SelectedAction is not string name || painter != null || pose.Count == 0)
            return;
        edit.SetKey(name, (int)frame.Value, pose);
        UpdateEditingButtons();
        RefreshKeyStatus();
    }

    private void RefreshKeyStatus()
    {
        PropertySlider.SetCaption(swing, AppLanguage.Get("Upper angle"));
        PropertySlider.SetCaption(bend, AppLanguage.Get("Lower angle"));
        if (edit != null && SelectedAction is string name)
        {
            frame.Header = $"{AppLanguage.Get("Frame")} {(int)frame.Value + 1} / {edit.Rig.FrameCount(name)}";
            var key = edit.Rig.GetKey(name, (int)frame.Value);
            var matches = key != null && key.All(joint => pose.TryGetValue(joint.Key, out var current) && current == joint.Value);
            keyStatus.Text = AppLanguage.Get(matches ? "Keyframe" : key != null ? "Modified pose" : "Between keys");
            setKey.IsEnabled = painter == null && pose.Count > 0 && !matches;
        }
        rigPreview.View.Invalidate();
    }

    private void OpenPaint()
    {
        if (choosing)
            return;
        if (painter == null)
        {
            var layer = (paintLayers.SelectedItem as ComboBoxItem)?.Tag as int?;
            if (edit != null && (SelectedPart is not string || layer == null))
                return;
            if (edit == null && (drawingEdit == null || DrawingAction == null))
                return;
            try
            {
                painter = new PaintWindow(edit, SelectedPart ?? "", layer ?? 0, pose,
                    frames: drawingEdit, action: DrawingAction ?? "", frame: DrawingFrame);
            }
            catch (Exception error)
            {
                status.Text = $"{AppLanguage.Get("Error")}: {error.Message}";
                return;
            }
            UpdateEditingButtons();
            painter.Closed += async (_, _) =>
            {
                var index = painter?.ActiveLayer;
                painter = null;
                if (closing)
                    return;
                if (edit != null && index.HasValue) {
                    SelectComponent();
                    paintLayers.SelectedIndex = Math.Max(0, paintLayers.Items.Count - 1 - index.Value);
                }
                UpdateEditingButtons();
                await ShowDrawingFrame();
                await rigPreview.Reload();
            };
        }
        painter.Activate();
    }

    private void UpdateEditingButtons()
    {
        paint.IsEnabled = edit != null || drawingEdit != null;
        save.IsEnabled = (edit != null || drawingEdit != null) && painter == null;
        undo.IsEnabled = (edit?.CanUndo == true || drawingEdit?.CanUndo == true) && painter == null;
        redo.IsEnabled = (edit?.CanRedo == true || drawingEdit?.CanRedo == true) && painter == null;
        components.IsEnabled = paintLayers.IsEnabled = painter == null;
        resize.IsEnabled = scale.IsEnabled = moveJoints.IsEnabled = painter == null;
        SyncSize();
        action.IsEnabled = frame.IsEnabled = painter == null;
        frameActions.IsEnabled = drawingFrame.IsEnabled = painter == null;
        run.IsEnabled = projectPath != null && painter == null;
        behaviours.IsEnabled = edit != null && painter == null;
        SyncAngles();
        var name = projectPath == null ? "" : $" · {Path.GetFileNameWithoutExtension(projectPath)}";
        Title = $"{AppLanguage.ProductName} {AppLanguage.Get("Studio")}{name}{(IsDirty ? " *" : "")}";
    }

    private async Task ChangeHistory(bool redoEdit)
    {
        if (painter != null)
            return;
        if (drawingEdit != null)
        {
            if (redoEdit) drawingEdit.Redo();
            else drawingEdit.Undo();
            UpdateEditingButtons();
            await ShowDrawingFrame();
            return;
        }
        if (edit == null)
            return;
        if (redoEdit)
            edit.Redo();
        else
            edit.Undo();
        UpdateEditingButtons();
        LoadPose();
        await rigPreview.Reload();
    }

    private async Task SaveCopy()
    {
        if ((edit == null && drawingEdit == null) || painter != null || choosing)
            return;
        choosing = true;
        try
        {
            var picker = new FileSavePicker(AppWindow.Id)
            {
                SuggestedFileName = string.Format(AppLanguage.Get("{0} edited"), Path.GetFileNameWithoutExtension(projectPath)),
                SuggestedFolder = Path.GetDirectoryName(projectPath) ?? "",
                DefaultFileExtension = ".deskpet"
            };
            picker.FileTypeChoices.Add(AppLanguage.Get("Deskpet project"), [".deskpet"]);
            var file = await picker.PickSaveFileAsync();
            if (file == null)
                return;
            if (drawingEdit != null)
                drawingEdit.SaveCopy(file.Path);
            else
                edit!.SaveCopy(file.Path);
            status.Text = string.Format(AppLanguage.Get("Saved {0}"), Path.GetFileName(file.Path));
            UpdateEditingButtons();
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or System.Runtime.InteropServices.COMException)
        {
            status.Text = $"{AppLanguage.Get("Error")}: {error.Message}";
        }
        finally
        {
            choosing = false;
        }
    }

    private async Task<bool> ConfirmDiscard()
    {
        if (!IsDirty)
            return true;
        if (choosing)
            return false;
        choosing = true;
        try
        {
            var dialog = new ContentDialog
            {
                Title = AppLanguage.Get("Discard unsaved edits?"),
                PrimaryButtonText = AppLanguage.Get("Discard"),
                CloseButtonText = AppLanguage.Get("Keep editing"),
                XamlRoot = ((FrameworkElement)Content).XamlRoot
            };
            return await dialog.ShowAsync() == ContentDialogResult.Primary;
        }
        finally
        {
            choosing = false;
        }
    }

    private void ToggleDock()
    {
        if (floating != null)
        {
            floating.Close();
            return;
        }
        dock.Child = null;
        workspace.ColumnDefinitions[0].Width = new GridLength(0);
        layerScroll.RequestedTheme = ElementTheme.Dark;
        layerScroll.Background = Brush(0x292e33);
        var panel = new Window { Title = AppLanguage.Get("Deskpet Layers"), Content = layerScroll };
        panel.AppWindow.Resize(new Windows.Graphics.SizeInt32(300, 410));
        floating = panel;
        pin.IsEnabled = false;
        floatButton.Content = AppLanguage.Get("Redock layers");
        panel.Closed += (_, _) =>
        {
            panel.Content = null;
            floating = null;
            if (closing)
                return;
            dock.Child = layerScroll;
            workspace.ColumnDefinitions[0].Width = new GridLength(workspace.ActualWidth < 760 ? 170 : 230);
            floatButton.Content = AppLanguage.Get("Float layers");
            pin.IsEnabled = true;
        };
        panel.Activate();
    }

    private sealed record ClipChoice(string Label, string? Clip);

    private async Task EditBehaviour()
    {
        if (edit == null || painter != null || choosing)
            return;
        choosing = true;
        try
        {
            var session = edit;
            var trigger = new ComboBox
            {
                Header = AppLanguage.Get("When"), ItemsSource = BehaviourRules.Triggers.Select(rule => AppLanguage.Get(rule.Label)).ToArray(),
                HorizontalAlignment = HorizontalAlignment.Stretch
            };
            var clip = new ComboBox
            {
                Header = AppLanguage.Get("Play clip"),
                HorizontalAlignment = HorizontalAlignment.Stretch
            };
            List<ClipChoice> options = [];
            trigger.SelectionChanged += (_, _) =>
            {
                if (trigger.SelectedIndex < 0)
                    return;
                var selected = BehaviourRules.Triggers[trigger.SelectedIndex];
                options = session.Rig.Actions.Select(name => new ClipChoice(AppLanguage.ActionName(name), name)).ToList();
                if (selected.Optional)
                    options.Insert(0, new ClipChoice(AppLanguage.Get("Use awake clip"), null));
                clip.ItemsSource = options.Select(option => option.Label).ToArray();
                clip.SelectedIndex = options.FindIndex(option => option.Clip == session.Behaviours[selected.Key]);
            };
            trigger.SelectedIndex = 0;
            var fields = new StackPanel { Spacing = 12 };
            fields.Children.Add(trigger);
            fields.Children.Add(clip);
            var dialog = new ContentDialog
            {
                Title = AppLanguage.Get("Behaviours"), Content = fields, PrimaryButtonText = AppLanguage.Get("Assign"),
                SecondaryButtonText = AppLanguage.Get("Preview clip"), CloseButtonText = AppLanguage.Get("Cancel"),
                XamlRoot = ((FrameworkElement)Content).XamlRoot
            };
            var result = await dialog.ShowAsync();
            if (trigger.SelectedIndex < 0 || clip.SelectedIndex < 0)
                return;
            var rule = BehaviourRules.Triggers[trigger.SelectedIndex];
            var choice = options[clip.SelectedIndex];
            if (result == ContentDialogResult.Primary)
            {
                session.AssignBehaviour(rule.Key, choice.Clip);
                status.Text = $"{AppLanguage.Get(rule.Label)} → {choice.Label}";
                UpdateEditingButtons();
            }
            else if (result == ContentDialogResult.Secondary)
            {
                RunPet(choice.Clip ?? BehaviourRules.Resolve(session.Behaviours, "Idle"));
            }
        }
        finally { choosing = false; }
    }

    private void RunPet(string? previewClip = null)
    {
        if (projectPath == null || painter != null)
            return;
        var exe = Path.Combine(AppContext.BaseDirectory, "player", "Deskpet.Player.exe");
        if (!File.Exists(exe))
            exe = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "player", "Deskpet.Player.exe"));
        string? snapshot = null;
        try
        {
            var launch = new ProcessStartInfo(exe);
            snapshot = edit?.WritePreview() ?? drawingEdit?.WritePreview();
            launch.ArgumentList.Add(snapshot ?? projectPath);
            launch.ArgumentList.Add("--identity");
            launch.ArgumentList.Add(projectPath);
            if (snapshot != null)
                launch.ArgumentList.Add("--temporary");
            if (previewClip != null)
            {
                launch.ArgumentList.Add("--clip");
                launch.ArgumentList.Add(previewClip);
            }
            Process.Start(launch)?.Dispose();
        }
        catch (Exception error) when (error is System.ComponentModel.Win32Exception or IOException or UnauthorizedAccessException)
        {
            if (snapshot != null)
                PreviewFiles.Release(snapshot);
            status.Text = $"{AppLanguage.Get("Error")}: {error.Message}";
        }
    }
}
