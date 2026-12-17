using System.Numerics;
using Deskpet.Core;
using Microsoft.Graphics.Canvas;
using Microsoft.Graphics.Canvas.Geometry;
using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Windows.Foundation;
using Windows.System;

namespace Deskpet.Studio;

internal sealed partial class PaintWindow
{
    private readonly List<Vector2> path = [];
    private readonly List<(Vector2,Vector2)> edges = [];
    private int combine;
    private byte[]? original;

    private void Deselect() { if (!IsBusy) SetMask(null); }
    private void SelectAll() { if (!IsBusy) SetMask(Enumerable.Repeat(true,W*H).ToArray()); }
    private void Invert() { if (!IsBusy) SetMask((pixels?.Mask ?? new bool[W*H]).Select(v => !v).ToArray()); }
    private static bool[] Alpha(byte[] bytes) => Enumerable.Range(0,bytes.Length/4).Select(i => bytes[i*4+3] != 0).ToArray();
    private void SelectOpaque() { if (!IsBusy && artwork != null) SetMask(Alpha(artwork.GetPixelBytes())); }

    private void SetMask(bool[]? mask)
    {
        ants.Stop();
        edges.Clear();
        if (pixels == null) return;
        pixels.Mask = mask != null && mask.Contains(true) ? mask : null;
        if (pixels.Mask != null)
        {
            bool In(int x,int y) => x>=0 && x<W && y>=0 && y<H && pixels.Mask[y*W+x];
            for (int y = 0; y <= H; y++)
            {
                int start = -1;
                for (int x = 0; x <= W; x++)
                {
                    if (In(x,y-1) != In(x,y)) { if (start < 0) start = x; }
                    else if (start >= 0) { edges.Add((new(start,y),new(x,y))); start = -1; }
                }
            }
            for (int x = 0; x <= W; x++)
            {
                int start = -1;
                for (int y = 0; y <= H; y++)
                {
                    if (In(x-1,y) != In(x,y)) { if (start < 0) start = y; }
                    else if (start >= 0) { edges.Add((new(x,start),new(x,y))); start = -1; }
                }
            }
            ants.Start();
        }
        canvas.Invalidate();
    }

    private void DrawOverlay(CanvasDrawingSession ds)
    {
        if (floating is { } f)
        {
            for (int i = 0; i < 8; i++)
            {
                var p = f.Grip(i) * zoom;
                var q = f.Grip((i+1)%8) * zoom;
                ds.DrawLine(p,q,Colors.Black,2);
                ds.DrawLine(p,q,Colors.White,1);
            }
            for (int i = 0; i < 8; i++)
            {
                var p = f.Grip(i) * zoom;
                ds.FillRectangle(p.X-4,p.Y-4,8,8,Colors.White);
                ds.DrawRectangle(p.X-4,p.Y-4,8,8,Colors.Black);
            }
            ds.FillCircle(f.Pivot*zoom,4,Colors.White);
            ds.DrawCircle(f.Pivot*zoom,4,Colors.Black);
            return;
        }
        if (edges.Count == 0 && path.Count == 0) return;
        using var style = new CanvasStrokeStyle { DashStyle = CanvasDashStyle.Dash, DashOffset = phase % 6 };
        void Line(Vector2 a,Vector2 b)
        {
            ds.DrawLine(a*zoom,b*zoom,Colors.Black,2);
            ds.DrawLine(a*zoom,b*zoom,Colors.White,1,style);
        }
        foreach (var (a,b) in edges) Line(a,b);
        if (path.Count < 2) return;
        if (tool == PaintTool.Marquee)
        {
            var a = path[0]; var b = path[^1];
            Line(a,new(a.X,b.Y)); Line(a,new(b.X,a.Y));
            Line(b,new(a.X,b.Y)); Line(b,new(b.X,a.Y));
        }
        else for (int i=0;i<path.Count;i++) Line(path[i],path[(i+1)%path.Count]);
    }

    private bool BeginGesture(PointerRoutedEventArgs args)
    {
        if (floating == null && tool is not (PaintTool.Marquee or PaintTool.Lasso or PaintTool.Move)) return false;
        if (!inputSurface.CapturePointer(args.Pointer)) return true;
        pointer = args.Pointer.PointerId;
        if (floating == null && tool == PaintTool.Move)
        {
            if (!StartTransform(args.KeyModifiers.HasFlag(VirtualKeyModifiers.Menu)))
            {
                pointer = null;
                inputSurface.ReleasePointerCapture(args.Pointer);
                return true;
            }
            moveOnly = true;
        }
        if (floating != null) floating.Begin(previous,8/zoom,moveOnly);
        else
        {
            combine = args.KeyModifiers.HasFlag(VirtualKeyModifiers.Menu) ? 2 :
                args.KeyModifiers.HasFlag(VirtualKeyModifiers.Shift) ? 1 : mode.SelectedIndex;
            path.Clear();
            path.Add(previous);
        }
        UpdateHistoryButtons();
        return true;
    }

    private bool UpdateGesture(PointerRoutedEventArgs args)
    {
        var p = ToVector(args.GetCurrentPoint(inputSurface).Position);
        if (floating != null)
        {
            floating.Drag(p,args.KeyModifiers.HasFlag(VirtualKeyModifiers.Shift),args.KeyModifiers.HasFlag(VirtualKeyModifiers.Menu),proportional.IsChecked == true);
            Preview();
        }
        else if (path.Count > 0)
        {
            p = Vector2.Clamp(p,Vector2.Zero,new(width,height));
            if (tool == PaintTool.Marquee && path.Count > 1) path[1] = p;
            else if (tool == PaintTool.Lasso)
            {
                // WinUI coalesces pointer events. Keep the corners of fast strokes.
                foreach (var sample in args.GetIntermediatePoints(inputSurface).Reverse())
                {
                    var point = Vector2.Clamp(ToVector(sample.Position), Vector2.Zero, new(width,height));
                    if (path[^1] != point) path.Add(point);
                }
            }
            else if (path[^1] != p) path.Add(p);
            canvas.Invalidate();
        }
        else return false;
        args.Handled = true;
        return true;
    }

