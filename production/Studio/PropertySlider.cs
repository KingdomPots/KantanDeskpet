using Deskpet.Core;
using Microsoft.UI.Input;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Windows.System;

namespace Deskpet.Studio;

// Keep the header alive as the value changes so it retains pointer capture.
internal sealed class PropertySlider : ContentControl
{
    private readonly Slider field;
    private uint? pointer;
    private double lastX, value;

    public static Slider Angle() => Create(-150, 150, 150);

    public static Slider Create(double min, double max, double width = double.NaN, double step = 1)
    {
        var field = new Slider { Minimum = min, Maximum = max, StepFrequency = step, Width = width };
        field.Header = new PropertySlider(field);
        return field;
    }

    public static void SetCaption(Slider field, string name, string unit = "°")
    {
        var label = (PropertySlider)field.Header;
        label.Content = $"{name} {field.Value:0.#}{unit}";
        AutomationProperties.SetName(field, name);
        ToolTipService.SetToolTip(label, AppLanguage.Get("Drag left or right to adjust. Hold Shift for finer control."));
    }

    private PropertySlider(Slider field)
    {
        this.field = field;
        IsTabStop = false;
        ProtectedCursor = InputSystemCursor.Create(InputSystemCursorShape.SizeWestEast);
        PointerPressed += (_, args) =>
        {
            var point = args.GetCurrentPoint(this);
            if (pointer != null || !field.IsEnabled || !point.Properties.IsLeftButtonPressed ||
                !CapturePointer(args.Pointer)) return;
            pointer = args.Pointer.PointerId;
            lastX = point.Position.X;
            value = field.Value;
            args.Handled = true;
        };
        PointerMoved += (_, args) =>
        {
            if (pointer != args.Pointer.PointerId || !field.IsEnabled) return;
            args.Handled = true;
            var x = args.GetCurrentPoint(this).Position.X;
            var pixels = args.KeyModifiers.HasFlag(VirtualKeyModifiers.Shift) ? 8 : 2;
            value = Math.Clamp(value + (x - lastX) * field.StepFrequency / pixels, field.Minimum, field.Maximum);
            lastX = x;
            field.Value = Math.Round(value / field.StepFrequency) * field.StepFrequency;
        };
        PointerReleased += EndDrag;
        PointerCanceled += EndDrag;
        PointerCaptureLost += EndDrag;
    }

    private void EndDrag(object sender, PointerRoutedEventArgs args)
    {
        if (pointer != args.Pointer.PointerId) return;
        pointer = null;
        ReleasePointerCapture(args.Pointer);
        args.Handled = true;
    }
}
