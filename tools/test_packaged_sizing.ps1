# Run with PowerShell 7 on a Windows desktop. Only edit a disposable project.
param([string]$PackageRoot = "$PSScriptRoot/../dist", [int]$Cycles = 2, [switch]$FromSource)
$ErrorActionPreference = 'Stop'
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

function Get-SizingRange($parent, $name) {
    (Get-SizingControl $parent Spinner $name).GetCurrentPattern([System.Windows.Automation.RangeValuePattern]::Pattern)
}

function Select-SizingPart($part) {
    # Qt's SelectionItem pattern can change highlighting without setting the current row.
    $rect = (Get-SizingControl $window ListItem $part).Current.BoundingRectangle
    [SizingWindows]::ClickRow([SizingWindows]::Find($app.Id,$name), $app.Id,
        [int]($rect.X+$rect.Width/2), [int]($rect.Y+$rect.Height/2))
    Start-Sleep -Milliseconds 150
}

function Open-SizingDialog($parent, $part) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    Invoke-SizingButton $parent 'Resize canvas…'
    $elapsed.Add($timer.ElapsedMilliseconds)
    $dialog = Find-SizingWindow "Resize canvas"
    if (!$dialog.Current.Name.Contains("· $part")) { throw "Expected $part, got $($dialog.Current.Name)" }
    if ((Get-SizingControl $dialog Button Apply).Current.IsEnabled) { throw 'No-op Apply enabled' }
    return $dialog
}

$prefix = ''
if ($FromSource) {
    $exe = (Get-Command python -CommandType Application | Select-Object -First 1).Source
    $prefix = '-B "' + (Resolve-Path -LiteralPath "$PSScriptRoot/../deskpet.py").ProviderPath + '" '
} else {
    $exe = (Resolve-Path -LiteralPath (Join-Path $PackageRoot 'Kantan Deskpet/Kantan Deskpet.exe')).ProviderPath
}
$sample = (Resolve-Path -LiteralPath "$PSScriptRoot/../production/fixtures/sized.deskpet").ProviderPath
$name = "sizing-$([guid]::NewGuid()).deskpet"
$copy = Join-Path ([IO.Path]::GetTempPath()) $name
$elapsed = [Collections.Generic.List[long]]::new()
$original = Get-Content -Raw -LiteralPath $sample | ConvertFrom-Json -AsHashtable
Copy-Item -LiteralPath $sample -Destination $copy
try {
    foreach ($pass in 1,2) {
        $app = Start-Process -FilePath $exe -WindowStyle Hidden -ArgumentList ($prefix+'--language en --edit "'+$copy+'"') -PassThru
        $guard = [SizingWindows]::Guard($app, $Cycles)
        try {
            $window = Find-SizingWindow $name
            Start-Sleep -Milliseconds 1200
            $window = Find-SizingWindow $name
            if ($pass -eq 2) {
                $dialog = Open-SizingDialog $window Head
                if ((Get-SizingRange $dialog Width).Current.Value -ne 102) { throw 'Reopen failed' }
                Invoke-SizingButton $dialog Cancel
                continue
            }
            foreach ($part in $original.geometry.Keys) {
                Select-SizingPart $part
                for ($i=0; $i -lt $Cycles; $i++) {
                    $dialog = Open-SizingDialog $window $part
                    if ($i % 2) {
                        foreach ($toggle in 'Advanced','Pose') {
                            (Get-SizingControl $dialog CheckBox $toggle).GetCurrentPattern(
                                [System.Windows.Automation.TogglePattern]::Pattern).Toggle()
                        }
                    }
                    $width = Get-SizingRange $dialog Width
                    if ($width.Current.Value -ne $original.geometry[$part][0]) { throw "Cancel changed $part" }
                    foreach ($value in 1,512,65,128,255,75,91) {
                        $width.SetValue($value)
                        if ($value -eq 1 -and (Get-SizingControl $dialog Button Apply).Current.IsEnabled) {
                            throw "Unsafe crop enabled for $part"
                        }
                    }
                    Invoke-SizingButton $dialog Cancel
                }
                Write-Output "$part passed"
            }
            Select-SizingPart Head
            $dialog = Open-SizingDialog $window Head
            (Get-SizingRange $dialog Width).SetValue(102)
            Invoke-SizingButton $dialog Apply
            Invoke-SizingButton $window Undo
            $dialog = Open-SizingDialog $window Head
            if ((Get-SizingRange $dialog Width).Current.Value -ne 90) { throw 'Undo failed' }
            Invoke-SizingButton $dialog Cancel
            Invoke-SizingButton $window Redo
            Invoke-SizingButton $window Save
            $saved = Get-Content -Raw -LiteralPath $copy | ConvertFrom-Json -AsHashtable
            if ($saved.geometry.Head[0] -ne 102) { throw 'Save failed' }
        } finally {
            $guard.Dispose()
            if (!$app.HasExited) { $app.Kill(); $app.WaitForExit() }
        }
    }
    $stats = $elapsed | Measure-Object -Maximum -Average
    "Passed $($elapsed.Count) dialogs, undo, redo, save and reopen. Invoke mean $([math]::Round($stats.Average)) ms, max $($stats.Maximum) ms."
} finally {
    Remove-Item -LiteralPath $copy -Force
}
