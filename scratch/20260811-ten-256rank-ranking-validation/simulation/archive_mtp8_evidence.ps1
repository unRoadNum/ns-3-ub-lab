param(
    [string]$PackageRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$Destination = (Join-Path $PSScriptRoot "mtp8-evidence")
)

$ErrorActionPreference = "Stop"
$PackageRoot = (Resolve-Path -LiteralPath $PackageRoot).Path
$SourceCases = Join-Path $PackageRoot "cases"
$SourceResults = Join-Path $PackageRoot "simulation\ub-run-results-mtp8"
$Destination = [System.IO.Path]::GetFullPath($Destination)

if (-not (Test-Path -LiteralPath $SourceCases -PathType Container)) {
    throw "Missing cases directory: $SourceCases"
}
if (-not (Test-Path -LiteralPath $SourceResults -PathType Container)) {
    throw "Missing MTP8 result directory: $SourceResults"
}
if (Test-Path -LiteralPath $Destination) {
    throw "Destination already exists; refusing to overwrite: $Destination"
}

$caseDirs = @(Get-ChildItem -LiteralPath $SourceCases -Directory | Sort-Object Name)
if ($caseDirs.Count -ne 100) {
    throw "Expected 100 case directories, found $($caseDirs.Count)"
}

New-Item -ItemType Directory -Path $Destination -Force | Out-Null
$archiveCases = Join-Path $Destination "cases"
New-Item -ItemType Directory -Path $archiveCases -Force | Out-Null

$metrics = [System.Collections.Generic.List[object]]::new()
$manifest = [System.Collections.Generic.List[object]]::new()

function Add-ManifestFile {
    param(
        [string]$Source,
        [string]$Archived
    )
    if (-not (Test-Path -LiteralPath $Archived -PathType Leaf)) {
        return
    }
    $item = Get-Item -LiteralPath $Archived
    $manifest.Add([pscustomobject]@{
        source_relative_path = $Source.Substring($PackageRoot.Length + 1).Replace("\\", "/")
        archive_relative_path = $Archived.Substring($Destination.Length + 1).Replace("\\", "/")
        bytes = [int64]$item.Length
    })
}

