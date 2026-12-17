# Called by test_packaged_artwork.ps1 -Hotkeys on a disposable project.
Add-Type -AssemblyName System.Windows.Forms
if (!('PaintKeys' -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class PaintKeys {
 [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(long pt);
 [DllImport("user32.dll")] static extern int GetSystemMetrics(int index);
 [DllImport("user32.dll")] static extern void mouse_event(uint flags,int x,int y,uint data,IntPtr extra);
 public static void Drag(IntPtr hwnd, int id,int x,int y,int w,int h,bool triangle) {
    bool down=false;
    try {
      for (int i=0; i<=12; i++) {
        int a=x+w*(triangle?Math.Min(i,6)*2:i)/12, b=y+h*(triangle?Math.Max(i-6,0)*2:i)/12;
        GetWindowThreadProcessId(WindowFromPoint(((long)b<<32)|(uint)a),out int pid);
        if(hwnd!=GetForegroundWindow() || pid!=id)throw new InvalidOperationException("Pointer outside test window");
        mouse_event(0xE001, (int)((a-GetSystemMetrics(76)+0.5)*65536/GetSystemMetrics(78)), (int)((b-GetSystemMetrics(77)+0.5)*65536/GetSystemMetrics(79)),0,IntPtr.Zero);
        System.Threading.Thread.Sleep(65);
        if (!down) {mouse_event(2,0,0,0,IntPtr.Zero); down=true;}
      }
    } finally {if(down) mouse_event(4,0,0,0,IntPtr.Zero);}
 }

 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hwnd,int command);
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
 public static bool Own(int id){GetWindowThreadProcessId(GetForegroundWindow(),out int p); return p==id;}
}
"@
}
$hwnd = [SizingWindows]::Find($app.Id,$paint.Current.Name)
if ($hwnd -eq [IntPtr]::Zero) {throw 'No window handle'}
function Focus-Paint {
    if ([PaintKeys]::GetForegroundWindow() -eq $hwnd) {return}
    if ([PaintKeys]::Own($app.Id)) {throw "Another editor window active before $key"}
    try {$paint.SetFocus()} catch {}
    [void][PaintKeys]::SetForegroundWindow($hwnd)
    Start-Sleep -Milliseconds 150
}
function Send-ArtKey($key,$delay=300) {
    for ($attempt=0;$attempt -lt 3;$attempt++) {
        Focus-Paint
        if ([PaintKeys]::GetForegroundWindow() -eq $hwnd) {break}
    }
    if (![PaintKeys]::Own($app.Id) -or [PaintKeys]::GetForegroundWindow() -ne $hwnd) {throw "Focus lost before $key"}
    [Windows.Forms.SendKeys]::SendWait($key)
    Start-Sleep -Milliseconds $delay
}
function Assert-Enabled($label,$expected=$true) {
    $button=Get-SizingControl $paint Button $label
    if ($button.Current.IsEnabled -ne $expected) {throw "Expected $label enabled=$expected"}
}
function Assert-Transform {
    Assert-Enabled 'Flip horizontally'
}
[void][PaintKeys]::ShowWindow($hwnd,9)
try {$paint.SetFocus()} catch {}
[void][PaintKeys]::SetForegroundWindow($hwnd)
Start-Sleep -Milliseconds 250
Write-Output "$mode $relative"
if ($Pen) {
    & "$PSScriptRoot/test_pen_input.ps1"
    return
}
if ($Gestures) {
    $rect=$paint.Current.BoundingRectangle
    $x=[int]($rect.X+$rect.Width/2)+$(if ($Native) {106} elseif ($mode -eq 'hand-drawn') {85} else {0})
    $y=[int]($rect.Y+$rect.Height/2)-$(if (!$Native -and $mode -eq 'hand-drawn') {40} else {0})
    foreach ($select in 'm','l') {
        Send-ArtKey $select
        [PaintKeys]::Drag($hwnd,$app.Id,$x-60,$y-60,120,120,($select -eq 'l'))
        Start-Sleep -Milliseconds 350
        Send-ArtKey 'v'
        [PaintKeys]::Drag($hwnd,$app.Id,$x+14,$y-14,28,14,$false)
        Start-Sleep -Milliseconds 750
        Assert-Enabled Undo
        Send-ArtKey '^z' 600
        Assert-Enabled Undo $false
        Send-ArtKey '^d'
        "Pointer selection $select and move passed"
    }
    return
}
if (!$RoundTrip) {
    foreach ($pair in @('m',$marquee),@('l','Lasso'),@('v','Move'),@('p','Pencil'),@('e','Eraser'),@('i','Eyedropper'),@('g','Fill'),@('b','Brush')) {
        Send-ArtKey $pair[0]
        $tool=if ($Native) {Get-SizingControl $paint Button $pair[1]} else {
            $items=$paint.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)
            $items | Where-Object {$_.Current.Name -eq $pair[1]} | Select-Object -First 1
        }

        $supported=$tool.GetSupportedPatterns().ProgrammaticName
        if ($supported -contains 'TogglePatternIdentifiers.Pattern') {
            $state=$tool.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState
            if ($state -ne 'On') {throw "Tool $($pair[1]) not selected"}
        } elseif ($supported -contains 'SelectionItemPatternIdentifiers.Pattern') {
            if (!$tool.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Current.IsSelected) {throw $pair[1]}
        } else {throw "Cannot check $($pair[1]) $supported"}
    }
    'Tool keys passed'
    Send-ArtKey '^t'
    Assert-Transform
    Send-ArtKey '+{RIGHT}'
    Send-ArtKey '+{LEFT}'
    Send-ArtKey '{ESC}'
    Assert-Enabled Undo $false
    Send-ArtKey '^t'
    Assert-Transform
    Send-ArtKey '{RIGHT}'
    Send-ArtKey '{ENTER}' 500
    Assert-Enabled Undo
    Send-ArtKey '^z' 350
    Assert-Enabled Redo
    Send-ArtKey '^+z' 350
    Assert-Enabled Undo
    Send-ArtKey '^z' 350
    Send-ArtKey '^y' 350
    Assert-Enabled Undo
    Send-ArtKey '^z' 350
    'Transform and history keys passed'
    Send-ArtKey 'v'
    Send-ArtKey '{RIGHT}' 450
    Assert-Enabled Undo
    Send-ArtKey '^z' 450
    Send-ArtKey 'b'
    Send-ArtKey '^a'
    Send-ArtKey '{DELETE}' 400
    Assert-Enabled Undo
    Send-ArtKey '^z' 400
    Send-ArtKey '^d'
    Send-ArtKey '^+i'
    Send-ArtKey '{DELETE}' 400
    Assert-Enabled Undo
    Send-ArtKey '^z' 350
    Send-ArtKey '^d'
    if ($mode -eq 'skeletal') {
        Send-ArtKey '^j' 450
        Assert-Enabled Undo
        Send-ArtKey '^z' 400
    }
    'Selection, Delete and applicable duplication keys passed'
    $clipboard=[Windows.Forms.Clipboard]::GetDataObject()
    if ($clipboard -and $clipboard.GetFormats($false).Count) {throw 'Clipboard must be empty for this test'}
    foreach ($shortcut in '^c','^+c','^x') {
        Write-Output "Clipboard $shortcut"
        $current=[Windows.Forms.Clipboard]::GetDataObject()
        if ($current -and $current.GetFormats($false).Count) {throw 'Clipboard changed'}
        Send-ArtKey $shortcut 950
        if ($Native) {
            $messages=$paint.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)
            if ($messages.Current.Name -match '^Error:') {throw ($messages.Current.Name -match '^Error:')}
        }
        if (![Windows.Forms.Clipboard]::ContainsImage()) {throw "No image after $shortcut"}
        if ($shortcut -eq '^x') {
            Assert-Enabled Undo
            Send-ArtKey '^z' 400
        }
        Send-ArtKey '^v' 750
        Assert-Transform
        Send-ArtKey '{ESC}'
        Assert-Enabled Undo $false
        [Windows.Forms.Clipboard]::Clear()
    }
    'Copy, copy merged, cut and paste passed'
}
function Choose-Png($path) {
    for ($i=0;$i -lt 50;$i++) {
        $handle=[PaintKeys]::GetForegroundWindow()
        if ([PaintKeys]::Own($app.Id) -and $handle -ne $hwnd) {
            $picker=[Windows.Automation.AutomationElement]::FromHandle($handle)
            if ($picker.Current.ClassName -ne '#32770') {Start-Sleep -Milliseconds 120;continue}
            Start-Sleep -Milliseconds 300
            if ([PaintKeys]::GetForegroundWindow() -ne $handle) {throw 'File picker focus lost'}
            [Windows.Forms.SendKeys]::SendWait('%n')
            Start-Sleep -Milliseconds 120
            if ([PaintKeys]::GetForegroundWindow() -ne $handle) {throw 'File picker focus lost'}
            if ($path -match '[+%\^~(){}\[\]]') {throw 'Test path contains SendKeys metacharacters'}
            [Windows.Forms.SendKeys]::SendWait('^a'+$path)
            Start-Sleep -Milliseconds 250
            if ([PaintKeys]::GetForegroundWindow() -ne $handle) {throw 'File picker focus lost'}
            [Windows.Forms.SendKeys]::SendWait('{ENTER}')
            Start-Sleep -Milliseconds 950
            return
        }
        Start-Sleep -Milliseconds 100
    }
    throw "File picker unavailable $($picker.Current.Name)"
}
$png=$copy+'.png'
try {
    Send-ArtKey '^+e' 600
    $dialog=if ($Native) {$paint} else {Find-SizingWindow 'Export art'}
    $button=Get-SizingControl $dialog Button Export
    $button.SetFocus()
    if (![PaintKeys]::Own($app.Id)) {throw 'Export focus lost'}
    [Windows.Forms.SendKeys]::SendWait(' ')
    Start-Sleep -Milliseconds 600
    Choose-Png $png
    $bmp=[Drawing.Bitmap]::new($png)
    try {
        $colors=[Collections.Generic.HashSet[int]]::new()
        for ($y=0;$y -lt $bmp.Height;$y+=2) {
            for ($x=0;$x -lt $bmp.Width;$x+=2) { [void]$colors.Add($bmp.GetPixel($x,$y).ToArgb()) }
        }
        if ($colors.Count -lt 2) {throw 'Empty PNG'}
        "Exported $($bmp.Width) x $($bmp.Height), $($colors.Count) sampled colours"
    } finally {$bmp.Dispose()}
    for ($i=0; $i -lt 30; $i++) {
        if ((Get-SizingControl $paint Button 'Import art').Current.IsEnabled) {break}
        Start-Sleep -Milliseconds 120
    }
    Assert-Enabled 'Import art'
    Start-Sleep -Milliseconds 900
    Send-ArtKey '^i' 800
    Choose-Png $png
    Assert-Transform
    Send-ArtKey '{ESC}'
    Assert-Enabled Undo $false
    'PNG export and import passed'
} finally {
    if (Test-Path -LiteralPath $png) {Remove-Item -LiteralPath $png}
}
