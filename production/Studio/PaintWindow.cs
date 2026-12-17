using System.Numerics;
using Deskpet.Core;
using Microsoft.Graphics.Canvas;
using Microsoft.Graphics.Canvas.UI.Xaml;
using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Controls.Primitives;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Media.Imaging;
using Microsoft.Windows.Storage.Pickers;
using Windows.System;
using Windows.UI;
using Windows.Foundation;
using Windows.Storage.Streams;

namespace Deskpet.Studio;

internal sealed partial class PaintWindow : Window
{
    private readonly CanvasControl canvas = new() { IsHitTestVisible = false };
    private readonly Grid inputSurface = new()
    {
        IsTabStop = true, Width = 480, Height = 480, Background = new SolidColorBrush(Colors.Transparent),
        HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center
    };
    private readonly Grid viewport = new();
    private CanvasRenderTarget? artwork;
    private PaintPixels? pixels;
    private readonly HandDrawnEditSession? frames;
    private readonly string action;
    private readonly int frame;
    private PaintTool tool;
    private Color colour = Color.FromArgb(255, 40, 41, 46);
    private readonly Dictionary<PaintTool, ToggleButton> tools = [];
    private readonly Slider size = new() { Minimum = 1, Maximum = 64, Value = 4, StepFrequency = 1 };
    private readonly Slider hardness = new() { Maximum = 100, Value = 85, StepFrequency = 1 };
    private readonly ColorPicker picker = new() { IsAlphaEnabled = true, IsHexInputVisible = true };
    private readonly Button colourButton = new() { HorizontalAlignment = HorizontalAlignment.Stretch };
    private readonly TextBlock toolsTitle = new(), paletteTitle = new(), sizeValue = new(), hardnessValue = new();
    private readonly SkeletalEditSession? session;
    private readonly string component;
    private int layer;
    public int ActiveLayer => layer;
    private float width = 480;
    private float height = 480;
    private float zoom = 1;
    private uint? pointer;
    private Vector2 previous;
    private PaintTool strokeTool;
    private float previousDiameter;
    private readonly Button undoButton = new() { Content = AppLanguage.Get("Undo stroke"), IsEnabled = false };
    private readonly Button redoButton = new() { Content = AppLanguage.Get("Redo stroke"), IsEnabled = false };
    private readonly Button resize = new(), import = new();
    private readonly TextBlock status = new();
    private bool busy;
    public bool IsBusy => busy || pointer != null || floating != null;

    public void RefreshLanguage()
    {
        Title = $"{AppLanguage.ProductName} {AppLanguage.Get("Paint window")}";
        if (session != null)
        {
            var name = session.Rig.Components.Single(part => part.Name == component).Layers[layer].Name;
            Title += $" — {AppLanguage.Get(component)} / {(name == "Base" ? AppLanguage.Get(name) : name)}";
        }
        if (frames != null)
            Title += $" — {AppLanguage.ActionName(action)} / {frame + 1}";
        toolsTitle.Text = AppLanguage.Get("Paint tools");
        paletteTitle.Text = AppLanguage.Get("Colour palette");
        foreach (var (mode, button) in tools)
        {
            string name = AppLanguage.Get(mode.ToString());
            AutomationProperties.SetName(button, name);
            ToolTipService.SetToolTip(button, $"{name} ({button.Tag})");
        }
        UpdateLabels();
        undoButton.Content = AppLanguage.Get("Undo");
        redoButton.Content = AppLanguage.Get("Redo");
        RefreshArtTools();
        resize.Content = AppLanguage.Get("Resize canvas…");
        ToolTipService.SetToolTip(undoButton, AppLanguage.Get(session == null ? "Undo the last stroke." : "Undo the last edit."));
        ToolTipService.SetToolTip(redoButton, AppLanguage.Get("Redo the last edit."));
    }

