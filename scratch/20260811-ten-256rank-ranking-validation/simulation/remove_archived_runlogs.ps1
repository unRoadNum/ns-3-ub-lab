$ErrorActionPreference = "Stop"
$packageRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$caseRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "mtp8-evidence\cases")).Path
$runlogs = @(Get-ChildItem -LiteralPath $caseRoot -Directory -Recurse | Where-Object { $_.Name -eq "runlog" })
if ($runlogs.Count -notin @(0, 100)) {
    throw "Expected 0 or 100 archived runlog directories, found $($runlogs.Count)"
}
foreach ($runlog in $runlogs) {
    $resolved = (Resolve-Path -LiteralPath $runlog.FullName).Path
    if (-not $resolved.StartsWith($caseRoot + [IO.Path]::DirectorySeparatorChar)) {
        throw "Refusing target outside archived cases root: $resolved"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}

$metricsPath = Join-Path $PSScriptRoot "mtp8-evidence\case_completion_metrics.csv"
if (Test-Path -LiteralPath $metricsPath -PathType Leaf) {
    $metrics = @(Import-Csv -LiteralPath $metricsPath)
    foreach ($row in $metrics) {
        $row.tasktrace_file_count = 0
        $row.tasktrace_total_bytes = 0
        if (-not ($row.PSObject.Properties.Name -contains "tasktrace_archived")) {
            $row | Add-Member -NotePropertyName tasktrace_archived -NotePropertyValue $false
        } else {
            $row.tasktrace_archived = $false
        }
    }
    $metrics | Export-Csv -LiteralPath $metricsPath -NoTypeInformation -Encoding UTF8
}

$manifestPath = Join-Path $PSScriptRoot "mtp8-evidence\archive_manifest.csv"
if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
    $manifest = @(Import-Csv -LiteralPath $manifestPath)
    $manifest = @($manifest | Where-Object {
        $_.archive_relative_path -notmatch "(?i)(^|[\\/])runlog([\\/])"
    })
    $manifest | Export-Csv -LiteralPath $manifestPath -NoTypeInformation -Encoding UTF8
}

Write-Host "Removed archived runlog directories: $($runlogs.Count)"
Write-Host "Updated MTP8 evidence indexes to exclude TaskTrace files"
