using System.Numerics;
using Deskpet.Core;
using Microsoft.Graphics.Canvas;
using Microsoft.Graphics.Canvas.UI.Xaml;
using Microsoft.UI;
using Microsoft.UI.Xaml.Input;
using Windows.Foundation;

namespace Deskpet.Studio;

internal sealed class RigPreview
{
    private Dictionary<string, CanvasRenderTarget> textures = [];
    private int revision;
    private bool ready;
    private uint? jointPointer;
    private bool draggingTip;
    public CanvasControl View { get; } = new();
    public SkeletalEditSession? Session { get; set; }
    public IReadOnlyDictionary<string, JointAngles>? Pose { get; set; }
    public string? Selected { get; set; }
    public Action<string>? ReportError { get; set; }
    public Action<JointAngles>? JointDragged { get; set; }

    public RigPreview()
    {
        View.CreateResources += (_, args) =>
        {
            ready = true;
            args.TrackAsyncAction(Reload().AsAsyncAction());
        };
        View.Draw += (_, args) =>
        {
            try { Draw(args.DrawingSession); }
            catch (System.Runtime.InteropServices.COMException error)
            {
                ReportError?.Invoke(error.Message);
            }
        };
        View.PointerPressed += StartJointDrag;
        View.PointerMoved += MoveJoint;
        View.PointerReleased += ReleaseJoint;
        View.PointerCanceled += ReleaseJoint;
        View.PointerCaptureLost += ReleaseJoint;
    }

    public async Task Reload()
    {
        var session = Session;
        var request = ++revision;
        if (!ready)
            return;
        var next = new Dictionary<string, CanvasRenderTarget>();
        try
        {
            if (session != null)
            {
                foreach (var part in session.Rig.Components)
                {
                    for (var index = 0; index < part.Layers.Count; index++)
                    {
                        if (!part.Layers[index].Visible)
                            continue;
                        using var stream = await PaintWindow.OpenPng(session.Image(part.Name, index));
                        if (request != revision)
                            return;
                        using var layer = await CanvasBitmap.LoadAsync(View, stream, 96);
                        if (request != revision)
                            return;
                        if (!next.TryGetValue(part.Name, out var target))
                        {
                            target = new CanvasRenderTarget(View, layer.SizeInPixels.Width, layer.SizeInPixels.Height, 96);
                            next.Add(part.Name, target);
                            using var clear = target.CreateDrawingSession();
                            clear.Clear(Colors.Transparent);
                        }
                        using var ink = target.CreateDrawingSession();
                        ink.DrawImage(layer);
                    }
                }
            }
            if (request != revision)
                return;
            (textures, next) = (next, textures);
            View.Invalidate();
        }
        catch (Exception error) when (error is IOException or System.Runtime.InteropServices.COMException)
        {
            if (request == revision)
                ReportError?.Invoke(error.Message);
        }
        finally
        {
            foreach (var texture in next.Values)
                texture.Dispose();
        }
    }

    public void Close()
    {
        revision++;
        foreach (var texture in textures.Values)
            texture.Dispose();
        textures.Clear();
        View.RemoveFromVisualTree();
    }

    private void Draw(CanvasDrawingSession drawing)
    {
        if (Session == null || Pose == null)
            return;
        var viewport = Viewport();
        if (viewport.M11 <= 0)
            return;
        drawing.Transform = viewport;
        using var frame = drawing.CreateLayer(1, new Rect(0, 0, 240, 240));
        RigBox? selection = null;
        foreach (var part in Session.Rig.Components)
        {
            var box = Session.Rig.Box(part);
            var limb = Pose.TryGetValue(part.Name, out var angles);
            if (textures.TryGetValue(part.Name, out var texture))
            {
                if (limb && angles != default)
                    DrawLimb(drawing, texture, box, angles, viewport);
                else
                    drawing.DrawImage(texture, new Rect(box.X, box.Y, box.Width, box.Height),
                        texture.Bounds, 1, CanvasImageInterpolation.Linear);
            }
            if (part.Name == Selected)
                selection = box;
        }
        if (selection is { } selected)
        {
            if (Selected != null && Pose.TryGetValue(Selected, out var angles))
            {
                var joints = SkeletalRig.Joints(selected, angles);
                drawing.DrawLine(joints.Root, joints.Middle, Colors.DarkCyan);
                drawing.DrawLine(joints.Middle, joints.Tip, Colors.DarkCyan);
                drawing.FillCircle(joints.Root, 2, Colors.DarkCyan);
                drawing.FillCircle(joints.Middle, 3, Colors.DarkCyan);
                drawing.FillCircle(joints.Tip, 3, Colors.DarkCyan);
            }
            else
            {
                drawing.DrawRectangle(new Rect(selected.X, selected.Y, selected.Width, selected.Height),
                                      Colors.DarkCyan, 1);
            }
        }
    }

