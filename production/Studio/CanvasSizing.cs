using Deskpet.Core;
using Microsoft.Graphics.Canvas;
using Microsoft.Graphics.Canvas.Geometry;
using Microsoft.Graphics.Canvas.UI.Xaml;
using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Controls.Primitives;
using Windows.Foundation;
using CanvasGeometry = Deskpet.Core.CanvasGeometry;

namespace Deskpet.Studio;

internal sealed class CanvasSizing
{
    private readonly SkeletalEditSession session;
    private readonly RigComponent part;
    private readonly CanvasGeometry original;
    private readonly List<CanvasPixels> pixels = [];
    private readonly List<CanvasBitmap> artwork = [];
    private readonly CanvasControl flat = new() { Height = 160 };
    private readonly RigPreview preview = new();
    private readonly Slider width = PropertySlider.Create(1, 512);
    private readonly Slider height = PropertySlider.Create(1, 512);
    private readonly Slider bend = PropertySlider.Create(1, 512, step: .5);
    private readonly CheckBox move = new() { Content = AppLanguage.Get("Move joints with body") };
    private readonly ToggleButton pose = new() { Content = AppLanguage.Get("Pose") };
    private readonly TextBlock notice = new() { TextWrapping = TextWrapping.Wrap };
    private readonly ContentDialog dialog = new()
    {
        PrimaryButtonText = AppLanguage.Get("Apply"), CloseButtonText = AppLanguage.Get("Cancel"),
        DefaultButton = ContentDialogButton.Primary, IsPrimaryButtonEnabled = false
    };
    private int anchor, dx, dy, request;
    private double? customBend;
    private bool syncing, dragging;
    private double zoom, originY, markerX;
    private CanvasGeometry target;
    private byte[][]? ready;
    private bool Limb => original.Bend > 0;

    public static async Task<bool> Show(SkeletalEditSession session, string name,
        IReadOnlyDictionary<string, JointAngles> angles, XamlRoot root, bool moveJoints = false)
    {
        var editor = new CanvasSizing(session, name, angles, root);
        editor.move.IsChecked = name == "Body" && moveJoints;
        try
        {
            for (int i = 0; i < editor.part.Layers.Count; i++)
                editor.pixels.Add(await CanvasPixels.Read(session.Image(name, i), editor.original));
            if (await editor.dialog.ShowAsync() != ContentDialogResult.Primary || editor.ready == null)
                return false;
            return session.ResizeCanvas(name, editor.target, editor.ready, editor.move.IsChecked == true);
        }
        finally
        {
            editor.request++;
            editor.flat.RemoveFromVisualTree();
            editor.preview.Close();
            editor.ClearArtwork();
        }
    }

