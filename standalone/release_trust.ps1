# Shared signature gate. This script never changes Windows trust policy.
function Assert-KE2TrustedBinary {
    param([Parameter(Mandatory)][string]$Path)
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid) {
        throw "Untrusted executable dependency: $Path ($($signature.Status))"
    }
    return $signature
}
function Get-KE2NativeFiles {
    param([Parameter(Mandatory)][string]$RuntimeDirectory)
    return @(Get-ChildItem -LiteralPath $RuntimeDirectory -Recurse -File -Force |
        Where-Object { $_.Extension.ToLowerInvariant() -in @('.exe','.dll','.pyd') })
}
function Assert-KE2TrustedRelease {
    param([Parameter(Mandatory)][string]$RuntimeDirectory)
    $entry = Join-Path $RuntimeDirectory 'KE2Feed.exe'
    if (!(Test-Path -LiteralPath $entry -PathType Leaf)) {
        throw "Missing release entry point: $entry"
    }
    $files = @(Get-KE2NativeFiles -RuntimeDirectory $RuntimeDirectory)
    foreach ($file in $files) {
        Assert-KE2TrustedBinary -Path $file.FullName | Out-Null
    }
    return $files
}
