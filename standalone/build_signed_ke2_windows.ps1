param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Fa-f0-9]{40}$')][string]$CertificateThumbprint,
    [Parameter(Mandatory)][uri]$TimestampUrl,
    [ValidateSet('CurrentUser','LocalMachine')][string]$CertificateStore = 'CurrentUser',
    [string]$SignTool,
    [string]$Python = "$PSScriptRoot\.buildenv\Scripts\python.exe"
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'release_trust.ps1')
$projectRoot = Split-Path -Parent $PSScriptRoot
if (!$TimestampUrl.IsAbsoluteUri -or $TimestampUrl.Scheme -notin @('http','https')) { throw 'Use an HTTP(S) timestamp service' }
$certificate = Get-Item -LiteralPath ("Cert:\"+$CertificateStore+"\My\"+$CertificateThumbprint)
if (!$certificate.HasPrivateKey) { throw 'The signing identity has no accessible private key' }
if ($certificate.NotBefore -gt (Get-Date) -or $certificate.NotAfter -lt (Get-Date)) {
    throw 'The signing certificate is outside its validity period'
}
$enhancedKeyUsages = @($certificate.Extensions |
    Where-Object { $_.Oid.Value -eq '2.5.29.37' } |
    ForEach-Object { $_.EnhancedKeyUsages | ForEach-Object { $_.Value } })
if ('1.3.6.1.5.5.7.3.3' -notin $enhancedKeyUsages) {
    throw 'The certificate is not authorized for code signing'
}
$chain = New-Object System.Security.Cryptography.X509Certificates.X509Chain
try {
    if (!$chain.Build($certificate)) { throw 'The signing certificate chain is not trusted' }
} finally { $chain.Dispose() }
if (!$SignTool) {
    $command = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($command) { $SignTool = $command.Source }
    else {
        $sdk = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Windows Kits\10\bin'
        $SignTool = Get-ChildItem -Path (Join-Path $sdk '*\x64\signtool.exe') -File |
            Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
    }
}
if (!$SignTool) { throw 'Install the Windows SDK Signing Tools before creating a signed release' }
Assert-KE2TrustedBinary -Path $SignTool | Out-Null
if (!(Test-Path -LiteralPath $Python -PathType Leaf)) { throw 'Pinned Windows build Python is missing' }

$releaseRoot = Join-Path $projectRoot 'dist\ke2-signed'
$buildName = (Get-Date -Format 'yyyyMMdd-HHmmss')+'-'+[guid]::NewGuid().ToString('N').Substring(0,8)
$buildRoot = Join-Path $releaseRoot $buildName
New-Item -ItemType Directory -Path $buildRoot -Force | Out-Null
$oldLayout = $env:KE2_BUILD_LAYOUT
try {
    $env:KE2_BUILD_LAYOUT = 'onedir'
    & $Python (Join-Path $PSScriptRoot 'prepare_ke2_build.py')
    if ($LASTEXITCODE) { throw 'KE2 resource preparation failed' }
    & $Python -m PyInstaller --noconfirm --workpath "$env:LOCALAPPDATA\WhiteGammaBuild\ke2-signed" --distpath $buildRoot (Join-Path $PSScriptRoot 'KE2Feed.spec')
    if ($LASTEXITCODE) { throw 'KE2 release build failed' }
} finally {
    if ($null -eq $oldLayout) { Remove-Item Env:\KE2_BUILD_LAYOUT -ErrorAction SilentlyContinue }
    else { $env:KE2_BUILD_LAYOUT = $oldLayout }
}
$runtime = Join-Path $buildRoot 'KE2Feed'
$exe = Join-Path $runtime 'KE2Feed.exe'
$buildCheck = Join-Path $buildRoot 'BUILD_VERIFICATION_BEFORE_SIGNING.json'
& $Python (Join-Path $PSScriptRoot 'verify_ke2_build.py') --exe $exe --output $buildCheck
if ($LASTEXITCODE) { throw 'KE2 resource/module verification failed' }
Copy-Item -LiteralPath (Join-Path $runtime '_internal\standalone_assets\native\ke2_feed.dll') -Destination (Join-Path $runtime 'ke2_feed.dll')
Copy-Item -LiteralPath (Join-Path $projectRoot 'KE2_ONLY_WINDOWS.md') -Destination (Join-Path $runtime 'README.md')
Copy-Item -LiteralPath (Join-Path $projectRoot 'dist\ke2-only\THIRD_PARTY_LICENSES.zip') -Destination (Join-Path $runtime 'THIRD_PARTY_LICENSES.zip')

$signingRecords = @()
foreach ($file in @(Get-KE2NativeFiles -RuntimeDirectory $runtime)) {
    $signature = Get-AuthenticodeSignature -LiteralPath $file.FullName
    $signedHere = $false
    if ($signature.Status -eq [System.Management.Automation.SignatureStatus]::NotSigned) {
        $arguments = @('sign','/sha1',$CertificateThumbprint,'/s','My','/fd','SHA256',
                       '/tr',$TimestampUrl.AbsoluteUri,'/td','SHA256')
        if ($CertificateStore -eq 'LocalMachine') { $arguments += '/sm' }
        & $SignTool @arguments $file.FullName
        if ($LASTEXITCODE) { throw "Signing failed: $($file.FullName)" }
        $signedHere = $true
    } elseif ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid) {
        throw "Existing signature failed verification; file will not be re-signed: $($file.FullName)"
    }
    $verified = Assert-KE2TrustedBinary -Path $file.FullName
    & $SignTool verify /pa /all /v $file.FullName
    if ($LASTEXITCODE) { throw "Authenticode verification failed: $($file.FullName)" }
    if ($signedHere -and $verified.SignerCertificate.Thumbprint -ne $CertificateThumbprint) {
        throw "Unexpected signing identity: $($file.FullName)"
    }
    $signingRecords += [pscustomobject]@{
        File=$file.FullName.Substring($runtime.Length+1)
        SHA256=(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        SignerThumbprint=$verified.SignerCertificate.Thumbprint
    }
}
Assert-KE2TrustedRelease -RuntimeDirectory $runtime | Out-Null
$receipt = [ordered]@{
    Product='KE2Feed';BuiltAt=(Get-Date).ToUniversalTime().ToString('o')
    SimulationIncluded=$false;AllNativeSignaturesValid=$true
    RuntimeTestPassed=$false;Files=$signingRecords
}
$receipt | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $runtime 'SIGNATURE_VERIFICATION.json') -Encoding UTF8
$checksumLines = @(Get-ChildItem -LiteralPath $runtime -Recurse -File -Force |
    ForEach-Object { (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash+'  '+$_.FullName.Substring($runtime.Length+1) })
$checksumLines | Set-Content -LiteralPath (Join-Path $runtime 'SHA256SUMS.txt') -Encoding UTF8
$archive = Join-Path $buildRoot 'KE2Feed-Windows-signed.zip'
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($runtime,$archive,[System.IO.Compression.CompressionLevel]::Optimal,$true)
[ordered]@{Archive=$archive;RuntimeDirectory=$runtime;SHA256=(Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash;RuntimeTestPassed=$false} |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $releaseRoot 'latest-signed-release.json') -Encoding UTF8
Write-Output ("SIGNED_RELEASE="+$archive)