    private async Task<bool> EndGesture()
    {
        UpdateHistoryButtons();
        if (floating != null)
        {
            if (moveOnly) await ApplyArt();
            return true;
        }
        if (path.Count == 0) return false;
        var mask = combine == 0 || pixels?.Mask == null ? new bool[W*H] : (bool[])pixels.Mask.Clone();
        var a = Vector2.Min(path[0],path[^1]);
        var b = Vector2.Max(path[0],path[^1]);
        var crossings = new List<float>();
        for (int y=0;y<H;y++)
        {
            crossings.Clear();
            if (tool == PaintTool.Marquee)
            {
                if (y >= MathF.Floor(a.Y) && y < b.Y && path.Count > 1) { crossings.Add(MathF.Floor(a.X)); crossings.Add(MathF.Ceiling(b.X)); }
            }
            else
            {
                float scan = y+.5f;
                for (int i=0;i<path.Count;i++)
                {
                    var p = path[i]; var q = path[(i+1)%path.Count];
                    if ((p.Y > scan) != (q.Y > scan))
                        crossings.Add(p.X + (q.X-p.X)*(scan-p.Y)/(q.Y-p.Y));
                }
                crossings.Sort();
            }
            for (int i=1;i<crossings.Count;i+=2)
                for (int x=Math.Max(0,(int)MathF.Ceiling(crossings[i-1]-.5f)); x<W && x+.5f<crossings[i];x++)
                    mask[y*W+x] = combine != 2;
        }
        path.Clear();
        SetMask(mask);
        return true;
    }

    private static Rect PixelBounds(bool[] mask,int w,int h)
    {
        int left=w,top=h,right=0,bottom=0;
        for(int i=0;i<mask.Length;i++) if(mask[i])
        {
            left=Math.Min(left,i%w); top=Math.Min(top,i/w);
            right=Math.Max(right,i%w+1); bottom=Math.Max(bottom,i/w+1);
        }
        return right==0 ? new Rect() : new Rect(left,top,right-left,bottom-top);
    }

    private CanvasRenderTarget Bitmap(byte[] bytes,int w,int h)
    {
        var target = new CanvasRenderTarget(canvas,w,h,96);
        target.SetPixelBytes(bytes);
        return target;
    }

    private bool StartTransform(bool duplicate=false)
    {
        if (busy || artwork == null || floating != null) return false;
        var bytes = artwork.GetPixelBytes();
        var mask = pixels?.Mask ?? Alpha(bytes);
        var bounds = PixelBounds(mask,W,H);
        if (bounds.Width == 0) return false;
        int w=(int)bounds.Width,h=(int)bounds.Height;
        var piece = new byte[w*h*4];
        var selected = new bool[w*h];
        original = (byte[])bytes.Clone();
        for(int i=0;i<selected.Length;i++)
        {
            int src=((int)bounds.Y+i/w)*W+(int)bounds.X+i%w;
            if (!mask[src]) continue;
            selected[i]=true;
            Buffer.BlockCopy(bytes,src*4,piece,i*4,4);
            if (!duplicate) Array.Clear(bytes,src*4,4);
        }
        floating = new(Bitmap(piece,w,h),Bitmap(bytes,W,H),new((float)bounds.X,(float)bounds.Y),new(w,h),Vector2.One,
            pixels?.Mask != null ? selected : null);
        ShowContext();
        inputSurface.Focus(FocusState.Programmatic);
        UpdateHistoryButtons();
        Preview();
        return true;
    }

    private void PlaceImage(CanvasBitmap source)
    {
        var size = new Vector2((float)source.Size.Width,(float)source.Size.Height);
        float scale = Math.Min(1,Math.Min(width/size.X,height/size.Y));
        original = artwork!.GetPixelBytes();
        floating = new(Bitmap(source.GetPixelBytes(),(int)size.X,(int)size.Y),Bitmap(original,W,H),
            new(MathF.Round((width-size.X*scale)/2),MathF.Round((height-size.Y*scale)/2)),size,new(scale),null);
        ShowContext();
        inputSurface.Focus(FocusState.Programmatic);
        Preview();
    }

    private void CancelArt()
    {
        if (floating == null) return;
        if (original != null) artwork?.SetPixelBytes(original);
        original = null;
        floating.Dispose();
        floating = null;
        moveOnly = false;
        ShowContext();
        UpdateHistoryButtons();
        canvas.Invalidate();
    }

    private async Task ApplyArt()
    {
        if (floating is not { } f || busy || pointer != null || artwork == null) return;
        if (f.Outside(width,height))
        {
            moveOnly = false;
            busy = true;
            var prompt = new ContentDialog { XamlRoot = canvas.XamlRoot, Content = T("Pixels outside the canvas will be lost."),
                PrimaryButtonText = T("Apply"), CloseButtonText = T("Cancel") };
            try { if (await prompt.ShowAsync() != ContentDialogResult.Primary) return; }
            finally { busy = false; }
        }
        var final = artwork.GetPixelBytes();
        var changed = !final.AsSpan().SequenceEqual(original);
        var mask = f.MovedMask(W,H);
        original = null;
        CancelArt();
        pixels = new PaintPixels(final,W,H);
        SetMask(mask);
        if (changed) await CommitArtwork();
    }
}

