<#
.SYNOPSIS
  Install the open-geo Agent Skill for AI coding assistants.

.DESCRIPTION
  Works in two modes:
    * Local mode  - if ./skills/open-geo/SKILL.md exists next to this script, copy it directly.
    * Remote mode - invoked as `irm .../install.ps1 | iex`, download the main branch zip,
                    extract skills/open-geo, install it, and clean up temp files.

.PARAMETER Target
  Installation target: antigravity (default), project, claude, or cursor.

.PARAMETER Path
  Exact destination directory. Overrides -Target when supplied.

.EXAMPLE
  .\install.ps1
  .\install.ps1 -Target project
  .\install.ps1 -Path .\.tmp-test-install

.EXAMPLE
  irm https://raw.githubusercontent.com/TheMamunZx/open-geo/main/install.ps1 | iex
#>
[CmdletBinding()]
param(
    [ValidateSet('antigravity', 'project', 'claude', 'cursor')]
    [string]$Target = 'antigravity',

    [string]$Path
)

$ErrorActionPreference = 'Stop'

function Write-Step([string]$Message) { Write-Host "==> $Message" -ForegroundColor Cyan }
function Write-Ok([string]$Message)   { Write-Host $Message -ForegroundColor Green }

# Resolve destination directory.
if ($Path) {
    $dest = [System.IO.Path]::GetFullPath($Path)
}
else {
    switch ($Target) {
        'antigravity' { $dest = Join-Path $HOME '.gemini/config/skills/open-geo' }
        'project'     { $dest = Join-Path (Get-Location) '.agents/skills/open-geo' }
        'claude'      { $dest = Join-Path $HOME '.claude/skills/open-geo' }
        'cursor'      { $dest = Join-Path (Get-Location) '.cursor/skills/open-geo' }
    }
    $dest = [System.IO.Path]::GetFullPath($dest)
}

# Script directory: empty when executed via `irm ... | iex`.
$scriptDir = $null
if ($PSScriptRoot) { $scriptDir = $PSScriptRoot }
elseif ($MyInvocation.MyCommand.Path) { $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path }

$tmpRoot = $null

try {
    # --- Local mode detection ---
    $localSkill = $null
    $candidates = @()
    if ($scriptDir) { $candidates += (Join-Path $scriptDir 'skills/open-geo') }
    $candidates += (Join-Path (Get-Location) 'skills/open-geo')
    foreach ($candidate in $candidates) {
        if (Test-Path (Join-Path $candidate 'SKILL.md')) { $localSkill = $candidate; break }
    }

    if ($localSkill) {
        Write-Step "Local mode: using $localSkill"
        $source = $localSkill
    }
    else {
        # --- Remote one-liner mode ---
        Write-Step 'Remote mode: downloading open-geo (main) from GitHub'
        $tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('open-geo-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $tmpRoot -Force | Out-Null

        $zip = Join-Path $tmpRoot 'open-geo.zip'
        $url = 'https://github.com/TheMamunZx/open-geo/archive/refs/heads/main.zip'
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
        Expand-Archive -Path $zip -DestinationPath $tmpRoot -Force

        $source = Join-Path $tmpRoot 'open-geo-main/skills/open-geo'
        if (-not (Test-Path (Join-Path $source 'SKILL.md'))) {
            throw 'Downloaded archive did not contain skills/open-geo/SKILL.md'
        }
    }

    # --- Copy into destination (clean replace) ---
    if (Test-Path $dest) { Remove-Item -LiteralPath $dest -Recurse -Force }
    $destParent = Split-Path -Parent $dest
    if ($destParent -and -not (Test-Path $destParent)) {
        New-Item -ItemType Directory -Path $destParent -Force | Out-Null
    }
    Copy-Item -LiteralPath $source -Destination $dest -Recurse -Force
    Write-Ok "Copied skill files to $dest"

    # --- Verify required files ---
    $required = @(
        'SKILL.md',
        'scripts/geo_audit.py',
        'references/geo-rubric.md',
        'references/schema-templates.md'
    )
    $missing = @()
    foreach ($item in $required) {
        if (-not (Test-Path (Join-Path $dest $item))) { $missing += $item }
    }
    if ($missing.Count -gt 0) {
        throw ('Install verification failed. Missing: ' + ($missing -join ', '))
    }
    Write-Ok 'Verified SKILL.md, scripts/geo_audit.py, and references/'

    # --- Python availability check (warn only, never fail) ---
    $pyCmd = $null
    foreach ($candidate in @('py', 'python3', 'python')) {
        if (Get-Command $candidate -ErrorAction SilentlyContinue) { $pyCmd = $candidate; break }
    }
    if ($pyCmd) {
        Write-Host "Python interpreter available: $pyCmd" -ForegroundColor DarkGray
    }
    else {
        Write-Warning 'Python 3 not found (tried py, python3, python). The skill is installed, but scripts/geo_audit.py needs Python 3 to run. Install it from https://www.python.org/downloads/'
    }

    Write-Host ''
    Write-Ok 'open-geo installed successfully.'
    Write-Host "  Path : $dest"
    Write-Host '  Usage: /open-geo https://example.com'
    Write-Host ''
}
catch {
    Write-Host "Installation failed: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
finally {
    if ($tmpRoot -and (Test-Path $tmpRoot)) {
        Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