    private CanvasSizing(SkeletalEditSession session, string name, IReadOnlyDictionary<string, JointAngles> angles, XamlRoot root)
    {
        this.session = session;
        part = session.Rig.Component(name);
        original = target = part.Geometry;
        if (Limb && original.Bend != (original.Height - original.PivotY) / 2.0)
            customBend = original.Bend;
        anchor = name is "Head" or "Hair" ? 7 : 1;
        width.Value = original.Width;
        height.Value = original.Height;
        bend.Value = original.Bend;
        dialog.XamlRoot = root;
        dialog.Title = $"{AppLanguage.Get("Resize canvas")} · {AppLanguage.Get(name)}";
        preview.Selected = name;
        preview.Pose = angles;
        preview.View.Height = flat.Height;
        preview.View.IsHitTestVisible = false;
        preview.View.Visibility = Visibility.Collapsed;
        pose.Click += (_, _) =>
        {
            flat.Visibility = pose.IsChecked == true ? Visibility.Collapsed : Visibility.Visible;
            preview.View.Visibility = pose.IsChecked == true ? Visibility.Visible : Visibility.Collapsed;
            if (pose.IsChecked == true) preview.View.Invalidate();
        };
        flat.CreateResources += (_, args) => args.TrackAsyncAction(ReadArtwork().AsAsyncAction());
        flat.Draw += (_, args) => Draw(args.DrawingSession);
        flat.PointerPressed += (_, args) =>
        {
            if (!Limb || zoom <= 0 || !args.GetCurrentPoint(flat).Properties.IsLeftButtonPressed) return;
            var point = args.GetCurrentPoint(flat).Position;
            if (Math.Abs(point.X - markerX) < 10 && Math.Abs(point.Y - originY - zoom * (target.PivotY + target.Bend)) < 10)
                dragging = flat.CapturePointer(args.Pointer);
        };
        flat.PointerMoved += (_, args) =>
        {
            if (dragging && zoom > 0)
                bend.Value = Math.Clamp(Math.Round(((args.GetCurrentPoint(flat).Position.Y - originY) / zoom - target.PivotY) * 2) / 2,
                    bend.Minimum, bend.Maximum);
        };
        flat.PointerReleased += (_, args) => flat.ReleasePointerCapture(args.Pointer);
        flat.PointerCaptureLost += (_, _) => dragging = false;
        var controls = new StackPanel { Spacing = 5 };
        var header = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 12 };
        header.Children.Add(pose);
        var effective = part.Scale * (name == "Hair" ? session.Rig.Component("Head").Scale : 1);
        header.Children.Add(new TextBlock { VerticalAlignment = VerticalAlignment.Center,
            Text = $"{AppLanguage.Get(Limb ? "Length" : "Scale")}  {effective:P0}" });
        controls.Children.Add(header);
        controls.Children.Add(flat);
        controls.Children.Add(preview.View);
        controls.Children.Add(width);
        controls.Children.Add(height);
        var options = new StackPanel { Spacing = 6 };
        options.Children.Add(new TextBlock { Text = AppLanguage.Get("Keep fixed") });
        options.Children.Add(AnchorPicker());
        if (Limb) options.Children.Add(bend);
        var advanced = new CheckBox { Content = AppLanguage.Get("Advanced") };
        options.Visibility = Visibility.Collapsed;
        advanced.Click += (_, _) => options.Visibility = advanced.IsChecked == true ? Visibility.Visible : Visibility.Collapsed;
        controls.Children.Add(advanced);
        controls.Children.Add(options);
        if (name == "Body") controls.Children.Add(move);
        controls.Children.Add(notice);
        controls.Children.Add(new TextBlock { Text = AppLanguage.Get("This changes every action."), TextWrapping = TextWrapping.Wrap });
        dialog.Content = new ScrollViewer { Content = controls, MaxHeight = Math.Max(140, root.Size.Height - 220) };
        dialog.Opened += (_, _) => Update();
        width.ValueChanged += (_, _) => Update();
        height.ValueChanged += (_, _) => Update();
        bend.ValueChanged += (_, _) => { if (!syncing) { customBend = bend.Value; Update(); } };
        move.Click += (_, _) => Update();
    }

    private StackPanel AnchorPicker()
    {
        var grid = new StackPanel { Spacing = 2 };
        var buttons = new List<ToggleButton>();
        for (int row = 0; row < 3; row++)
        {
            var line = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 2 };
            grid.Children.Add(line);
            for (int col = 0; col < 3; col++)
            {
                int index = row * 3 + col;
                var button = new ToggleButton { Content = "↖↑↗←●→↙↓↘"[index].ToString(), Width = 42, IsChecked = index == anchor };
                AutomationProperties.SetName(button, $"{AppLanguage.Get("Keep fixed")} {row + 1}, {col + 1}");
                line.Children.Add(button);
                buttons.Add(button);
                button.Click += (_, _) =>
                {
                    anchor = index;
                    foreach (var other in buttons) other.IsChecked = other == button;
                    Update();
                };
            }
        }
        return grid;
    }

    private static int Offset(int size, int previous, int edge) =>
        edge switch { 0 => 0, 1 => size / 2 - previous / 2, _ => size - previous };

    private async void Update()
    {
        if (pixels.Count != part.Layers.Count) return;
        var revision = ++request;
        ready = null;
        dialog.IsPrimaryButtonEnabled = false;
        var w = (int)width.Value;
        var h = (int)height.Value;
        dx = Offset(w, original.Width, anchor % 3);
        dy = Offset(h, original.Height, anchor / 3);
        int length = h - original.PivotY - dy;
        syncing = true;
        bend.Maximum = Math.Max(1, length - 1);
        bend.Value = Math.Clamp(customBend ?? length / 2.0, 1, bend.Maximum);
        syncing = false;
        target = new(w, h, original.PivotX + dx, original.PivotY + dy, Limb ? bend.Value : 0);
        PropertySlider.SetCaption(width, AppLanguage.Get("Width"), " px");
        PropertySlider.SetCaption(height, AppLanguage.Get("Height"), " px");
        if (Limb) PropertySlider.SetCaption(bend, AppLanguage.Get("Bend"), " px");
        flat.Invalidate();
        notice.Text = "";
        if (!target.IsValid(Limb)) notice.Text = AppLanguage.Get("Keep the pivot and both bones inside the canvas.");
        else if (!session.Rig.FitsBudget(part, target)) notice.Text = AppLanguage.Get("Canvas is too large.");
        else
        {
            int crop = pixels.FindIndex(layer => !layer.Fits(target, dx, dy));
            if (crop >= 0)
            {
                var name = part.Layers[crop].Name;
                notice.Text = string.Format(AppLanguage.Get("Canvas would cut into layer {0}."), name == "Base" ? AppLanguage.Get(name) : name);
            }
        }
        if (notice.Text.Length > 0)
        {
            pose.IsChecked = false;
            flat.Visibility = Visibility.Visible;
            preview.View.Visibility = Visibility.Collapsed;
            return;
        }
        try
        {
            await Task.Delay(65);
            if (revision != request) return;
            var pngs = new byte[pixels.Count][];
            for (int i = 0; i < pixels.Count; i++)
            {
                pngs[i] = w == original.Width && h == original.Height ? session.Image(part.Name, i)
                    : await pixels[i].Copy(target, dx, dy);
                if (revision != request) return;
            }
            var candidate = session.PreviewCopy();
            candidate.ResizeCanvas(part.Name, target, pngs, move.IsChecked == true);
            preview.Session = candidate;
            if (Clipped(candidate.Rig)) notice.Text = AppLanguage.Get("The current pose extends beyond the pet frame.");
            ready = pngs;
            dialog.IsPrimaryButtonEnabled = target != original;
            await preview.Reload();
        }
        catch (Exception ex)
        {
            if (revision == request) notice.Text = $"{AppLanguage.Get("Error")}: {ex.Message}";
        }
    }

    private bool Clipped(SkeletalRig rig)
    {
        foreach (var component in rig.Components)
        {
            var box = rig.Box(component);
            if (preview.Pose!.TryGetValue(component.Name, out var angles))
            {
                foreach (var band in SkeletalRig.Bands(box, angles))
                {
                    var side = SkeletalRig.Down(band.Angle - 90);
                    foreach (var point in new[] { band.Center - side * box.PivotX, band.Center + side * (box.Width - box.PivotX) })
                        if (point.X is < 0 or > 240 || point.Y is < 0 or > 240) return true;
                }
            }
            else if (box.X < 0 || box.Y < 0 || box.X + box.Width > 240 || box.Y + box.Height > 240) return true;
        }
        return false;
    }

    private void ClearArtwork()
    {
        foreach (var image in artwork) image.Dispose();
        artwork.Clear();
    }

    private async Task ReadArtwork()
    {
        ClearArtwork();
        for (int i = 0; i < part.Layers.Count; i++)
            if (part.Layers[i].Visible)
            {
                using var stream = await PaintWindow.OpenPng(session.Image(part.Name, i));
                artwork.Add(await CanvasBitmap.LoadAsync(flat, stream, 96));
            }
    }

    private void Draw(CanvasDrawingSession drawing)
    {
        var w = flat.ActualWidth;
        var h = flat.ActualHeight;
        if (w < 12 || h < 12) return;
        zoom = Math.Min((w - 12) / Math.Max(target.Width, original.Width), (h - 12) / Math.Max(target.Height, original.Height));
        var x = (w - Math.Max(target.Width, original.Width) * zoom) / 2 - Math.Min(0, dx) * zoom;
        originY = (h - Math.Max(target.Height, original.Height) * zoom) / 2 - Math.Min(0, dy) * zoom;
        var before = new Rect(x + dx * zoom, originY + dy * zoom, original.Width * zoom, original.Height * zoom);
        var after = new Rect(x, originY, target.Width * zoom, target.Height * zoom);
        drawing.FillRectangle(after, Colors.LightGray);
        for (int row = 0; row * 10 < after.Height; row++)
            for (int col = row % 2; col * 10 < after.Width; col += 2)
                drawing.FillRectangle(new Rect(x + col * 10, originY + row * 10, Math.Min(10, after.Width - col * 10),
                    Math.Min(10, after.Height - row * 10)), Colors.WhiteSmoke);
        foreach (var image in artwork)
            drawing.DrawImage(image, before, image.Bounds, 1, CanvasImageInterpolation.NearestNeighbor);
        using var dashed = new CanvasStrokeStyle { DashStyle = CanvasDashStyle.Dash };
        drawing.DrawRectangle(before, Colors.SlateGray, 1, dashed);
        drawing.DrawRectangle(after, Colors.DarkCyan, 1);
        float px = (float)(x + target.PivotX * zoom), py = (float)(originY + target.PivotY * zoom);
        markerX = px;
        drawing.FillCircle(px, py, 4, Colors.DarkCyan);
        if (part.Name == "Body")
        {
            var box = move.IsChecked == true ? session.Rig.Box(part) : session.Rig.Box(part, target, part.Scale);
            foreach (var anchor in session.Rig.JointPositions.Values)
                drawing.FillCircle((float)(x + (anchor.X - box.X) * after.Width / box.Width),
                    (float)(originY + (anchor.Y - box.Y) * after.Height / box.Height), 3, Colors.DarkCyan);
        }
        if (Limb)
        {
            drawing.DrawLine(px, py, px, (float)after.Bottom, Colors.DarkCyan);
            drawing.FillCircle(px, py + (float)(target.Bend * zoom), 5, Colors.DarkCyan);
        }
    }
}
