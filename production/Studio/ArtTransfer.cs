using Microsoft.Graphics.Canvas;
using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.Windows.Storage.Pickers;
using Windows.ApplicationModel.DataTransfer;
using Windows.Foundation;
using Windows.Storage.Streams;
using Microsoft.Win32;

namespace Deskpet.Studio;

internal sealed partial class PaintWindow
{
    private const string Prefs = @"HKEY_CURRENT_USER\Software\Kingdom Pots\Kantan Deskpet\Paint";
    private static string ReadOption(string key, string fallback = "")
    {
        try { return Registry.GetValue(Prefs,key,fallback)?.ToString() ?? fallback; }
        catch (Exception ex) when (ex is UnauthorizedAccessException or IOException or System.Security.SecurityException) { return fallback; }
    }

    private static void Store(string key, string value)
    {
        try { Registry.SetValue(Prefs,key,value); }
        catch (Exception ex) when (ex is UnauthorizedAccessException or IOException or System.Security.SecurityException) { }
    }

    private async Task RunOperation(Func<Task> task)
    {
        if (IsBusy || artwork == null) return;
        busy = true;
        UpdateHistoryButtons();
        try { await task(); }
        catch (Exception ex)
        {
            string detail = string.IsNullOrWhiteSpace(ex.Message) ? $"0x{ex.HResult:X8}" : ex.Message;
            status.Text = $"{T("Error")}: {detail}";
        }
        finally { busy = false; UpdateHistoryButtons(); }
    }

    private async Task<byte[]> ArtworkBytes(bool merged)
    {
        if (session == null || !merged) return artwork!.GetPixelBytes();
        using var target = new CanvasRenderTarget(canvas,width,height,96);
        using (var ds = target.CreateDrawingSession()) ds.Clear(Colors.Transparent);
        foreach (var item in session.Rig.Component(component).Layers.Where(item => item.Visible))
        {
            using var stream = await OpenPng(item.Png);
            using var image = await CanvasBitmap.LoadAsync(canvas,stream,96);
            using var ds = target.CreateDrawingSession();
            ds.DrawImage(image);
        }
        return target.GetPixelBytes();
    }

    private static void MaskPixels(byte[] bytes,bool[]? mask,bool erase)
    {
        if (mask == null) return;
        for (int i=0;i<mask.Length;i++) if (mask[i] == erase) Array.Clear(bytes,i*4,4);
    }

    private async Task ClearMask()
    {
        if (pixels?.Mask is not { } mask) return;
        var bytes = artwork!.GetPixelBytes();
        MaskPixels(bytes,mask,true);
        artwork.SetPixelBytes(bytes);
        pixels = new PaintPixels(bytes,W,H) { Mask = mask };
        canvas.Invalidate();
        await CommitArtwork();
    }

    private static async Task<byte[]> Encode(CanvasRenderTarget target)
    {
        using var stream = new InMemoryRandomAccessStream();
        await target.SaveAsync(stream,CanvasBitmapFileFormat.Png);
        stream.Seek(0);
        using var reader = new DataReader(stream);
        var bytes = new byte[checked((int)stream.Size)];
        if (await reader.LoadAsync((uint)bytes.Length) != bytes.Length)
            throw new IOException(T("The painted layer could not be read."));
        reader.ReadBytes(bytes);
        return bytes;
    }

    private async Task Duplicate()
    {
        if (session == null) return;
        var bytes = artwork!.GetPixelBytes();
        MaskPixels(bytes,pixels?.Mask,false);
        using var target = Bitmap(bytes,W,H);
        layer = session.DuplicateArtwork(component,layer,await Encode(target));
        await LoadArtwork();
        canvas.Invalidate();
    }

    private CanvasRenderTarget Output(byte[] bytes,Rect region,double scale,Windows.UI.Color background)
    {
        int w = Math.Max(1,(int)Math.Round(region.Width*scale)), h = Math.Max(1,(int)Math.Round(region.Height*scale));
        if ((long)w*h > 16777216 || w > 8192 || h > 8192) throw new IOException(T("Canvas is too large."));
        using var image = Bitmap(bytes,W,H);
        var target = new CanvasRenderTarget(canvas,w,h,96);
        using var ds = target.CreateDrawingSession();
        ds.Clear(background);
        ds.DrawImage(image,new Rect(0,0,w,h),region,1,smooth ? CanvasImageInterpolation.Linear : CanvasImageInterpolation.NearestNeighbor);
        return target;
    }

    private async Task CopyArt(bool merged,bool cut=false)
    {
        var bytes = await ArtworkBytes(merged);
        var mask = pixels?.Mask;
        MaskPixels(bytes,mask,false);
        using var target = Output(bytes,mask == null ? new Rect(0,0,W,H) : PixelBounds(mask,W,H),1,Colors.Transparent);
        // SetBitmap retains the stream reference. An in-process paste may read it
        // lazily even after Flush, so let the clipboard own its lifetime.
        var stream = await OpenPng(await Encode(target));
        var content = new DataPackage();
        content.SetBitmap(RandomAccessStreamReference.CreateFromStream(stream));
        Clipboard.SetContent(content);
        // Windows may still be rendering the delayed bitmap while Flush runs.
        // Yield to the UI thread and retry before making a destructive cut.
        for (int attempt = 0; ; attempt++)
        {
            await Task.Delay(40 << attempt);
            try
            {
                Clipboard.Flush();
                break;
            }
            catch (System.Runtime.InteropServices.COMException) when (attempt < 3) { }
        }
        if (cut)
        {
            if (mask == null) SetMask(Enumerable.Repeat(true,W*H).ToArray());
            await ClearMask();
        }
    }

