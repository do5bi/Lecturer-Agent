[CmdletBinding()]
param(
    [ValidateRange(5, 120)]
    [int]$StartupTimeoutSeconds = 30
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv/Scripts/python.exe'
$vite = Join-Path $frontend 'node_modules/vite/bin/vite.js'
$apiUrl = 'http://127.0.0.1:8000'
$frontendUrl = 'http://127.0.0.1:5173'
$logDirectory = Join-Path $root '.local/dev-logs'

if (!(Test-Path -LiteralPath $python -PathType Leaf) -or !(Test-Path -LiteralPath $vite -PathType Leaf)) {
    throw 'The backend virtual environment or frontend dependencies are missing. Follow the setup in README.md first.'
}
$node = (Get-Command node.exe -CommandType Application | Select-Object -First 1).Source
$curl = (Get-Command curl.exe -CommandType Application | Select-Object -First 1).Source

$listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
$occupiedPorts = @($listeners | Where-Object { $_.Port -in 8000, 5173 } | Select-Object -ExpandProperty Port -Unique)
if ($occupiedPorts.Count) {
    throw "Development port(s) already in use: $($occupiedPorts -join ', '). Inspect the owners before restarting."
}

function Start-DevService($Executable, $Arguments, $Directory, $Name) {
    Start-Process -FilePath $Executable -ArgumentList $Arguments -WorkingDirectory $Directory `
        -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDirectory "$Name.out.log") `
        -RedirectStandardError (Join-Path $logDirectory "$Name.err.log")
}

function Wait-ForResponse {
    param(
        [System.Diagnostics.Process]$Process,
        [string]$Url,
        [scriptblock]$ValidateBody
    )

    $timer = [System.Diagnostics.Stopwatch]::StartNew()
    do {
        if ($Process.HasExited) {
            throw "Process $($Process.Id) exited with code $($Process.ExitCode) before $Url became ready."
        }

        # Bypass proxy settings only for these loopback probes.
        $response = @(& $curl --noproxy '*' --connect-timeout 1 --max-time 2 --silent `
            --write-out '\n%{http_code}' $Url)
        if ($LASTEXITCODE -eq 0 -and $response.Count -gt 1 -and $response[-1] -eq '200') {
            $body = $response[0..($response.Count - 2)] -join "`n"
            if (& $ValidateBody $body) {
                Write-Host "HTTP 200 $Url"
                return
            }
        }

        Start-Sleep -Milliseconds 250
    } while ($timer.Elapsed.TotalSeconds -lt $StartupTimeoutSeconds)

    throw "Timed out waiting for a valid HTTP 200 response from $Url."
}

$validateHealth = {
    param($Body)
    try {
        $health = ConvertFrom-Json -InputObject $Body -ErrorAction Stop
        $health.status -eq 'ok' -and $health.database -eq 'reachable'
    } catch {
        $false
    }
}

New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$api = $null
$web = $null
try {
    $apiArguments = '-m uvicorn app.main:app --host 127.0.0.1 --port 8000 --loop asyncio --http h11 --no-access-log'
    $api = Start-DevService $python $apiArguments $backend 'api'
    Wait-ForResponse $api "$apiUrl/api/v1/health" $validateHealth

    $webArguments = '"' + $vite + '" --host 127.0.0.1 --port 5173 --strictPort'
    $web = Start-DevService $node $webArguments $frontend 'vite'
    Wait-ForResponse $web "$frontendUrl/" { param($Body) $Body.Contains('<title>Lecturer Agent</title>') }
    Wait-ForResponse $web "$frontendUrl/api/v1/health" $validateHealth

    Write-Host "Frontend $frontendUrl (PID $($web.Id))"
    Write-Host "Swagger $apiUrl/docs (API launcher PID $($api.Id))"
    Write-Host "Logs $logDirectory"
} catch {
    # On startup failure, clean up only the process trees launched by this run.
    foreach ($process in @($web, $api)) {
        if ($process -and !$process.HasExited) {
            & taskkill.exe /PID "$($process.Id)" /T /F | Out-Null
        }
    }

    throw "Development startup failed. See logs in $logDirectory. $($_.Exception.Message)"
}
