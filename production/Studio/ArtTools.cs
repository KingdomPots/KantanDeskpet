using System.Numerics;
using Deskpet.Core;
using Microsoft.Graphics.Canvas;
using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Input;
using Windows.System;
using Windows.Foundation;

namespace Deskpet.Studio;

internal sealed partial class PaintWindow
{
    private int W => (int)width;
    private int H => (int)height;
    private readonly Button export = IconButton(), transform = IconButton();
    private readonly StackPanel transformPanel = new() { Spacing = 3 }, selectPanel = new() { Spacing = 3 };
    private readonly ComboBox mode = new() { HorizontalAlignment = HorizontalAlignment.Stretch };
    private readonly ComboBox filter = new() { HorizontalAlignment = HorizontalAlignment.Stretch };
    private readonly CheckBox proportional = new() { IsChecked = true };
    private readonly NumberBox[] fields = new NumberBox[5];
    private readonly List<(Button Button, string Key, string Shortcut)> actions = [];
    private static Button IconButton() => new() { Padding = new Thickness(2), Width = 34, Height = 34 };
    private static StackPanel Row() => new() { Orientation = Orientation.Horizontal, Spacing = 3 };
    private static string T(string key) => AppLanguage.Get(key);
    private bool syncing;
    private static bool smooth = ReadOption("Smooth") == "1";
    private ArtTransform? floating;
    private bool moveOnly;
    private readonly DispatcherTimer ants = new() { Interval = TimeSpan.FromMilliseconds(140) };
    private int phase;

