using Deskpet.Core;
using Windows.Graphics.Imaging;
using Windows.Storage.Streams;

namespace Deskpet.Studio;

// Never round-trip artwork through premultiplied preview textures when copying pixels.
internal sealed class CanvasPixels
{
    private readonly int width, height;
    private readonly byte[] rgba;
    private int left, top, right, bottom;

    private CanvasPixels(int width, int height, byte[] rgba)
    {
        this.width = left = width;
        this.height = top = height;
        this.rgba = rgba;
        for (int y = 0; y < height; y++)
            for (int x = 0; x < width; x++)
                if (rgba[4 * (y * width + x) + 3] != 0)
                {
                    left = Math.Min(left, x);
                    top = Math.Min(top, y);
                    right = Math.Max(right, x + 1);
                    bottom = Math.Max(bottom, y + 1);
                }
    }

    public static async Task<CanvasPixels> Read(byte[] png, CanvasGeometry original)
    {
        using var stream = await PaintWindow.OpenPng(png);
        var decoder = await BitmapDecoder.CreateAsync(stream);
        if (decoder.PixelWidth != original.Width || decoder.PixelHeight != original.Height)
            throw new InvalidDataException(AppLanguage.Get("Invalid Deskpet project file."));
        var data = await decoder.GetPixelDataAsync(BitmapPixelFormat.Rgba8, BitmapAlphaMode.Straight,
            new BitmapTransform(), ExifOrientationMode.IgnoreExifOrientation, ColorManagementMode.DoNotColorManage);
        return new CanvasPixels(original.Width, original.Height, data.DetachPixelData());
    }

    public bool Fits(CanvasGeometry target, int dx, int dy) =>
        right == 0 || (left + dx >= 0 && top + dy >= 0 && right + dx <= target.Width && bottom + dy <= target.Height);

    public async Task<byte[]> Copy(CanvasGeometry target, int dx, int dy)
    {
        var pixels = new byte[target.Width * target.Height * 4];
        var sourceX = Math.Max(0, -dx);
        var count = Math.Min(width - sourceX, target.Width - Math.Max(0, dx));
        if (count > 0)
            for (var y = Math.Max(0, -dy); y < Math.Min(height, target.Height - dy); y++)
                System.Buffer.BlockCopy(rgba, (y * width + sourceX) * 4, pixels,
                    ((y + dy) * target.Width + sourceX + dx) * 4, count * 4);
        using var stream = new InMemoryRandomAccessStream();
        var encoder = await BitmapEncoder.CreateAsync(BitmapEncoder.PngEncoderId, stream);
        encoder.SetPixelData(BitmapPixelFormat.Rgba8, BitmapAlphaMode.Straight,
            (uint)target.Width, (uint)target.Height, 96, 96, pixels);
        await encoder.FlushAsync();
        stream.Seek(0);
        using var reader = new DataReader(stream);
        var result = new byte[(int)stream.Size];
        await reader.LoadAsync((uint)result.Length);
        reader.ReadBytes(result);
        return result;
    }
}
