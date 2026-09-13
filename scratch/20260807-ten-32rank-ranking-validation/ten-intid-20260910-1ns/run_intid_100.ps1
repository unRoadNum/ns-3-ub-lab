$ErrorActionPreference = 'Stop'

$packageRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$sourceRoot = Join-Path $packageRoot 'ack-tail-comparison-20260907\1ns'
$caseRoot = Join-Path $packageRoot 'cases'
$outputRoot = $PSScriptRoot
$ranker = (Resolve-Path (Join-Path $packageRoot '..\..\.codex\skills\openusim-theory-validate\scripts\ten_theory_bound_ranker_intid.py')).Path
$python = 'D:\Anaconda\python.exe'

$files = @(Get-ChildItem -LiteralPath $sourceRoot -Recurse -Filter 'execution.json' | Sort-Object FullName)
if ($files.Count -ne 100) {
    throw "Expected 100 reference execution.json files, found $($files.Count)."
}

$records = New-Object System.Collections.Generic.List[object]
$index = 0
foreach ($file in $files) {
    $index++
    $reference = Get-Content -LiteralPath $file.FullName -Raw | ConvertFrom-Json
    $command = @($reference.command)
    function Get-ArgValue([string]$name) {
        $position = [Array]::IndexOf($command, $name)
        if ($position -lt 0 -or $position + 1 -ge $command.Count) {
            throw "Missing $name in $($file.FullName)."
        }
        return [string]$command[$position + 1]
    }

    $caseId = [string]$reference.case_id
    $caseDir = Join-Path $caseRoot $caseId
    $resultDir = Join-Path $outputRoot $caseId
    New-Item -ItemType Directory -Force -Path $resultDir | Out-Null
    $logPath = Join-Path $resultDir 'run.log'
    $args = @(
        $ranker,
        '--case-dir', $caseDir,
        '--algo', (Get-ArgValue '--algo'),
        '--ranks', (Get-ArgValue '--ranks'),
        '--bytes-per-rank', (Get-ArgValue '--bytes-per-rank'),
        '--rank-mapping', (Get-ArgValue '--rank-mapping'),
        '--time-step-ns', (Get-ArgValue '--time-step-ns'),
        '--mtu-bytes', (Get-ArgValue '--mtu-bytes'),
        '--endpoint-selection-seed', (Get-ArgValue '--endpoint-selection-seed'),
        '--endpoint-injection-seed', (Get-ArgValue '--endpoint-injection-seed'),
        '--output-dir', $resultDir
    )

    $stopwatch = [Diagnostics.Stopwatch]::StartNew()
    & $python @args *> $logPath
    $returnCode = $LASTEXITCODE
    $stopwatch.Stop()
    $records.Add([ordered]@{
        case_id = $caseId
        reference_execution = $file.FullName
        command = @($python) + @($args)
        return_code = $returnCode
        elapsed_seconds = $stopwatch.Elapsed.TotalSeconds
        output_dir = $resultDir
    })
    Write-Output ("[{0}/100] {1} return_code={2} elapsed={3:N2}s" -f $index, $caseId, $returnCode, $stopwatch.Elapsed.TotalSeconds)
    if ($returnCode -ne 0) {
        throw "TEN failed for $caseId; see $logPath."
    }
}

$manifest = [ordered]@{
    created_local = (Get-Date).ToString('o')
    ranker = $ranker
    python = $python
    reference_root = $sourceRoot
    case_root = $caseRoot
    output_root = $outputRoot
    case_count = $records.Count
    time_step_ns = 1
    mtu_bytes = 4096
    rank_mapping = 'linear'
    seed_policy = 'per-case values copied from ack-tail-comparison-20260907/1ns/execution.json'
    records = $records.ToArray()
}
$manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $outputRoot 'run_manifest.json') -Encoding UTF8
Write-Output "Completed $($records.Count) TEN cases."