    private void BuildArtTools(StackPanel sidebar, Grid layout)
    {
        var row = Row();
        sidebar.Children.Add(row);
        AddTool(row, layout, PaintTool.Move, VirtualKey.V, "V", "move");
        AddTool(row, layout, PaintTool.Marquee, VirtualKey.M, "M", "marquee");
        AddTool(row, layout, PaintTool.Lasso, VirtualKey.L, "L", "lasso");
        void Icon(StackPanel panel, Button button, string name, string icon, string shortcut)
        {
            button.Width = button.Height = 34;
            button.Padding = new Thickness(3);
            actions.Add((button,name,shortcut));
            LoadIcon(button, icon);
            panel.Children.Add(button);
        }
        Icon(row, transform, "Free transform", "transform", "Ctrl+T");
        transform.Click += (_,_) => StartTransform();
        Button Command(StackPanel panel, string glyph, string key, string shortcut, Action action)
        {
            var b = IconButton();
            b.Content = glyph;
            b.Click += (_,_) => action();
            panel.Children.Add(b);
            actions.Add((b,key,shortcut));
            return b;
        }
        Command(row,"◩","Select opaque pixels","",SelectOpaque);
        var files = Row();
        Icon(files, import, "Import art", "image-plus", "Ctrl+I");
        Icon(files, export, "Export art", "art-out", "Ctrl+Shift+E");
        export.Click += (_,_) => _ = RunOperation(ExportArt);
        Command(files,"⧉","Copy merged","Ctrl+Shift+C",() => _ = RunOperation(() => CopyArt(true)));
        if (session != null) Command(files,"⊞","Duplicate layer","Ctrl+J",() => _ = RunOperation(Duplicate));
        sidebar.Children.Add(files);
        sidebar.Children.Add(selectPanel);
        selectPanel.Children.Add(mode);
        var choices = Row();
        selectPanel.Children.Add(choices);
        Command(choices,"▣","Select all","Ctrl+A",SelectAll);
        Command(choices,"◧","Invert selection","Ctrl+Shift+I",Invert);
        Command(choices,"×","Deselect","Ctrl+D",Deselect);
        sidebar.Children.Add(transformPanel);
        var labels = new[] { "X", "Y", "W %", "H %", "°" };
        for (int i = 0; i < fields.Length; i++)
        {
            int index = i;
            if (i % 2 == 0) { row = Row(); transformPanel.Children.Add(row); }
            var field = new NumberBox { Width = 88, Minimum = i is 2 or 3 ? .01 : -32768, Maximum = i is 2 or 3 ? 6400 : 32768,
                SpinButtonPlacementMode = NumberBoxSpinButtonPlacementMode.Hidden };
            var caption = new TextBlock { Text = labels[i], ManipulationMode = ManipulationModes.TranslateX };
            caption.ManipulationDelta += (_,e) => field.Value = Math.Clamp(field.Value + e.Delta.Translation.X, field.Minimum, field.Maximum);
            field.Header = caption;
            AutomationProperties.SetName(field,labels[i]);
            fields[i] = field;
            row.Children.Add(field);
            field.ValueChanged += (_,e) => {
                if (syncing || busy || floating is not { } f || !double.IsFinite(e.NewValue)) return;
                var value = (float)e.NewValue;
                var centre = f.Position;
                switch(index)
                {
                    case 0: f.Position.X = value; break;
                    case 1: f.Position.Y = value; break;
                    case 2: f.Scale *= proportional.IsChecked == true ? new Vector2(value / 100 / f.Scale.X) : new Vector2(value / 100 / f.Scale.X,1); break;
                    case 3: f.Scale *= proportional.IsChecked == true ? new Vector2(value / 100 / f.Scale.Y) : new Vector2(1,value / 100 / f.Scale.Y); break;
                    case 4: f.Rotate(value * MathF.PI / 180 - f.Angle); break;
                }
                if (index < 2) f.Pivot += f.Position - centre;
                Preview();
            };
        }
        transformPanel.Children.Add(proportional);
        transformPanel.Children.Add(filter);
        filter.SelectionChanged += (_,_) => { if (!syncing) { smooth = filter.SelectedIndex == 1; Store("Smooth",smooth ? "1" : "0"); Preview(); } };
        row = Row();
        transformPanel.Children.Add(row);
        Command(row,"↔","Flip horizontally","",() => Change(f => f.Flip.X *= -1));
        Command(row,"↕","Flip vertically","",() => Change(f => f.Flip.Y *= -1));
        Command(row,"↺","Reset transform","",() => Change(f => f.Reset()));
        Command(row,"✓","Apply","Enter",() => _ = ApplyArt());
        Command(row,"×","Cancel","Esc",CancelArt);
        inputSurface.RightTapped += (_,e) => {
            if (floating == null || busy) return;
            var menu = new MenuFlyout();
            void Item(string key, Action<ArtTransform> edit)
            {
                var item = new MenuFlyoutItem { Text = T(key) };
                item.Click += (_,_) => Change(edit);
                menu.Items.Add(item);
            }
            Item("Flip horizontally", f => f.Flip.X *= -1);
            Item("Flip vertically", f => f.Flip.Y *= -1);
            Item("Rotate 90° clockwise", f => f.Rotate(MathF.PI/2));
            Item("Rotate 90° counterclockwise", f => f.Rotate(-MathF.PI/2));
            Item("Rotate 180°", f => f.Rotate(MathF.PI));
            Item("Reset transform", f => f.Reset());
            menu.ShowAt(inputSurface,e.GetPosition(inputSurface));
        };
        inputSurface.DoubleTapped += (_,_) => { if (floating != null) _ = ApplyArt(); };
        ants.Tick += (_,_) => { phase++; canvas.Invalidate(); };
        const VirtualKeyModifiers ctrl = VirtualKeyModifiers.Control, shift = VirtualKeyModifiers.Shift;
        void Key(VirtualKey k, Action command, VirtualKeyModifiers mod = ctrl) =>
            AddShortcut(layout,k,mod,() => { if (!busy && pointer == null) command(); });
        Key(VirtualKey.T, () => StartTransform());
        Key(VirtualKey.A, SelectAll);
        Key(VirtualKey.D, Deselect);
        Key(VirtualKey.I, Invert, ctrl | shift);
        Key(VirtualKey.E, () => _ = RunOperation(ExportArt), ctrl | shift);
        Key(VirtualKey.C, () => _ = RunOperation(() => CopyArt(false)));
        Key(VirtualKey.C, () => _ = RunOperation(() => CopyArt(true)), ctrl | shift);
        Key(VirtualKey.X, () => _ = RunOperation(() => CopyArt(false,true)));
        Key(VirtualKey.V, () => _ = RunOperation(Paste));
        Key(VirtualKey.J, () => _ = RunOperation(Duplicate));
        Key(VirtualKey.Delete, () => _ = RunOperation(ClearMask), 0);
        // A focused toolbar button consumes Enter before accelerators run.
        layout.PreviewKeyDown += (_, e) =>
        {
            if (floating == null || busy || pointer != null || layout.XamlRoot == null ||
                FocusManager.GetFocusedElement(layout.XamlRoot) is TextBox) return;
            if (e.Key == VirtualKey.Enter)
            {
                e.Handled = true;
                _ = ApplyArt();
            }
            else if (e.Key == VirtualKey.Escape)
            {
                e.Handled = true;
                CancelArt();
            }
        };
        Key(VirtualKey.Escape, () => { if (floating != null) CancelArt(); else if (pixels?.Mask != null) Deselect(); else Close(); }, 0);
        foreach (var (key,delta) in new[] {(VirtualKey.Left,-Vector2.UnitX),(VirtualKey.Right,Vector2.UnitX),(VirtualKey.Up,-Vector2.UnitY),(VirtualKey.Down,Vector2.UnitY)})
        {
            Key(key, () => Nudge(delta), 0);
            Key(key, () => Nudge(delta * 10), shift);
        }
    }

