using System.Numerics;
using Microsoft.Graphics.Canvas;
using Microsoft.UI;
using Windows.Foundation;

namespace Deskpet.Studio;

// Immutable source and background images keep drags independent of the previous preview.
internal sealed class ArtTransform(CanvasBitmap source, CanvasBitmap background, Vector2 origin, Vector2 size,
                                   Vector2 initialScale, bool[]? mask) : IDisposable
{
    private readonly Vector2 home = origin, baseScale = initialScale;
    public readonly bool[]? Mask = mask;
    public Vector2 Position = origin, Scale = initialScale, Pivot = origin + size * initialScale / 2;
    public float Angle;
    public Vector2 Flip = Vector2.One;
    public Matrix3x2 Matrix => Matrix3x2.CreateTranslation(-size / 2) *
        Matrix3x2.CreateScale(Scale * Flip) * Matrix3x2.CreateRotation(Angle) *
        Matrix3x2.CreateTranslation(Position + size * Scale / 2);
    public static readonly Vector2[] Grips = [new(0,0),new(.5f,0),new(1,0),new(1,.5f),new(1,1),new(.5f,1),new(0,1),new(0,.5f)];
    public Vector2 Grip(int i) => Vector2.Transform(Grips[i] * size, Matrix);
    public bool Outside(float width, float height) => Enumerable.Range(0, 4).Any(i => {
        var p = Grip(i * 2);
        return p.X < -.001f || p.Y < -.001f || p.X > width + .001f || p.Y > height + .001f;
    });
    public void Reset()
    {
        Position = home;
        Scale = baseScale;
        Angle = 0;
        Flip = Vector2.One;
        Pivot = Position + size * Scale / 2;
    }

    public void Render(CanvasDrawingSession ds, bool smooth)
    {
        ds.Clear(Colors.Transparent);
        ds.DrawImage(background);
        ds.Transform = Matrix;
        ds.DrawImage(source, Vector2.Zero, source.Bounds, 1, smooth ? CanvasImageInterpolation.Linear : CanvasImageInterpolation.NearestNeighbor);
        ds.Transform = Matrix3x2.Identity;
    }

    private int handle;
    private Vector2 start, oldScale, oldPos, oldPivot, anchor;
    private float oldAngle;
    public void Begin(Vector2 p, float tolerance, bool move)
    {
        start = p;
        oldScale = Scale;
        oldPos = Position;
        oldAngle = Angle;
        oldPivot = Pivot;
        handle = -1;
        if (move) return;
        int nearest = Enumerable.Range(0, 8).MinBy(i => Vector2.DistanceSquared(p, Grip(i)));
        if (Vector2.Distance(p, Pivot) < tolerance && Vector2.Distance(p, Pivot) < Vector2.Distance(p, Grip(nearest)))
            handle = -2;
        else if (Vector2.Distance(p, Grip(nearest)) < tolerance)
        {
            handle = nearest;
            anchor = Grip((nearest + 4) % 8);
        }
        else
        {
            Matrix3x2.Invert(Matrix, out var inverse);
            var local = Vector2.Transform(p, inverse);
            if (local.X < 0 || local.Y < 0 || local.X > size.X || local.Y > size.Y) handle = -3;
        }
    }

    public void Rotate(float radians)
    {
        var half = size * Scale / 2;
        Position = Vector2.Transform(Position + half, Matrix3x2.CreateRotation(radians, Pivot)) - half;
        Angle += radians;
    }

    public void Drag(Vector2 point, bool shift, bool alt, bool proportional)
    {
        var delta = point - start;
        Position = oldPos; Scale = oldScale; Angle = oldAngle; Pivot = oldPivot;
        if (handle == -1)
        {
            if (shift) delta *= Math.Abs(delta.X) > Math.Abs(delta.Y) ? Vector2.UnitX : Vector2.UnitY;
            delta = new(MathF.Round(delta.X), MathF.Round(delta.Y));
            Position += delta;
            Pivot += delta;
        }
        else if (handle == -2) Pivot = point;
        else if (handle == -3)
        {
            var a = start - Pivot;
            var b = point - Pivot;
            var radians = MathF.Atan2(b.Y,b.X) - MathF.Atan2(a.Y,a.X);
            if (shift) radians = MathF.Round((Angle + radians) * 12 / MathF.PI) * MathF.PI / 12 - Angle;
            Rotate(radians);
        }
        else
        {
            Vector2 axes = (Grips[handle] * 2 - Vector2.One) * Flip;
            var local = Vector2.TransformNormal(delta, Matrix3x2.CreateRotation(-Angle));
            var factor = local * axes * (alt ? 2 : 1) / size / Scale;
            if (shift != proportional && handle % 2 == 0)
                factor = new(Math.Abs(factor.X) > Math.Abs(factor.Y) ? factor.X : factor.Y);
            var centre = Position + size * Scale / 2;
            Scale = Vector2.Clamp(Scale * (Vector2.One + factor), Vector2.One / size, new(64));
            Position = centre - size * Scale / 2;
            if (!alt) Position += anchor - Grip((handle + 4) % 8);
            Pivot += Position + size * Scale / 2 - centre;
        }
    }

    public bool[]? MovedMask(int width, int height)
    {
        if (Mask == null || !Matrix3x2.Invert(Matrix, out var inverse)) return null;
        var result = new bool[width * height];
        for (int y = 0; y < height; y++)
        for (int x = 0; x < width; x++)
        {
            var p = Vector2.Transform(new(x + .5f,y + .5f), inverse);
            if (p.X >= 0 && p.X < size.X && p.Y >= 0 && p.Y < size.Y)
                result[x + y * width] = Mask[(int)p.X + (int)p.Y * (int)size.X];
        }
        return result;
    }

    public void Dispose() { source.Dispose(); background.Dispose(); }
}