    private async Task Paste()
    {
        var data = Clipboard.GetContent();
        if (!data.Contains(StandardDataFormats.Bitmap)) { status.Text = T("The clipboard does not contain an image."); return; }
        var bitmap = await data.GetBitmapAsync();
        using var stream = await bitmap.OpenReadAsync();
        using var source = await CanvasBitmap.LoadAsync(canvas,stream,96);
        PlaceImage(source);
    }

    private async Task ExportArt()
    {
        var body = new StackPanel { Spacing = 5 };
        var names = new List<string> { session == null ? "Current frame" : "Current layer" };
        if (session != null) names.Add("Visible layers");
        if (pixels?.Mask != null) names.Add("Selection");
        var scope = new ComboBox { ItemsSource = names.Select(T).ToArray(), HorizontalAlignment = HorizontalAlignment.Stretch,
            SelectedIndex = Math.Max(0,names.IndexOf(ReadOption("Scope"))) };
        body.Children.Add(scope);
        var scale = new NumberBox { Header = T("Scale") + " ×", Minimum = .01, Maximum = 16,
            Value = double.TryParse(ReadOption("Scale"),out var factor) ? Math.Clamp(factor,.01,16) : 1 };
        var presets = Row();
        foreach (int value in new[] { 1,2,4 })
        {
            var b = new Button { Content = $"{value}×" };
            b.Click += (_,_) => scale.Value = value;
            presets.Children.Add(b);
        }
        body.Children.Add(presets);
        body.Children.Add(scale);
        var trim = new CheckBox { Content = T("Trim transparent edges"), IsChecked = ReadOption("Trim") == "1" };
        body.Children.Add(trim);
        var solid = new CheckBox { Content = T("Solid colour"), IsChecked = ReadOption("Solid") == "1" };
        var rgb = uint.TryParse(ReadOption("Background"),out var saved) ? saved : 0xffffffu;
        var picker = new ColorPicker { Color = Windows.UI.Color.FromArgb(255,(byte)(rgb >> 16),(byte)(rgb >> 8),(byte)rgb),
            IsAlphaEnabled = false, IsHexInputVisible = true };
        var swatch = new Button { Width = 42, Height = 28, Flyout = new Flyout { Content = picker },
            Background = new Microsoft.UI.Xaml.Media.SolidColorBrush(picker.Color) };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(swatch,T("Background"));
        ToolTipService.SetToolTip(swatch,T("Background"));
        picker.ColorChanged += (_,args) => {
            solid.IsChecked = true;
            swatch.Background = new Microsoft.UI.Xaml.Media.SolidColorBrush(args.NewColor);
        };
        var background = Row();
        background.Children.Add(solid);
        background.Children.Add(swatch);
        body.Children.Add(background);
        var dimensions = new TextBlock();
        body.Children.Add(dimensions);
        var dialog = new ContentDialog { XamlRoot = canvas.XamlRoot, Title = T("Export art"), Content = body,
            PrimaryButtonText = T("Export"), CloseButtonText = T("Cancel") };
        var layers = new Dictionary<string,byte[]> { [names[0]] = artwork!.GetPixelBytes() };
        if (session != null) layers["Visible layers"] = await ArtworkBytes(true);
        if (pixels?.Mask != null)
        {
            layers["Selection"] = artwork.GetPixelBytes();
            MaskPixels(layers["Selection"],pixels.Mask,false);
        }
        Rect region = default;
        string Selected() => names[Math.Max(0,scope.SelectedIndex)];
        void Update()
        {
            var key = Selected();
            region = key == "Selection" ? PixelBounds(pixels!.Mask!,W,H) : new Rect(0,0,W,H);
            if (trim.IsChecked == true)
            {
                var tight = PixelBounds(Alpha(layers[key]),W,H);
                if (tight.Width > 0) region = tight;
            }
            double w = Math.Max(1,Math.Round(region.Width*scale.Value));
            double h = Math.Max(1,Math.Round(region.Height*scale.Value));
            dialog.IsPrimaryButtonEnabled = w*h <= 16777216 && w <= 8192 && h <= 8192;
            dimensions.Text = dialog.IsPrimaryButtonEnabled ? string.Format(T("{0} × {1} px"),w,h) : T("Canvas is too large.");
        }
        scope.SelectionChanged += (_,_) => Update();
        scale.ValueChanged += (_,_) => Update();
        trim.Click += (_,_) => Update();
        Update();
        if (await dialog.ShowAsync() != ContentDialogResult.Primary) return;
        var save = new FileSavePicker(AppWindow.Id) { SuggestedFileName = session == null ? $"Frame-{frame+1}" : component,
            DefaultFileExtension = ".png", SuggestedFolder = ReadOption("Directory") };
        save.FileTypeChoices.Add("PNG",[".png"]);
        var file = await save.PickSaveFileAsync();
        if (file == null) return;
        using var result = Output(layers[Selected()],region,scale.Value,solid.IsChecked == true ? picker.Color : Colors.Transparent);
        await File.WriteAllBytesAsync(file.Path,await Encode(result));
        Store("Directory",Path.GetDirectoryName(file.Path) ?? "");
        Store("Scope",Selected());
        Store("Scale",scale.Value.ToString());
        Store("Trim",trim.IsChecked == true ? "1" : "0");
        Store("Solid",solid.IsChecked == true ? "1" : "0");
        var c = picker.Color;
        Store("Background",((c.R << 16) | (c.G << 8) | c.B).ToString());
        status.Text = file.Path;
    }
}
