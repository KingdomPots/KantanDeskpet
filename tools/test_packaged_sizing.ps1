# Run with PowerShell 7 on a Windows desktop. Only edit a disposable project.
param([string]$PackageRoot = "$PSScriptRoot/../dist", [int]$Cycles = 2, [switch]$FromSource)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/packaged_windows.ps1"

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
