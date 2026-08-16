param(
    [string]$AfterCase = "",
    [string]$RunOne = "",
    [switch]$AllSelected,
    [int]$TimeoutSeconds = 1800
)

$ErrorActionPreference = "Stop"
$packageRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$resultRoot = Join-Path $packageRoot "simulation\ub-run-results-mtp1"
New-Item -ItemType Directory -Path $resultRoot -Force | Out-Null

if ($TimeoutSeconds -lt 1) {
    throw "TimeoutSeconds must be positive"
}
$modeCount = @(
    (-not [string]::IsNullOrWhiteSpace($AfterCase)),
    (-not [string]::IsNullOrWhiteSpace($RunOne)),
    [bool]$AllSelected
) | Where-Object { $_ } | Measure-Object | Select-Object -ExpandProperty Count
if ($modeCount -ne 1) {
    throw "Specify exactly one of -AfterCase, -RunOne, or -AllSelected"
}

$stdoutPath = Join-Path $resultRoot "runner-detached.stdout.log"
$stderrPath = Join-Path $resultRoot "runner-detached.stderr.log"
$wslPackage = "/mnt/d/Project/ns-3-ub/scratch/20260811-ten-256rank-ranking-validation"

Remove-Item -LiteralPath $stdoutPath, $stderrPath -Force -ErrorAction SilentlyContinue
$runnerArguments = @("--rerun")
if (-not [string]::IsNullOrWhiteSpace($RunOne)) {
    $runnerArguments += @("--run-one", $RunOne)
} elseif (-not [string]::IsNullOrWhiteSpace($AfterCase)) {
    $runnerArguments += @("--after-case", $AfterCase)
}
$process = Start-Process -FilePath "wsl.exe" `
    -ArgumentList (@("--cd", $wslPackage, "env", "UB_SIM_TIMEOUT_SECONDS=$TimeoutSeconds", "bash", "./run_ub_100_mtp1.sh") + $runnerArguments) `
    -RedirectStandardOutput $stdoutPath `
    -RedirectStandardError $stderrPath `
    -WindowStyle Hidden `
    -PassThru

Start-Sleep -Seconds 5
Write-Host "launcher_pid=$($process.Id)"
if (-not [string]::IsNullOrWhiteSpace($RunOne)) {
    Write-Host "run_one=$RunOne"
} elseif (-not [string]::IsNullOrWhiteSpace($AfterCase)) {
    Write-Host "after_case=$AfterCase"
} else {
    Write-Host "all_selected=true"
}
Write-Host "timeout_seconds=$TimeoutSeconds"
Write-Host "stdout=$stdoutPath"
Write-Host "stderr=$stderrPath"
if ($process.HasExited) {
    Write-Host "launcher_exited=true exit_code=$($process.ExitCode)"
} else {
    Write-Host "launcher_exited=false"
}