foreach ($caseDir in $caseDirs) {
    $caseId = $caseDir.Name
    $sourceCase = $caseDir.FullName
    $destCase = Join-Path $archiveCases $caseId
    $destOutput = Join-Path $destCase "output"
    $destRunner = Join-Path $destCase "runner"
    New-Item -ItemType Directory -Path $destOutput, $destRunner -Force | Out-Null

    $statusSource = Join-Path $SourceResults "$caseId\status.json"
    if (-not (Test-Path -LiteralPath $statusSource -PathType Leaf)) {
        throw "Missing status.json for $caseId"
    }
    $status = Get-Content -LiteralPath $statusSource -Raw | ConvertFrom-Json
    Copy-Item -LiteralPath $statusSource -Destination (Join-Path $destRunner "status.json")
    Add-ManifestFile -Source $statusSource -Archived (Join-Path $destRunner "status.json")

    $runnerSourceDir = Join-Path $SourceResults $caseId
    foreach ($runnerFile in @(Get-ChildItem -LiteralPath $runnerSourceDir -File)) {
        if ($runnerFile.Name -eq "status.json") { continue }
        $runnerDest = Join-Path $destRunner $runnerFile.Name
        Copy-Item -LiteralPath $runnerFile.FullName -Destination $runnerDest
        Add-ManifestFile -Source $runnerFile.FullName -Archived $runnerDest
    }

    $taskSource = Join-Path $sourceCase "output\task_statistics.csv"
    $throughputSource = Join-Path $sourceCase "output\throughput.csv"
    $taskDest = Join-Path $destOutput "task_statistics.csv"
    $throughputDest = Join-Path $destOutput "throughput.csv"
    if (Test-Path -LiteralPath $taskSource -PathType Leaf) {
        Copy-Item -LiteralPath $taskSource -Destination $taskDest
        Add-ManifestFile -Source $taskSource -Archived $taskDest
    }
    if (Test-Path -LiteralPath $throughputSource -PathType Leaf) {
        Copy-Item -LiteralPath $throughputSource -Destination $throughputDest
        Add-ManifestFile -Source $throughputSource -Archived $throughputDest
    }

    $taskRows = @()
    $completionUs = $null
    if (Test-Path -LiteralPath $taskSource -PathType Leaf) {
        $taskRows = @(Import-Csv -LiteralPath $taskSource)
        $completionValues = @($taskRows | ForEach-Object {
            $value = $_.'taskCompletesTime(us)'
            if ($null -ne $value -and "$value" -ne "") { [double]$value }
        })
        if ($completionValues.Count -gt 0) {
            $completionUs = ($completionValues | Measure-Object -Maximum).Maximum
        }
    }

    $statusValue = "$($status.status)"
    $delay = "10ns"
    if ($status.PSObject.Properties.Name -contains "dependency_visibility_delay" -and
        "$($status.dependency_visibility_delay)" -ne "") {
        $delay = "$($status.dependency_visibility_delay)"
    }
    $metrics.Add([pscustomobject]@{
        case_id = $caseId
        status = $statusValue
        return_code = $status.return_code
        mtp_threads = $status.mtp_threads
        dependency_visibility_delay = $delay
        ub_run_wallclock_seconds = $status.ub_run_wallclock_seconds
        case_total_wallclock_seconds = $status.case_total_wallclock_seconds
        ub_simulation_completion_time_us = $completionUs
        completion_metric_definition = "max(taskCompletesTime(us)) from task_statistics.csv"
        task_count = $taskRows.Count
        task_statistics_present = [bool](Test-Path -LiteralPath $taskDest -PathType Leaf)
        throughput_present = [bool](Test-Path -LiteralPath $throughputDest -PathType Leaf)
        tasktrace_file_count = 0
        tasktrace_total_bytes = 0
        tasktrace_archived = $false
        archive_case_path = "simulation/mtp8-evidence/cases/$caseId"
    })
}

$metrics | Export-Csv -LiteralPath (Join-Path $Destination "case_completion_metrics.csv") -NoTypeInformation -Encoding UTF8
$manifest | Export-Csv -LiteralPath (Join-Path $Destination "archive_manifest.csv") -NoTypeInformation -Encoding UTF8

$success = @($metrics | Where-Object { $_.status -eq "success" })
$timeout = @($metrics | Where-Object { $_.status -eq "timeout" })
$metricCount = @($metrics | Where-Object { "$($_.ub_simulation_completion_time_us)" -ne "" }).Count
$traceCount = @($metrics | Where-Object { [int]$_.tasktrace_file_count -gt 0 }).Count

@"
# MTP8 Evidence Archive

- Source result profile: `simulation/ub-run-results-mtp8/`
- MTP profile: `mtp_threads=8`, `dependency-visibility-delay=10ns`
- Matrix cases archived: $($metrics.Count)
- Successful cases: $($success.Count)
- Timeout cases: $($timeout.Count)
- Cases with a numeric UB simulated completion metric: $metricCount
- TaskTrace files archived: 0 (intentionally excluded)

`case_completion_metrics.csv` records the per-case UB virtual completion metric as
`max(taskCompletesTime(us))` from the TaskTrace-derived `task_statistics.csv`.
It is intentionally blank for timeout cases. This is not wallclock time.

Only runner status records and parsed `task_statistics.csv`/`throughput.csv`
summaries are archived as case evidence. TaskTrace, PacketTrace, PortTrace,
and QueueTrace are not copied.
"@ | Set-Content -LiteralPath (Join-Path $Destination "README.md") -Encoding UTF8

Write-Host "Archived $($metrics.Count) cases to $Destination"
Write-Host "success=$($success.Count) timeout=$($timeout.Count) numeric_ub_completion=$metricCount tasktrace_cases=$traceCount"
