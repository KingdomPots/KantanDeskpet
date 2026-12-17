param([switch]$Run, [string]$PortableOutput)
$ErrorActionPreference = 'Stop'
if ($PortableOutput) {
    $studioOutput = [IO.Path]::GetFullPath($PortableOutput)
    $playerOutput = Join-Path $studioOutput 'player'
}
else {
    $studioOutput = Join-Path $PSScriptRoot 'artifacts/studio'
    $playerOutput = Join-Path $PSScriptRoot 'artifacts/player'
}
Push-Location $PSScriptRoot
try {
    dotnet run --project Checks/Deskpet.Checks.csproj -- "$PSScriptRoot/fixtures"
    if ($LASTEXITCODE -ne 0) { throw 'Compatibility checks failed.' }
    dotnet publish Player/Deskpet.Player.csproj -c Release -r win-x64 --self-contained -o $playerOutput
    if ($LASTEXITCODE -ne 0) { throw 'Player publish failed.' }
    dotnet publish Studio/Deskpet.Studio.csproj -c Release -r win-x64 --self-contained -o $studioOutput
    if ($LASTEXITCODE -ne 0) { throw 'Studio publish failed.' }
    if ($Run) { & (Join-Path $studioOutput 'Deskpet.Studio.exe') }
} finally {
    Pop-Location
}
