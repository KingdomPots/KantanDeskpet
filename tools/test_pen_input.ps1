# Use test_packaged_artwork.ps1 -Pen from an idle English Windows x64 desktop.
# The editor must use default docking. Only the test process can receive strokes.
if (!('DeskpetTestPen' -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Threading;

public static class DeskpetTestPen {
    // x64 POINTER_TYPE_INFO with a POINTER_PEN_INFO union member.
    [StructLayout(LayoutKind.Explicit, Size=152)]
    struct Pen {
        [FieldOffset(0)] public uint type;
        [FieldOffset(8)] public uint pointerType;
        [FieldOffset(12)] public uint id;
        [FieldOffset(20)] public uint flags;
        [FieldOffset(40)] public int x;
        [FieldOffset(44)] public int y;
        [FieldOffset(108)] public uint mask;
        [FieldOffset(112)] public uint pressure;
    }
    [DllImport("user32.dll", SetLastError=true)] static extern IntPtr CreateSyntheticPointerDevice(uint type,uint count,uint mode);
    [DllImport("user32.dll", SetLastError=true)] static extern bool InjectSyntheticPointerInput(IntPtr device,ref Pen pen,uint count);
    [DllImport("user32.dll")] static extern void DestroySyntheticPointerDevice(IntPtr device);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(long point);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
    public static void Stroke(IntPtr hwnd,int pid,int x,int y,int dx,int dy,bool triangle,int pressure) {
        if(IntPtr.Size!=8) throw new PlatformNotSupportedException();
        IntPtr device=CreateSyntheticPointerDevice(3,1,3);
        if(device==IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
        try {
            for(int i=-1;i<=14;i++){
                int n=Math.Clamp(i,0,12);
                int a=x+dx*(triangle?Math.Min(n,6)*2:n)/12;
                int b=y+dy*(triangle?Math.Max(n-6,0)*2:n)/12;
                GetWindowThreadProcessId(WindowFromPoint(((long)b<<32)|(uint)a),out int owner);
                if(hwnd!=GetForegroundWindow() || pid!=owner)throw new InvalidOperationException("Pen outside test window");
                var p=new Pen { type=3,pointerType=3,id=1,x=a,y=b,mask=1,
                    flags=i<0?0x20002u:i==0?0x10016u:i==13?0x40002u:i==14?0x20000u:0x20016u,
                    pressure=i<0||i>=13?0u:(uint)pressure };
                if(!InjectSyntheticPointerInput(device,ref p,1)) throw new Win32Exception(Marshal.GetLastWin32Error());
                Thread.Sleep(i<0 || triangle ? 32 : 4);
            }
        } finally {DestroySyntheticPointerDevice(device);}
    }
}
"@
}
$rect=$paint.Current.BoundingRectangle
$x=[int]($rect.X+$rect.Width/2)+$(if ($Native) {106} elseif ($mode -eq 'hand-drawn') {85} else {0})
$y=[int]($rect.Y+$rect.Height/2)-$(if (!$Native -and $mode -eq 'hand-drawn') {40} else {0})
function Stroke-Pen($left,$top,$dx,$dy,$triangle=$false,$pressure=800) {
    Focus-Paint
    [DeskpetTestPen]::Stroke($hwnd,$app.Id,$left,$top,$dx,$dy,$triangle,$pressure)
    Start-Sleep -Milliseconds 500
}
function Read-Column {
    $bitmap=[Drawing.Bitmap]::new(1,180)
    $g=[Drawing.Graphics]::FromImage($bitmap)
    try {
        if ([PaintKeys]::GetForegroundWindow() -ne $hwnd) {throw 'Paint lost focus'}
        $g.CopyFromScreen($x,$y-90,0,0,$bitmap.Size)
        for ($i=0;$i -lt 180;$i++) {$bitmap.GetPixel(0,$i).ToArgb()}
    } finally {$g.Dispose();$bitmap.Dispose()}
}
foreach ($key in 'b','e') {
    Send-ArtKey $key
    $size=Get-SizingControl $paint Slider Size
    $size.GetCurrentPattern([Windows.Automation.RangeValuePattern]::Pattern).SetValue(16)
    Start-Sleep -Milliseconds 250
    $widths=foreach($force in 100,1000) {
        $before=Read-Column
        Stroke-Pen ($x-44) $y 88 0 $false $force
        if (!(Get-SizingControl $paint Button Undo).Current.IsEnabled) {
            $items=$paint.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)
            throw "No $key edit at $force. $($paint.Current.Name) $($items.Current.Name -join ', ')"
        }
        $after=Read-Column
        $count=0
        for ($i=0;$i -lt 180;$i++) {if($before[$i] -ne $after[$i]){$count++}}
        Send-ArtKey '^z' 600
        Assert-Enabled Undo $false
        $count
    }
    "Pen $key changed screen rows (light, firm) $widths"
    if (!$widths[0] -or $widths[1] -lt 1.5*$widths[0]) {throw "Pressure did not change $key width"}
}
foreach ($tool in 'm','l') {
    Send-ArtKey $tool
    $before=Read-Column
    Stroke-Pen ($x-60) ($y-60) 120 120 ($tool -eq 'l')
    $selected=Read-Column
    # Both shapes have a top edge 60 screen pixels above the centre.
    # Allow for snapping to the artwork grid at high zoom.
    if (!(10..50 | Where-Object {$before[$_] -ne $selected[$_]})) {throw "Missing $tool selection outline"}
    Assert-Enabled Undo $false
    Send-ArtKey 'v'
    Stroke-Pen ($x+14) ($y-14) 25 10
    Assert-Enabled Undo
    Send-ArtKey '^z' 600
    Send-ArtKey '^d'
    "Pen $tool and Move passed"
}
Send-ArtKey 'm'
Stroke-Pen ($x-60) ($y-60) 120 120
Send-ArtKey '^t' 400
Assert-Transform
Stroke-Pen ($x+20) $y 20 10
Send-ArtKey '{ENTER}' 600
Assert-Enabled Undo
Send-ArtKey '^z' 500
Assert-Enabled Undo $false
'Pen Free Transform and undo passed'
