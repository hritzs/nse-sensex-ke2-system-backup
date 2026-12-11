param([string]$Python = "$PSScriptRoot\\.buildenv\\Scripts\\python.exe")
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
& $Python (Join-Path $PSScriptRoot 'prepare_ke2_build.py')
if ($LASTEXITCODE) { throw 'KE2 resource preparation failed' }
& $Python -m PyInstaller --noconfirm --workpath "$env:LOCALAPPDATA\\WhiteGammaBuild\\ke2-only" --distpath (Join-Path $projectRoot 'dist\\ke2-only') (Join-Path $PSScriptRoot 'KE2Feed.spec')
if ($LASTEXITCODE) { throw 'KE2 executable build failed' }
