using System.Numerics;
#if WINDOWS
using Windows.UI;
#else
using System.Drawing; // The portable checks exercise this same pixel engine.
#endif

namespace Deskpet.Studio;

internal enum PaintTool { Brush, Pencil, Eraser, Fill, Eyedropper, Move, Marquee, Lasso }

internal static class PenTip
{
    public static PaintTool Tool(PaintTool selected, bool inverted) =>
        inverted && selected is PaintTool.Brush or PaintTool.Pencil ? PaintTool.Eraser : selected;

    public static float Diameter(float size, PaintTool tool, float pressure) =>
        tool is PaintTool.Brush or PaintTool.Eraser && float.IsFinite(pressure)
            ? size * (.25f + .75f * Math.Clamp(pressure, 0, 1)) : size;
}

internal sealed class PaintPixels
{
    public bool[]? Mask { get; set; }
    private readonly byte[] pixels;
    private readonly int width, height;
    private int left, top, right, bottom;

    public PaintPixels(byte[] pixels, int width, int height)
    {
        this.pixels = pixels;
        this.width = left = width;
        this.height = top = height;
    }

    public (byte[] Pixels, int Left, int Top, int Width, int Height)? TakeChanges()
    {
        if (left >= right) return null;
        int columns = right - left, rows = bottom - top;
        var region = new byte[columns * rows * 4];
        for (int row = 0; row < rows; row++)
            Buffer.BlockCopy(pixels, Offset(left, top + row), region, row * columns * 4, columns * 4);
        var result = (region, left, top, columns, rows);
        left = width; top = height; right = bottom = 0;
        return result;
    }

    public bool Contains(int x, int y) => x >= 0 && x < width && y >= 0 && y < height;
    private int Offset(int x, int y) => (y * width + x) * 4;

    public Color Sample(int x, int y)
    {
        int i = Offset(x, y), alpha = pixels[i + 3];
        if (alpha == 0) return Color.FromArgb(0, 0, 0, 0);
        byte Channel(int offset) => (byte)Math.Min(255, (pixels[i + offset] * 255 + alpha / 2) / alpha);
        return Color.FromArgb((byte)alpha, Channel(2), Channel(1), Channel(0));
    }

    public void Stroke(Vector2 from, Vector2 to, float startDiameter, float endDiameter, float hardness, PaintTool tool, Color colour)
    {
        bool pencil = tool == PaintTool.Pencil;
        if (pencil)
        {
            from = new Vector2(MathF.Floor(from.X) + 0.5f, MathF.Floor(from.Y) + 0.5f);
            to = new Vector2(MathF.Floor(to.X) + 0.5f, MathF.Floor(to.Y) + 0.5f);
        }
        float startRadius = Math.Max(0.5f, startDiameter / 2);
        float endRadius = Math.Max(0.5f, endDiameter / 2);
        float radius = Math.Max(startRadius, endRadius);
        var delta = to - from;
        float lengthSquared = delta.LengthSquared();
        int x0 = Math.Max(0, (int)MathF.Floor(Math.Min(from.X, to.X) - radius - 1));
        int y0 = Math.Max(0, (int)MathF.Floor(Math.Min(from.Y, to.Y) - radius - 1));
        int x1 = Math.Min(width, (int)MathF.Ceiling(Math.Max(from.X, to.X) + radius + 1));
        int y1 = Math.Min(height, (int)MathF.Ceiling(Math.Max(from.Y, to.Y) + radius + 1));

        for (int y = y0; y < y1; y++)
        for (int x = x0; x < x1; x++)
        {
            var relative = new Vector2(x + 0.5f, y + 0.5f) - from;
            float along = lengthSquared == 0 ? 1 : Math.Clamp(Vector2.Dot(relative, delta) / lengthSquared, 0, 1);
            float distance = (relative - delta * along).Length();
            // Interpolate between samples so a firm finish cannot widen the start.
            float localRadius = startRadius + (endRadius - startRadius) * along;
            float feather = Math.Max(0.75f, localRadius * (1 - hardness));
            float coverage = pencil ? (distance <= localRadius ? 1 : 0) : Math.Clamp((localRadius + 0.375f - distance) / feather, 0, 1);
            if (coverage > 0)
                Blend(x, y, colour, coverage, tool == PaintTool.Eraser);
        }
    }

    public void Fill(int x, int y, Color colour)
    {
        var match = pixels.AsSpan(Offset(x, y), 4).ToArray();
        byte[] replacement = [Premultiply(colour.B, colour.A), Premultiply(colour.G, colour.A),
                              Premultiply(colour.R, colour.A), colour.A];
        if (match.AsSpan().SequenceEqual(replacement)) return;
        var pending = new Queue<(int X, int Y)>();
        Visit(x, y);
        while (pending.TryDequeue(out var point))
        {
            Visit(point.X - 1, point.Y);
            Visit(point.X + 1, point.Y);
            Visit(point.X, point.Y - 1);
            Visit(point.X, point.Y + 1);
        }

        void Visit(int nextX, int nextY)
        {
            if (!Contains(nextX, nextY) || Mask?[nextY * width + nextX] == false) return;
            var pixel = pixels.AsSpan(Offset(nextX, nextY), 4);
            if (!pixel.SequenceEqual(match)) return;
            replacement.CopyTo(pixel);
            Include(nextX, nextY);
            pending.Enqueue((nextX, nextY));
        }
    }

    private void Blend(int x, int y, Color colour, float coverage, bool erase)
    {
        int i = Offset(x, y);
        if (Mask?[y * width + x] == false) return;
        float alpha = erase ? coverage : colour.A / 255f * coverage;
        float keep = 1 - alpha;
        pixels[i] = (byte)MathF.Round(pixels[i] * keep + (erase ? 0 : colour.B * alpha));
        pixels[i + 1] = (byte)MathF.Round(pixels[i + 1] * keep + (erase ? 0 : colour.G * alpha));
        pixels[i + 2] = (byte)MathF.Round(pixels[i + 2] * keep + (erase ? 0 : colour.R * alpha));
        pixels[i + 3] = (byte)MathF.Round(pixels[i + 3] * keep + (erase ? 0 : 255 * alpha));
        Include(x, y);
    }

    private static byte Premultiply(byte value, byte alpha) => (byte)((value * alpha + 127) / 255);

    private void Include(int x, int y)
    {
        left = Math.Min(left, x);
        top = Math.Min(top, y);
        right = Math.Max(right, x + 1);
        bottom = Math.Max(bottom, y + 1);
    }
}
