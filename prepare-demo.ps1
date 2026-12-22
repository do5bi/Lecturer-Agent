<#
.SYNOPSIS
Builds two separate fictional demo databases under .local/demo, or starts the app on one of them.

.DESCRIPTION
  .\prepare-demo.ps1                 Build both databases (stops if they exist).
  .\prepare-demo.ps1 -Force          Delete and rebuild both databases.
  .\prepare-demo.ps1 -Start story    Start the app on the synthetic Week 3/7/12 story database.
  .\prepare-demo.ps1 -Start live     Start the app on the clean live database, with the local Ollama model.

Both: fictional accounts, the original lesson "Subnet masks: a short lesson" and the published
"Subnet masks mission" for NET302.
story: plus labelled SYNTHETIC analytics evidence for the Week 3, 7 and 12 replay.
live:  plus the concept graph only. Every attempt in it comes from the live demo.

The script never touches .local/data or .env. Passwords come from LECTURER_AGENT_DEV_PASSWORD and
LECTURER_AGENT_STUDENT_DEMO_PASSWORD, or from a hidden prompt, and are never written to a file.
Environment variables changed here are restored when the script ends.
#>
[CmdletBinding()]
param(
    [switch]$Force,
    [ValidateSet('story', 'live')]
    [string]$Start
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$backend = Join-Path $root 'backend'
$python = Join-Path $backend '.venv/Scripts/python.exe'
$demoRoot = Join-Path $root '.local/demo'
$names = 'story', 'live'

if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'The backend virtual environment is missing. Follow the setup in README.md first.'
}

function Get-DemoPaths([string]$Name) {
    $directory = Join-Path $demoRoot $Name
    $database = Join-Path $directory "$Name.sqlite3"
    [pscustomobject]@{
        Directory = $directory
        Database  = $database
        Materials = Join-Path $directory 'materials'
        Url       = 'sqlite:///' + ($database -replace '\\', '/')
    }
}

function Read-Password([string]$Variable, [string]$Prompt) {
    $value = [Environment]::GetEnvironmentVariable($Variable)
    if (!$value) {
        $secure = Read-Host -Prompt $Prompt -AsSecureString
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try { $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    }
    if ($value.Length -lt 12 -or $value.Length -gt 128) { throw "$Variable must be 12 to 128 characters." }
    $value
}

function Invoke-Backend([string[]]$Arguments) {
    & $python @Arguments
    if ($LASTEXITCODE -ne 0) { throw "python $($Arguments -join ' ') failed with exit code $LASTEXITCODE." }
}

# Process environment variables this script sets, restored at the end.
$touched = 'LECTURER_AGENT_DATABASE_URL', 'LECTURER_AGENT_MATERIAL_STORAGE_DIR', 'LECTURER_AGENT_DEV_PASSWORD',
    'LECTURER_AGENT_STUDENT_DEMO_PASSWORD', 'LECTURER_AGENT_AI_PROVIDER', 'LECTURER_AGENT_OLLAMA_THREADS',
    'LECTURER_AGENT_OLLAMA_KEEP_ALIVE', 'LECTURER_AGENT_OLLAMA_BASE_URL'
$saved = @{}
foreach ($variable in $touched) { $saved[$variable] = [Environment]::GetEnvironmentVariable($variable) }

try {
    if ($Start) {
        $paths = Get-DemoPaths $Start
        if (!(Test-Path -LiteralPath $paths.Database -PathType Leaf)) {
            throw "The $Start database does not exist yet. Run .\prepare-demo.ps1 first."
        }
        $env:LECTURER_AGENT_DATABASE_URL = $paths.Url
        $env:LECTURER_AGENT_MATERIAL_STORAGE_DIR = $paths.Materials
        if ($Start -eq 'live') {
            # The live demo uses the real local model. These override .env for the started app only.
            $env:LECTURER_AGENT_AI_PROVIDER = 'ollama'
            $env:LECTURER_AGENT_OLLAMA_THREADS = '8'
            $env:LECTURER_AGENT_OLLAMA_KEEP_ALIVE = '30m'
            $ollama = if ($saved['LECTURER_AGENT_OLLAMA_BASE_URL']) { $saved['LECTURER_AGENT_OLLAMA_BASE_URL'] } else { 'http://127.0.0.1:11434' }
            & curl.exe --noproxy '*' --silent --max-time 2 --output NUL ($ollama.TrimEnd('/') + '/api/tags')
            if ($LASTEXITCODE -ne 0) {
                Write-Warning "Ollama is not answering at $ollama. Start the Ollama app before the demo."
            }
        }
        # start-dev.ps1 refuses to start while ports 8000 or 5173 are in use.
        & (Join-Path $root 'start-dev.ps1')
        Write-Host "Database: $($paths.Database)"
        return
    }

    foreach ($name in $names) {
        $paths = Get-DemoPaths $name
        if ((Test-Path -LiteralPath $paths.Directory) -and !$Force) {
            throw "$($paths.Directory) already exists. Rerun with -Force to delete and rebuild both demo databases."
        }
    }

    $env:LECTURER_AGENT_DEV_PASSWORD = Read-Password 'LECTURER_AGENT_DEV_PASSWORD' 'Lecturer demo password (12-128 characters)'
    $env:LECTURER_AGENT_STUDENT_DEMO_PASSWORD = Read-Password 'LECTURER_AGENT_STUDENT_DEMO_PASSWORD' 'Student demo password (12-128 characters)'

    Push-Location $backend
    try {
        foreach ($name in $names) {
            $paths = Get-DemoPaths $name
            if (Test-Path -LiteralPath $paths.Directory) {
                # Only the demo folder itself, inside .local/demo.
                Remove-Item -LiteralPath $paths.Directory -Recurse -Force
            }
            New-Item -ItemType Directory -Path $paths.Materials -Force | Out-Null
            $env:LECTURER_AGENT_DATABASE_URL = $paths.Url
            $env:LECTURER_AGENT_MATERIAL_STORAGE_DIR = $paths.Materials

            Write-Host "== $name : $($paths.Database)"
            Invoke-Backend '-m', 'alembic', 'upgrade', 'head'
            Invoke-Backend '-m', 'app.seed_development'
            Invoke-Backend '-m', 'app.modules.student.demo'
            # The original subnet-mask lesson (shared and approved for the agent) and the published mission.
            Invoke-Backend '-m', 'app.demo_content'
            if ($name -eq 'story') {
                # Labelled SYNTHETIC evidence for the Week 3, 7 and 12 replay.
                Invoke-Backend '-m', 'app.modules.analytics.seed', '--reset'
            } else {
                # The concept graph only: no evidence until students answer questions in the live demo.
                Invoke-Backend '-m', 'app.modules.analytics.seed', '--graph-only'
            }
        }
    } finally {
        Pop-Location
    }

    Write-Host ''
    Write-Host 'Both demo databases are ready. Stop any app already running on ports 8000 and 5173, then run:'
    Write-Host '  .\prepare-demo.ps1 -Start story   # synthetic Week 3/7/12 story'
    Write-Host '  .\prepare-demo.ps1 -Start live    # clean database for the live student demo'
} finally {
    foreach ($variable in $touched) { [Environment]::SetEnvironmentVariable($variable, $saved[$variable], 'Process') }
}
