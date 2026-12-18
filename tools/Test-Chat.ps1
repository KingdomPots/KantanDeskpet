# Launch the same saved sample in both portable editions, without opening an editor.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$sample = Join-Path $root 'production\fixtures\hand-drawn.deskpet'
$standard = Join-Path $root 'dist\Kantan Deskpet\Kantan Deskpet.exe'
$studio = Join-Path $root 'dist\Kantan Deskpet Studio\player\Deskpet.Player.exe'
foreach ($file in @($sample, $standard, $studio)) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing $file. Run Build.bat first." }
}

# WPF and Qt both take logical desktop coordinates on the primary display.
Add-Type -AssemblyName PresentationFramework
$area = [System.Windows.SystemParameters]::WorkArea
$y = [int]($area.Top + [Math]::Max(0, ($area.Height - 300) / 2))
$offset = [int][Math]::Max(165, $area.Width / 4)
$center = [int]($area.Left + $area.Width / 2)
foreach ($exe in @($standard, $studio)) {
    $x = $center - 120 + $(if ($exe -eq $standard) { -$offset } else { $offset })
    $arguments = '"{0}" --stay --position {1},{2} --chat' -f $sample, $x, $y
    $process = Start-Process -FilePath $exe -ArgumentList $arguments -WorkingDirectory (Split-Path -Parent $exe) -PassThru
    Write-Host "Started $($process.ProcessName) (PID $($process.Id)) at $x,$y"
}
