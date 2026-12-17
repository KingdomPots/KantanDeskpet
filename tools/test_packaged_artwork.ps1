# PowerShell 7, Windows desktop. Never edits a library pet.
# Use pwsh -STA on an idle English Windows desktop. -Native selects Studio.
# -Hotkeys requires an empty clipboard and includes a PNG round trip.
# -Gestures drives the pointer at default layout and scale. -RoundTrip runs file pickers only.
param([string]$PackageRoot = "$PSScriptRoot/../dist", [int]$Cycles = 10, [switch]$Native, [switch]$FromSource,
      [switch]$Pen, [switch]$Hotkeys, [switch]$Gestures, [switch]$RoundTrip, [string[]]$Modes = @('hand-drawn','skeletal'))
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/packaged_windows.ps1"
function Find-ArtButton($parent, $name) {
    for ($i=0;$i -lt 8;$i++) {
        $items = $parent.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)
        $controls = foreach ($item in $items) {
            if ($item.Current.ControlType.ProgrammaticName -in 'ControlType.Button','ControlType.CheckBox','ControlType.RadioButton') {
                if ($item.Current.Name -eq $name -and $item.Current.IsEnabled) { return $item }
                $item
            }
        }
        Start-Sleep -Milliseconds 120
    }
    throw "Missing $name in $($parent.Current.Name) with buttons $(($controls | ForEach-Object { $_.Current.Name }) -join ', ')"
}
function Invoke-Art($parent,$name) {
    $button = if ($Native -or $name -notin 'Lasso','Brush','Rectangular marquee','Move') { Get-SizingControl $parent Button $name } else { Find-ArtButton $parent $name }
    if ($Cycles -eq 1) { Write-Output "Invoke $name $($button.Current.Name) $($button.Current.ClassName)" }
    if ($Native -and $name -in 'Lasso','Brush','Marquee','Move') {
        $button.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Toggle()
    } elseif (!$Native -and $name -in 'Lasso','Brush','Rectangular marquee','Move') {
        $pattern = $null
        if ($button.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) { $pattern.Invoke() }
        elseif ($button.TryGetCurrentPattern([Windows.Automation.TogglePattern]::Pattern,[ref]$pattern)) { $pattern.Toggle() }
        else { $button.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select() }
    } else {
        $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    }
    Start-Sleep -Milliseconds 65
}
$relative = if ($Native) {'Kantan Deskpet Studio/Deskpet.Studio.exe'} else {'Kantan Deskpet/Kantan Deskpet.exe'}
$exe = if ($FromSource) { (Get-Command python -CommandType Application | Select-Object -First 1).Source } else {
    (Resolve-Path -LiteralPath (Join-Path $PackageRoot $relative)).ProviderPath
}
foreach ($mode in $Modes) {
    if ($mode -notin 'hand-drawn','skeletal') { throw 'Unknown test mode' }
    $name = "drawing-$([guid]::NewGuid()).deskpet"
    $copy = Join-Path ([IO.Path]::GetTempPath()) $name
    Copy-Item -LiteralPath "$PSScriptRoot/../production/fixtures/$mode.deskpet" -Destination $copy
    try {
        # A symmetric head makes a flip a no-op. Mark only the temporary fixture.
        if ($mode -eq 'skeletal') {
            $data = Get-Content -LiteralPath $copy -Raw | ConvertFrom-Json -AsHashtable
            foreach ($layers in $data.layers.Values) {
                foreach ($layer in $layers) {
                    $inputStream = [IO.MemoryStream]::new([Convert]::FromBase64String($layer.image))
                    $bmp = [Drawing.Bitmap]::new($inputStream)
                    $outputStream = [IO.MemoryStream]::new()
                    $bmp.SetPixel(2,3,[Drawing.Color]::Magenta)
                    $bmp.Save($outputStream,[Drawing.Imaging.ImageFormat]::Png)
                    $layer.image = [Convert]::ToBase64String($outputStream.ToArray())
                    $bmp.Dispose()
                    $inputStream.Dispose()
                    $outputStream.Dispose()
                }
            }
            $data | ConvertTo-Json -Depth 32 -Compress | Set-Content -LiteralPath $copy -Encoding utf8NoBOM
        }
        $arguments = if ($Native) { '"'+$copy+'"' } else { '--language en --edit "'+$copy+'"' }
        if ($FromSource) { $arguments = '-B "' + (Resolve-Path "$PSScriptRoot/../deskpet.py").ProviderPath + '" ' + $arguments }
        $app = Start-Process -FilePath $exe -ArgumentList $arguments -WindowStyle Hidden -PassThru
        $guard = [SizingWindows]::Guard($app,$Cycles)
        try {
            $main = Find-SizingWindow $(if ($Native) {'Deskpet Studio'} else {$name})
            Start-Sleep -Milliseconds 1100
            $main = Find-SizingWindow $(if ($Native) {'Deskpet Studio'} else {$name})
            $paint = $main
            if ($Native) {
                Start-Sleep -Milliseconds 1400
                $main = Find-SizingWindow 'Deskpet Studio'
                $b = Get-SizingControl $main Button 'Paint'
                Write-Output "$($main.Current.Name) $($b.Current.BoundingRectangle) enabled=$($b.Current.IsEnabled)"
                $b.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
                $paint = Find-SizingWindow 'Paint window'
            } elseif ($mode -eq 'skeletal') {
                Invoke-Art $main 'Edit artwork'
                $paint = Find-SizingWindow '· Paint'
            }
            Start-Sleep -Milliseconds 400
            $marquee = if ($Native) {'Marquee'} else {'Rectangular marquee'}
            $transform = if ($Native) {'Free transform'} else {'Free Transform'}
            if ($Pen -or $Hotkeys -or $Gestures -or $RoundTrip) {
                & "$PSScriptRoot/test_paint_keys.ps1"
                continue
            }
            foreach ($i in 1..$Cycles) {
                foreach ($tool in $marquee,'Lasso','Move','Brush') { Invoke-Art $paint $tool }
                Invoke-Art $paint $transform
                Invoke-Art $paint 'Cancel'
                Invoke-Art $paint $transform
                Invoke-Art $paint 'Flip horizontally'
                Invoke-Art $paint 'Apply'
                Invoke-Art $paint 'Undo'
                Invoke-Art $paint 'Redo'
                Invoke-Art $paint 'Undo'
                if ($Native) {
                    Invoke-Art $paint 'Export art'
                    Start-Sleep -Milliseconds 300
                    Invoke-Art $paint 'Cancel'
                    Start-Sleep -Milliseconds 250
                } else {
                    Invoke-Art $paint 'Export art'
                    $dialog = Find-SizingWindow 'Export art'
                    Invoke-Art $dialog 'Cancel'
                }
            }
            if ($app.HasExited) { throw 'Unexpected termination' }
            "$mode passed $Cycles cycles in $relative"
        } finally {
            $guard.Dispose()
            if (!$app.HasExited) { $app.Kill(); $app.WaitForExit() }
        }
    } finally {
        Remove-Item -LiteralPath $copy -Force
    }
}
