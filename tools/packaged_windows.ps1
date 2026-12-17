# Shared Windows UI Automation helpers for disposable Deskpet test processes.
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

public static class SizingWindows {
    struct Point { public int X, Y; }
    [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr hwnd, ref Point point);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr hwnd, uint msg, IntPtr w, IntPtr l);
    public static void ClickRow(IntPtr hwnd, int pid, int x, int y) {
        GetWindowThreadProcessId(hwnd, out int owner);
        var point = new Point { X = x, Y = y };
        if (owner != pid || !ScreenToClient(hwnd, ref point) || point.X < 0 || point.Y < 0)
            throw new InvalidOperationException("Invalid test row");
        var xy = new IntPtr((point.Y << 16) | point.X);
        PostMessage(hwnd, 0x201, new IntPtr(1), xy);
        PostMessage(hwnd, 0x202, IntPtr.Zero, xy);
    }
    delegate bool Visitor(IntPtr hwnd, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(Visitor callback, IntPtr data);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd, StringBuilder title, int count);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);

    // Owned Qt dialogs are not necessarily UIA children of the desktop.
    public static IntPtr Find(int pid, string title) {
        IntPtr found=IntPtr.Zero;
        EnumWindows((hwnd, unused) => {
            GetWindowThreadProcessId(hwnd, out int owner);
            if (owner == pid && IsWindowVisible(hwnd)) {
                var text = new StringBuilder(512);
                GetWindowText(hwnd, text, text.Capacity);
                if (text.ToString().Contains(title)) found=hwnd;
            }
            return found == IntPtr.Zero;
        }, IntPtr.Zero);
        return found;
    }

    // Bound a regression where Invoke waits for the modal dialog to close.
    public static Timer Guard(Process app, int cycles) => new Timer(_ => {
        try { if (!app.HasExited) app.Kill(); } catch (InvalidOperationException) {}
    }, null, 30000 + cycles * 20000, Timeout.Infinite);
}
'@

function Find-SizingWindow($title) {
    for ($i=0; $i -lt 100; $i++) {
        $handle = [SizingWindows]::Find($app.Id, $title)
        if ($handle -ne [IntPtr]::Zero) { return [System.Windows.Automation.AutomationElement]::FromHandle($handle) }
        if ($app.HasExited) { throw "Editor exited before showing $title" }
        Start-Sleep -Milliseconds 100
    }
    throw "Missing window $title"
}

function Get-SizingControl($parent, $kind, $name) {
    $items = $parent.FindAll([System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($item in $items) {
        if ($item.Current.ControlType.ProgrammaticName -eq "ControlType.$kind" -and $item.Current.Name -eq $name) { return $item }
    }
    throw "Missing $kind $name in $($parent.Current.Name). Available: $($items.Current.Name -join ', ')"
}

function Invoke-SizingButton($parent, $name) {
    $button = Get-SizingControl $parent Button $name
    if (!$button.Current.IsEnabled) { throw "Disabled button $name" }
    $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    if ($name -in 'Cancel','Apply') {
        for ($i=0; $i -lt 50; $i++) {
            if ([SizingWindows]::Find($app.Id,'Resize canvas') -eq [IntPtr]::Zero) { return }
            Start-Sleep -Milliseconds 40
        }
        throw "$name did not dismiss the dialog"
    }
}