    private Matrix3x2 Viewport()
    {
        var scale = (float)Math.Min(View.ActualWidth, View.ActualHeight) / 240;
        return Matrix3x2.CreateScale(scale) * Matrix3x2.CreateTranslation(
            (float)(View.ActualWidth - 240 * scale) / 2, (float)(View.ActualHeight - 240 * scale) / 2);
    }

    private bool FindJoints(PointerRoutedEventArgs args, out Vector2 target, out JointAngles angles, out LimbJoints joints)
    {
        target = default;
        angles = default;
        joints = default;
        if (Session == null || Selected == null || Pose == null || !Pose.TryGetValue(Selected, out angles) ||
            !Matrix3x2.Invert(Viewport(), out var inverse))
            return false;
        var component = Session.Rig.Components.Single(part => part.Name == Selected);
        joints = SkeletalRig.Joints(Session.Rig.Box(component), angles);
        var position = args.GetCurrentPoint(View).Position;
        target = Vector2.Transform(new Vector2((float)position.X, (float)position.Y), inverse);
        return true;
    }

    private void StartJointDrag(object sender, PointerRoutedEventArgs args)
    {
        if (jointPointer != null || !args.GetCurrentPoint(View).Properties.IsLeftButtonPressed ||
            !FindJoints(args, out var target, out _, out var joints))
            return;
        var middleDistance = Vector2.Distance(target, joints.Middle);
        var tipDistance = Vector2.Distance(target, joints.Tip);
        if (Math.Min(middleDistance, tipDistance) > 7 || !View.CapturePointer(args.Pointer))
            return;
        draggingTip = tipDistance < middleDistance;
        jointPointer = args.Pointer.PointerId;
        args.Handled = true;
    }

    private void MoveJoint(object sender, PointerRoutedEventArgs args)
    {
        if (jointPointer != args.Pointer.PointerId || !FindJoints(args, out var target, out var angles, out var joints))
            return;
        var delta = target - (draggingTip ? joints.Middle : joints.Root);
        if (delta.LengthSquared() < 1)
            return;
        var heading = Math.Atan2(-delta.X, delta.Y) * 180 / Math.PI;
        JointDragged?.Invoke(draggingTip
            ? angles with { Bend = Math.Clamp(Math.IEEERemainder(heading - angles.Swing, 360), -150, 150) }
            : angles with { Swing = Math.Clamp(heading, -150, 150) });
        args.Handled = true;
    }

    private void ReleaseJoint(object sender, PointerRoutedEventArgs args)
    {
        if (jointPointer != args.Pointer.PointerId)
            return;
        jointPointer = null;
        View.ReleasePointerCapture(args.Pointer);
    }

    private static void DrawLimb(CanvasDrawingSession drawing, CanvasRenderTarget texture, RigBox box,
                                 JointAngles angles, Matrix3x2 viewport)
    {
        var rowHeight = texture.Bounds.Height / box.Height;
        var row = 0;
        foreach (var band in SkeletalRig.Bands(box, angles))
        {
            var angle = (float)(band.Angle * Math.PI / 180);
            drawing.Transform = Matrix3x2.CreateRotation(angle) * Matrix3x2.CreateTranslation(band.Center) * viewport;
            drawing.DrawImage(texture, new Rect(-box.PivotX, -1, box.Width, 2),
                new Rect(0, row++ * rowHeight, texture.Bounds.Width, rowHeight), 1, CanvasImageInterpolation.Linear);
        }
        drawing.Transform = viewport;
    }
}
