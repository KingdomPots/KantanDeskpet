using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Deskpet.Core;

internal sealed class SkeletalVisual : FrameworkElement
{
    private sealed record Piece(RigComponent Component, RigBox Box, BitmapSource Texture, BitmapSource[] Rows);
    private readonly SkeletalRig rig;
    private readonly List<Piece> pieces = [];
    private IReadOnlyDictionary<string, JointAngles> pose;

    public SkeletalVisual(SkeletalRig rig)
    {
        this.rig = rig;
        pose = rig.RestPose;
        RenderOptions.SetBitmapScalingMode(this, BitmapScalingMode.NearestNeighbor);
        foreach (var part in rig.Components)
        {
            var box = rig.Box(part);
            var visible = part.Layers.Where(layer => layer.Visible).ToArray();
            if (visible.Length == 0)
                continue;
            var visual = new DrawingVisual();
            using (var drawing = visual.RenderOpen())
            {
                foreach (var layer in visible)
                    drawing.DrawImage(Program.Decode(layer.Png), new Rect(0, 0, box.Width, box.Height));
            }
            var composite = new RenderTargetBitmap((int)box.Width, (int)box.Height, 96, 96, PixelFormats.Pbgra32);
            composite.Render(visual);
            composite.Freeze();
            var rows = rig.RestPose.ContainsKey(part.Name)
                ? Enumerable.Range(0, composite.PixelHeight).Select(row =>
                {
                    var strip = new CroppedBitmap(composite, new Int32Rect(0, row, composite.PixelWidth, 1));
                    strip.Freeze();
                    return (BitmapSource)strip;
                }).ToArray()
                : [];
            pieces.Add(new Piece(part, box, composite, rows));
        }
    }

    public void RenderPose(string action, double frame)
    {
        pose = rig.PoseAt(action, frame);
        InvalidateVisual();
    }

    protected override void OnRender(DrawingContext drawing)
    {
        var scale = Math.Min(ActualWidth, ActualHeight) / 240;
        var viewport = new Matrix(scale, 0, 0, scale, (ActualWidth - 240 * scale) / 2, (ActualHeight - 240 * scale) / 2);
        drawing.PushTransform(new MatrixTransform(viewport));
        drawing.PushClip(new RectangleGeometry(new Rect(0, 0, 240, 240)));
        foreach (var piece in pieces)
        {
            var box = piece.Box;
            if (piece.Rows.Length == 0 || !pose.TryGetValue(piece.Component.Name, out var angles) || angles == default)
            {
                drawing.DrawImage(piece.Texture, new Rect(box.X, box.Y, box.Width, box.Height));
                continue;
            }
            var row = 0;
            foreach (var band in SkeletalRig.Bands(box, angles))
            {
                var matrix = Matrix.Identity;
                matrix.Rotate(band.Angle);
                matrix.Translate(band.Center.X, band.Center.Y);
                drawing.PushTransform(new MatrixTransform(matrix));
                drawing.DrawImage(piece.Rows[row++], new Rect(-box.PivotX, -1, box.Width, 2));
                drawing.Pop();
            }
        }
        drawing.Pop();
        drawing.Pop();
    }
}
