$ErrorActionPreference = 'Stop'

function Find-InnoCompiler {
    $command = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $programRoots = @(
        [Environment]::GetFolderPath('LocalApplicationData') + '\Programs'
        (Join-Path $env:USERPROFILE 'AppData\Local\Programs')
        ${env:ProgramFiles(x86)}
        $env:ProgramFiles
    )
    foreach ($root in $programRoots) {
        if (!$root) { continue }
        $compiler = Join-Path $root 'Inno Setup 6\ISCC.exe'
        if (Test-Path -LiteralPath $compiler -PathType Leaf) { return $compiler }
    }
    throw 'Inno Setup 6 is required. Install it or add ISCC.exe to PATH.'
}

Push-Location (Join-Path $PSScriptRoot '..')
try {
    $dist = Join-Path (Get-Location).Path 'dist'
    $compiler = Find-InnoCompiler
    $version = python -c 'from app_metadata import VERSION; print(VERSION)'
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the Deskpet version from app_metadata.py.' }

    Write-Host 'Building Kantan Deskpet portable...'
    python -m PyInstaller --noconfirm 'Kantan Deskpet.spec'
    if ($LASTEXITCODE -ne 0) { throw 'Kantan Deskpet portable build failed.' }

    Write-Host 'Building Kantan Deskpet Studio portable...'
    & './production/Build.ps1' -PortableOutput (Join-Path $dist 'Kantan Deskpet Studio')

    Write-Host 'Building the two Windows installers...'
    & $compiler /Qp 'Kantan Deskpet.iss'
    if ($LASTEXITCODE -ne 0) { throw 'Kantan Deskpet installer build failed.' }
    & $compiler /Qp /DStudioOnly 'Kantan Deskpet.iss'
    if ($LASTEXITCODE -ne 0) { throw 'Kantan Deskpet Studio installer build failed.' }

    $installers = @(
        "Kantan Deskpet $version Windows x64 Setup.exe"
        "Kantan Deskpet Studio $version Windows x64 Setup.exe"
    )
    $sha256 = [Security.Cryptography.SHA256]::Create()
    try {
        $checksums = foreach ($installer in $installers) {
            $stream = [IO.File]::OpenRead((Join-Path $dist $installer))
            try {
                $hash = [BitConverter]::ToString($sha256.ComputeHash($stream)).Replace('-', '')
                "$hash  $installer"
            }
            finally {
                $stream.Dispose()
            }
        }
    }
    finally {
        $sha256.Dispose()
    }
    $checksums | Set-Content -Encoding Ascii -LiteralPath (Join-Path $dist "SHA256-$version.txt")

    Write-Host "Build complete in $dist"
    Write-Host '  Kantan Deskpet\Kantan Deskpet.exe'
    Write-Host '  Kantan Deskpet Studio\Deskpet.Studio.exe'
    $installers | ForEach-Object { Write-Host "  $_" }
}
finally {
    Pop-Location
}