    public PaintWindow(SkeletalEditSession? session = null, string component = "", int layer = 0,
                       IReadOnlyDictionary<string, JointAngles>? pose = null,
                       HandDrawnEditSession? frames = null, string action = "", int frame = 0)
    {
        this.session = session;
        this.component = component;
        this.layer = layer;
        this.frames = frames;
        this.action = action;
        this.frame = frame;
        AppWindow.Resize(new Windows.Graphics.SizeInt32(820, 625));
        var layout = new Grid
        {
            Background = Brush(0x23, 0x27, 0x2c), RequestedTheme = ElementTheme.Dark,
            ColumnSpacing = 4, RowSpacing = 4
        };
        layout.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(212) });
        layout.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        layout.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        layout.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

        var sidebar = new StackPanel { Padding = new Thickness(10), Spacing = 5, Background = Brush(0x29, 0x2e, 0x33) };
        sidebar.Children.Add(toolsTitle);
        var toolbar = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 3 };
        AddTool(toolbar, layout, PaintTool.Brush, VirtualKey.B, "B", "brush");
        AddTool(toolbar, layout, PaintTool.Pencil, VirtualKey.P, "P", "pencil");
        AddTool(toolbar, layout, PaintTool.Eraser, VirtualKey.E, "E", "eraser");
        AddTool(toolbar, layout, PaintTool.Fill, VirtualKey.G, "G", "paint-bucket");
        AddTool(toolbar, layout, PaintTool.Eyedropper, VirtualKey.I, "I", "pipette");
        sidebar.Children.Add(toolbar);
        BuildArtTools(sidebar, layout);
        sidebar.Children.Add(sizeValue);
        sidebar.Children.Add(size);
        sidebar.Children.Add(hardnessValue);
        sidebar.Children.Add(hardness);
        size.ValueChanged += (_, _) => UpdateLabels();
        hardness.ValueChanged += (_, _) => UpdateLabels();
        var history = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 4 };
        history.Children.Add(undoButton);
        history.Children.Add(redoButton);
        sidebar.Children.Add(history);

        import.Click += async (_, _) => await ImportArt();
        AddShortcut(layout, VirtualKey.I, VirtualKeyModifiers.Control, () => _ = ImportArt());
        if (session != null)
        {
            sidebar.Children.Add(resize);
            resize.Click += async (_, _) =>
            {
                if (IsBusy) return;
                busy = true;
                UpdateHistoryButtons();
                try
                {
                    if (await CanvasSizing.Show(session, component, pose ?? session.Rig.RestPose, layout.XamlRoot))
                    {
                        await LoadArtwork();
                        canvas.Invalidate();
                    }
                }
                catch (Exception ex) { status.Text = $"{AppLanguage.Get("Error")}: {ex.Message}"; }
                finally { busy = false; UpdateHistoryButtons(); }
            };
        }
        sidebar.Children.Add(paletteTitle);
        colourButton.Flyout = new Flyout { Content = picker };
        picker.Color = colour;
        picker.ColorChanged += (_, args) => SetColour(args.NewColor);
        sidebar.Children.Add(colourButton);
        var palette = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 4 };
        foreach (var value in new[] { 0x28292e, 0xfff8e8, 0xedba93, 0xdc8492, 0x9db8dc, 0x81bba7 })
        {
            var swatch = Color.FromArgb(255, (byte)(value >> 16), (byte)(value >> 8), (byte)value);
            var button = new Button { Width = 26, Height = 26, Padding = new Thickness(0),
                Background = new SolidColorBrush(swatch) };
            string hex = $"#{value:x6}";
            AutomationProperties.SetName(button, hex);
            ToolTipService.SetToolTip(button, hex);
            button.Click += (_, _) => { picker.Color = swatch; SetColour(swatch); };
            palette.Children.Add(button);
        }
        sidebar.Children.Add(palette);
        layout.Children.Add(new ScrollViewer { Content = sidebar, HorizontalScrollMode = ScrollMode.Disabled });
        inputSurface.Children.Add(canvas);
        viewport.Children.Add(inputSurface);
        viewport.Background = Brush(0x20, 0x25, 0x29);
        Grid.SetColumn(viewport, 1);
        layout.Children.Add(viewport);
        Grid.SetRow(status, 1);
        Grid.SetColumnSpan(status, 2);
        status.Margin = new Thickness(8, 3, 8, 5);
        layout.Children.Add(status);
        AddShortcut(layout, VirtualKey.Z, VirtualKeyModifiers.Control, () => _ = ChangeHistory(false));
        AddShortcut(layout, VirtualKey.Y, VirtualKeyModifiers.Control, () => _ = ChangeHistory(true));
        AddShortcut(layout, VirtualKey.Z, VirtualKeyModifiers.Control | VirtualKeyModifiers.Shift, () => _ = ChangeHistory(true));
        SelectTool(PaintTool.Brush);
        SetColour(colour);
        RefreshLanguage();
        Content = layout;
        viewport.SizeChanged += (_, _) => FitCanvas();
        canvas.CreateResources += (_, args) => args.TrackAsyncAction(LoadArtwork().AsAsyncAction());
        canvas.Draw += (_, args) =>
        {
            args.DrawingSession.Clear(Color.FromArgb(255, 229, 232, 232));
            const int tile = 16;
            var checker = Color.FromArgb(255, 196, 204, 204);
            for (int y = 0; y < inputSurface.Height; y += tile)
            for (int x = (y / tile % 2) * tile; x < inputSurface.Width; x += 2 * tile)
                args.DrawingSession.FillRectangle(x, y, tile, tile, checker);
            if (artwork != null)
                args.DrawingSession.DrawImage(artwork,
                    new Rect(0, 0, inputSurface.Width, inputSurface.Height),
                    new Rect(0, 0, width, height), 1, CanvasImageInterpolation.NearestNeighbor);
            DrawOverlay(args.DrawingSession);
        };
        inputSurface.PointerPressed += OnPress;
        inputSurface.PointerMoved += OnMove;
        inputSurface.PointerReleased += (_, e) => OnRelease(e, released: true);
        inputSurface.PointerCaptureLost += (_, e) => OnRelease(e, released: false);
        inputSurface.PointerCanceled += (_, e) => OnRelease(e, released: false);
        undoButton.Click += async (_, _) => await ChangeHistory(redo: false);
        redoButton.Click += async (_, _) => await ChangeHistory(redo: true);
        AppWindow.Closing += (_, args) => {
            args.Cancel = IsBusy;
            if (!busy && pointer == null && floating != null)
                status.Text = T("Apply the transform before continuing.");
        };
        Closed += (_, _) =>
        {
            ants.Stop();
            ReleaseTargets();
            canvas.RemoveFromVisualTree();
        };
    }

    private static SolidColorBrush Brush(byte r, byte g, byte b) => new(Color.FromArgb(255, r, g, b));

    private static void AddShortcut(UIElement element, VirtualKey key, VirtualKeyModifiers modifiers, Action invoke)
    {
        var shortcut = new KeyboardAccelerator { Key = key, Modifiers = modifiers };
        shortcut.Invoked += (_, args) => {
            if (element.XamlRoot == null || FocusManager.GetFocusedElement(element.XamlRoot) is TextBox) return;
            invoke(); args.Handled = true;
        };
        element.KeyboardAccelerators.Add(shortcut);
    }

    private void AddTool(Panel toolbar, UIElement layout, PaintTool mode, VirtualKey key, string label, string icon)
    {
        var button = new ToggleButton { Content = label, Tag = label, Width = 34, Height = 34, Padding = new Thickness(4) };
        LoadIcon(button, icon);
        tools.Add(mode, button);
        button.Click += (_, _) => SelectTool(mode);
        AddShortcut(layout, key, VirtualKeyModifiers.None, () => SelectTool(mode));
        toolbar.Children.Add(button);
    }

    private static void LoadIcon(ContentControl button, string icon)
    {
        button.Loaded += async (_, _) =>
        {
            try
            {
                var path = Path.Combine(AppContext.BaseDirectory, "icons", icon + ".svg");
                var svg = (await File.ReadAllTextAsync(path)).Replace("currentColor", "#e4e8e8");
                using var stream = await OpenPng(System.Text.Encoding.UTF8.GetBytes(svg));
                var source = new SvgImageSource();
                if (await source.SetSourceAsync(stream) == SvgImageSourceLoadStatus.Success)
                    button.Content = new Image { Source = source, Width = 17, Height = 17 };
            }
            catch (Exception error) when (error is IOException or System.Runtime.InteropServices.COMException)
            {
                // The labelled shortcut remains available if the icon cannot load.
            }
        };
    }

    private void SelectTool(PaintTool mode)
    {
        if (!IsBusy) tool = mode;
        ShowContext();
        foreach (var (choice, button) in tools)
            button.IsChecked = choice == tool;
        size.IsEnabled = tool is PaintTool.Brush or PaintTool.Pencil or PaintTool.Eraser;
        hardness.IsEnabled = tool is PaintTool.Brush or PaintTool.Eraser;
    }

    private void UpdateLabels()
    {
        sizeValue.Text = $"{AppLanguage.Get("Size")}   {size.Value:0} px";
        hardnessValue.Text = $"{AppLanguage.Get("Hardness")}   {hardness.Value:0}%";
        AutomationProperties.SetName(size, AppLanguage.Get("Size"));
        AutomationProperties.SetName(hardness, AppLanguage.Get("Hardness"));
    }

    private void SetColour(Color value)
    {
        colour = value;
        colourButton.Background = new SolidColorBrush(value);
        colourButton.Foreground = new SolidColorBrush(value.R * 0.299 + value.G * 0.587 + value.B * 0.114 > 140
            ? Colors.Black : Colors.White);
        colourButton.Content = $"#{value.R:X2}{value.G:X2}{value.B:X2}";
        AutomationProperties.SetName(colourButton, AppLanguage.Get("Colour palette"));
    }

    public static async Task<InMemoryRandomAccessStream> OpenPng(byte[] png)
    {
        var stream = new InMemoryRandomAccessStream();
        try
        {
            using var writer = new DataWriter(stream);
            writer.WriteBytes(png);
            await writer.StoreAsync();
            writer.DetachStream();
            stream.Seek(0);
            return stream;
        }
        catch
        {
            stream.Dispose();
            throw;
        }
    }

    private async Task LoadArtwork()
    {
        busy = true;
        UpdateHistoryButtons();
        try
        {
            ReleaseTargets();
            if (session != null) layer = Math.Min(layer, session.Rig.Component(component).Layers.Count - 1);
            RefreshLanguage();
            var png = session?.Image(component, layer) ?? frames?.Image(action, frame);
            using var stream = png == null ? null : await OpenPng(png);
            using var source = stream == null ? null : await CanvasBitmap.LoadAsync(canvas, stream, 96);
            width = source?.SizeInPixels.Width ?? 480;
            height = source?.SizeInPixels.Height ?? 480;
            FitCanvas();
            artwork = new CanvasRenderTarget(canvas, width, height, 96);
            using (var drawing = artwork.CreateDrawingSession())
            {
                drawing.Clear(Colors.Transparent);
                if (source != null)
                    drawing.DrawImage(source);
            }
            pixels = new PaintPixels(artwork.GetPixelBytes(), (int)width, (int)height);
            status.Text = string.Format(AppLanguage.Get("{0} × {1} px"), width.ToString("0"), height.ToString("0"));
        }
        catch (Exception error) when (error is IOException or System.Runtime.InteropServices.COMException)
        {
            status.Text = $"{AppLanguage.Get("Error")}: {error.Message}";
        }
        finally
        {
            busy = false;
            UpdateHistoryButtons();
        }
    }

    private void FitCanvas()
    {
        var availableWidth = viewport.ActualWidth > 0 ? viewport.ActualWidth : 480;
        var availableHeight = viewport.ActualHeight > 0 ? viewport.ActualHeight : 480;
        zoom = (float)Math.Min(availableWidth / width, availableHeight / height);
        inputSurface.Width = width * zoom;
        inputSurface.Height = height * zoom;
        canvas.Invalidate();
    }

    private async Task ChangeHistory(bool redo)
    {
        if (!redo && !busy && pointer == null && floating != null)
        {
            CancelArt();
            return;
        }
        if (IsBusy || !(redo ? redoButton.IsEnabled : undoButton.IsEnabled))
            return;
        if (redo)
        {
            session?.Redo();
            frames?.Redo();
        }
        else
        {
            session?.Undo();
            frames?.Undo();
        }
        await LoadArtwork();
        canvas.Invalidate();
    }

    private void UpdateHistoryButtons()
    {
        undoButton.IsEnabled = !IsBusy && (session?.CanUndo ?? frames?.CanUndo ?? false);
        redoButton.IsEnabled = !IsBusy && (session?.CanRedo ?? frames?.CanRedo ?? false);
        export.IsEnabled = resize.IsEnabled = import.IsEnabled = !IsBusy;
        transform.IsEnabled = !IsBusy;
    }

    private async void OnPress(object sender, PointerRoutedEventArgs args)
    {
        var point = args.GetCurrentPoint(inputSurface);
        var penContact = args.Pointer.PointerDeviceType == Microsoft.UI.Input.PointerDeviceType.Pen
                         && point.IsInContact;
        if (pixels == null || busy || pointer != null || !(point.Properties.IsLeftButtonPressed || penContact))
            return;
        inputSurface.Focus(FocusState.Programmatic);
        previous = ToVector(point.Position);
        int x = (int)MathF.Floor(previous.X), y = (int)MathF.Floor(previous.Y);
        if (!pixels.Contains(x, y))
            return;
        args.Handled = true;
        if (BeginGesture(args)) return;
        if (tool == PaintTool.Eyedropper)
        {
            picker.Color = pixels.Sample(x, y);
            SetColour(picker.Color);
            return;
        }
        if (tool == PaintTool.Fill)
        {
            pixels.Fill(x, y, colour);
            if (UploadChanges()) await CommitArtwork();
            return;
        }
        if (!inputSurface.CapturePointer(args.Pointer))
            return;
        pointer = point.PointerId;
        strokeTool = PenTip.Tool(tool, penContact && (point.Properties.IsEraser || point.Properties.IsInverted));
        previousDiameter = 0;
        UpdateHistoryButtons();
        DrawSamples([point]);
    }

    private void OnMove(object sender, PointerRoutedEventArgs args)
    {
        if (pointer != args.Pointer.PointerId)
            return;
        if (UpdateGesture(args)) return;
        var samples = args.GetIntermediatePoints(inputSurface);
        DrawSamples(samples.Reverse());
        args.Handled = true;
    }

    private void DrawSamples(IEnumerable<Microsoft.UI.Input.PointerPoint> points)
    {
        if (pixels == null) return;
        float baseSize = (float)size.Value;
        float edge = (float)hardness.Value / 100;
        foreach (var point in points)
        {
            bool pen = point.PointerDeviceType == Microsoft.UI.Input.PointerDeviceType.Pen;
            if (pen && !point.IsInContact) continue;
            var next = Vector2.Clamp(ToVector(point.Position), new Vector2(-64), new Vector2(width + 64, height + 64));
            float diameter = pen ? PenTip.Diameter(baseSize, strokeTool, point.Properties.Pressure) : baseSize;
            if (pen && next == previous && diameter == previousDiameter) continue;
            float start = previousDiameter == 0 ? diameter : previousDiameter;
            pixels.Stroke(previous, next, start, diameter, edge, strokeTool, colour);
            previous = next;
            previousDiameter = diameter;
        }
        UploadChanges();
    }

    private bool UploadChanges()
    {
        if (artwork == null || pixels?.TakeChanges() is not { } region) return false;
        artwork.SetPixelBytes(region.Pixels, region.Left, region.Top, region.Width, region.Height);
        canvas.Invalidate();
        return true;
    }

    private async void OnRelease(PointerRoutedEventArgs args, bool released)
    {
        if (pointer != args.Pointer.PointerId)
            return;
        // Pen-up often reports zero pressure. Preserve the last contact width and
        // finish at the release coordinate, but never paint a lost capture as a tip.
        if (released)
        {
            if (!UpdateGesture(args) && args.Pointer.PointerDeviceType == Microsoft.UI.Input.PointerDeviceType.Pen && pixels != null)
            {
                DrawSamples(args.GetIntermediatePoints(inputSurface).Reverse());
                var end = Vector2.Clamp(ToVector(args.GetCurrentPoint(inputSurface).Position),
                                        new Vector2(-64), new Vector2(width + 64, height + 64));
                if (end != previous)
                {
                    pixels.Stroke(previous, end, previousDiameter, previousDiameter,
                                  (float)hardness.Value / 100, strokeTool, colour);
                    UploadChanges();
                }
            }
        }
        pointer = null;
        inputSurface.ReleasePointerCapture(args.Pointer);
        if (await EndGesture()) return;
        await CommitArtwork();
    }

    private async Task ImportArt()
    {
        if (IsBusy || artwork == null) return;
        busy = true;
        UpdateHistoryButtons();
        try
        {
            var filePicker = new FileOpenPicker(AppWindow.Id);
            foreach (var extension in new[] { ".png", ".jpg", ".jpeg", ".webp", ".bmp" })
                filePicker.FileTypeFilter.Add(extension);
            var file = await filePicker.PickSingleFileAsync();
            if (file == null) return;
            using var source = await CanvasBitmap.LoadAsync(canvas, file.Path, 96);
            PlaceImage(source);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or System.Runtime.InteropServices.COMException)
        {
            status.Text = $"{AppLanguage.Get("Error")}: {error.Message}";
        }
        finally
        {
            busy = false;
            UpdateHistoryButtons();
        }
    }

    private async Task CommitArtwork()
    {
        if (artwork == null || (session == null && frames == null)) return;
        busy = true;
        UpdateHistoryButtons();
        try
        {
            var bytes = await Encode(artwork);
            session?.ReplaceImage(component, layer, bytes);
            frames?.ReplaceImage(action, frame, bytes);
        }
        catch (Exception error) when (error is IOException or System.Runtime.InteropServices.COMException)
        {
            await LoadArtwork();
            canvas.Invalidate();
            status.Text = $"{AppLanguage.Get("Error")}: {error.Message}";
        }
        finally
        {
            busy = false;
            UpdateHistoryButtons();
        }
    }

    private Vector2 ToVector(Point p) => new((float)p.X / zoom, (float)p.Y / zoom);

    private void ReleaseTargets()
    {
        CancelArt();
        SetMask(null);
        artwork?.Dispose();
        artwork = null;
        pixels = null;
        pointer = null;
    }
}
