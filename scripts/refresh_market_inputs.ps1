param([switch]$MastersOnly, [string]$OutputRoot, [string]$ShareRoot)
# Copy authoritative feed/reference inputs; never stop or restart services.
$ErrorActionPreference = 'Stop'
$root = if ($OutputRoot) { $OutputRoot } else { Split-Path -Parent $PSScriptRoot }
$share = if ($ShareRoot) { $ShareRoot } elseif ($env:KE2_INPUT_SHARE) { $env:KE2_INPUT_SHARE } else { '\\172.16.1.85\Shared' }
function Copy-VerifiedOnce([string]$source, [string]$target) {
    $before = Get-Item -LiteralPath $source
    $parent = Split-Path -Parent $target
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    $temp = $target + '.incoming-' + $PID
    try {
        Copy-Item -LiteralPath $source -Destination $temp
        $after = Get-Item -LiteralPath $source
        if ($before.Length -ne $after.Length -or $before.LastWriteTimeUtc -ne $after.LastWriteTimeUtc) {
            throw "Source changed during copy: $source"
        }
        if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ne (Get-FileHash -LiteralPath $temp -Algorithm SHA256).Hash) {
            throw "Checksum mismatch: $source"
        }
        Move-Item -LiteralPath $temp -Destination $target -Force
        Write-Output ('VERIFIED_INPUT=' + $target)
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp }
    }
}
function Record-Fallback([string]$message) {
    Write-Warning $message
    $marker = Join-Path $root 'input_fallbacks.txt'
    [IO.File]::AppendAllText($marker, $message + [Environment]::NewLine,
        (New-Object Text.UTF8Encoding($false)))
}
function Copy-Verified([string]$source, [string]$target, [switch]$DatedSource) {
    $script:LastCopyUsedFallback = $false
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            # Preserve a newer cached input if the share temporarily regresses.
            if (!$DatedSource -and (Test-Path -LiteralPath $target -PathType Leaf) -and
                (Get-Item -LiteralPath $target).LastWriteTimeUtc -gt
                (Get-Item -LiteralPath $source).LastWriteTimeUtc) {
                $script:LastCopyUsedFallback = $true
                Record-Fallback "Source is older than cached input: $source. Retaining $target; will retry."
                return
            }
            Copy-VerifiedOnce $source $target
            return
        } catch {
            Write-Warning "Copy failed: $source. Attempt $attempt/3. $($_.Exception.Message)"
            if ($attempt -lt 3) { Start-Sleep -Seconds 5 }
        }
    }
    if (Test-Path -LiteralPath $target -PathType Leaf) {
        $script:LastCopyUsedFallback = $true
        Record-Fallback "Source unavailable after three attempts: $source. Using previous validated input $target; will retry."
        return
    }
    throw "Input unavailable after three attempts and no validated fallback exists: $source"
}
Copy-Verified (Join-Path $share 'GreekTokens.csv') (Join-Path $root 'data\reference_import\GreekTokens.csv')
Copy-Verified (Join-Path $share 'BSEIndexTokens.csv') (Join-Path $root 'data\reference_import\BSEIndexTokens.csv')
if ($MastersOnly) { return }
$daily = Join-Path $share 'Hardik\Project_Codes\GammaShortDailyProcess'
Copy-Verified (Join-Path $daily 'GammaShortDailydata.csv') (Join-Path $root 'data\gamma_inputs\GammaShortDailydata.csv')
Copy-Verified (Join-Path $share 'EventDates.xlsx') (Join-Path $root 'data\gamma_inputs\EventDates.xlsx')
$lut = Join-Path $share 'GammaShortData\GammaShort\LUTS_r46V2_cwnw_adj007_005_T13_5_2_2_6'
foreach ($name in @('LUT_0916.csv','LUT_0917.csv','LUT_0918.csv','LUT_0919.csv','LUT_0920_Onwards.csv','NW_LUT.csv')) {
    Copy-Verified (Join-Path $lut $name) (Join-Path $root ('live_lut\final_r46V2\' + $name))
}

# Previous available trading-day references. Dates come from filenames, not
# filesystem order; never label an older file as today's exchange data.
$bhav = @()
$previousBhav = @()
$previousManifest = Join-Path $root 'data\reference_import\BHAVCOPY_SOURCES.json'
if (Test-Path -LiteralPath $previousManifest) {
    $previousBhav = Get-Content -Raw -LiteralPath $previousManifest | ConvertFrom-Json
}
foreach ($item in @(
    @('NSEfobhav','NSEfo','shared\bod_bhavcopy\nse-fo'),
    @('BSEfobhav','BSEfo','shared\bod_bhavcopy\bse-fo'),
    @('NSEcmbhav','NSEcm','shared\cm_bhavcopy')
)) {
    $directory = Join-Path $share ('Hardik\Bhavcopy\' + $item[0])
    $pattern = '^' + $item[1] + '(\d{2}[A-Za-z]{3}\d{4})bhav\.csv$'
    $target = Join-Path $root ($item[2] + '\current.csv')
    $latest = $null
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            $latest = Get-ChildItem -LiteralPath $directory -File |
                ForEach-Object {
                    if ($_.Name -match $pattern) {
                        $date = [datetime]::ParseExact($Matches[1], 'ddMMMyyyy',
                            [Globalization.CultureInfo]::InvariantCulture)
                        if ($date.Date -lt [datetime]::Today) {
                            [PSCustomObject]@{ File = $_; TradeDate = $date }
                        }
                    }
                } | Sort-Object TradeDate -Descending | Select-Object -First 1
            if (!$latest) { throw "No previous available bhavcopy in $directory" }
            break
        } catch {
            Write-Warning "Bhavcopy discovery failed: $directory. Attempt $attempt/3. $($_.Exception.Message)"
            if ($attempt -lt 3) { Start-Sleep -Seconds 5 }
            elseif (!(Test-Path -LiteralPath $target -PathType Leaf)) { throw }
        }
    }
    if (!$latest) {
        Record-Fallback "Bhavcopy unavailable after three attempts: $directory. Using previous validated $target; will retry."
        $old = @($previousBhav | Where-Object { $_.Segment -eq $item[1] })
        foreach ($record in $old) { $record.Target = $target }
        $bhav += $old
        continue
    }
    $old = @($previousBhav | Where-Object { $_.Segment -eq $item[1] })
    if ($old.Count -gt 0 -and $old[0].TradeDate -gt $latest.TradeDate.ToString('yyyy-MM-dd')) {
        Record-Fallback "Share bhavcopy is older than cached trading date for $($item[1]); retaining $target and retrying."
        foreach ($record in $old) { $record.Target = $target }
        $bhav += $old
        continue
    }
    Copy-Verified $latest.File.FullName $target -DatedSource
    if ($script:LastCopyUsedFallback) {
        $old = @($previousBhav | Where-Object { $_.Segment -eq $item[1] })
        foreach ($record in $old) { $record.Target = $target }
        $bhav += $old
    } else {
        $bhav += [PSCustomObject]@{ Segment=$item[1]; Source=$latest.File.FullName;
            TradeDate=$latest.TradeDate.ToString('yyyy-MM-dd'); Target=$target }
    }
}
ConvertTo-Json -InputObject @($bhav) | Set-Content -LiteralPath (Join-Path $root 'data\reference_import\BHAVCOPY_SOURCES.json') -Encoding UTF8