    private void RefreshArtTools()
    {
        foreach (var (button,key,shortcut) in actions)
        {
            AutomationProperties.SetName(button,T(key));
            ToolTipService.SetToolTip(button, T(key) + (shortcut == "" ? "" : $" ({shortcut})"));
        }
        syncing = true;
        int selected = mode.SelectedIndex;
        mode.ItemsSource = new[] { T("Replace"), T("Add"), T("Subtract") };
        mode.SelectedIndex = Math.Max(0,selected);
        filter.ItemsSource = new[] { T("Nearest neighbour"), T("Smooth") };
        filter.SelectedIndex = smooth ? 1 : 0;
        proportional.Content = T("Lock aspect ratio");
        syncing = false;
    }

    private void ShowContext()
    {
        bool selecting = tool is PaintTool.Marquee or PaintTool.Lasso;
        transformPanel.Visibility = floating != null ? Visibility.Visible : Visibility.Collapsed;
        selectPanel.Visibility = selecting && floating == null ? Visibility.Visible : Visibility.Collapsed;
        size.Visibility = hardness.Visibility = sizeValue.Visibility = hardnessValue.Visibility =
            floating == null && !selecting && tool != PaintTool.Move ? Visibility.Visible : Visibility.Collapsed;
    }

    private void Change(Action<ArtTransform> change)
    {
        if (busy || floating == null) return;
        change(floating);
        Preview();
    }

    private void Nudge(Vector2 delta)
    {
        bool commit = floating == null;
        if (commit && (tool != PaintTool.Move || !StartTransform())) return;
        Change(f => { f.Position += delta; f.Pivot += delta; });
        if (commit) _ = ApplyArt();
    }

    private void Preview()
    {
        if (floating is not { } f || artwork == null) return;
        using (var ds = artwork.CreateDrawingSession()) f.Render(ds, smooth);
        syncing = true;
        fields[0].Value = Math.Round(f.Position.X,2);
        fields[1].Value = Math.Round(f.Position.Y,2);
        fields[2].Value = Math.Round(f.Scale.X * 100,2);
        fields[3].Value = Math.Round(f.Scale.Y * 100,2);
        fields[4].Value = Math.Round(f.Angle * 180 / MathF.PI,2);
        syncing = false;
        canvas.Invalidate();
    }
}

