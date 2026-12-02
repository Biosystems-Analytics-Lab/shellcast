# Download Cloud SQL Auth Proxy binaries for Windows hosts.
#
# - analysis/cloud-sql-proxy       → Linux amd64 (mounted into Docker)
# - analysis/cloud-sql-proxy.exe   → Windows host (optional TCP outside Docker)
# - web/cloud-sql-proxy.exe        → Windows host (web local TCP)
#
# Usage (repo root, PowerShell):
#   .\cloud-sql-proxy-setup.ps1
# Optional: .\cloud-sql-proxy-setup.ps1 -DockerArch arm64

param(
    [ValidateSet("amd64", "arm64")]
    [string]$DockerArch = "amd64"
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$ProxyVersion = "v2.22.0"
$BaseUrl = "https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/$ProxyVersion"

$AnalysisLinuxName = "cloud-sql-proxy.linux.$DockerArch"
$WindowsName = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") {
    "cloud-sql-proxy.windows.arm64.exe"
} else {
    "cloud-sql-proxy.windows.amd64.exe"
}

function Download-Proxy {
    param(
        [Parameter(Mandatory = $true)][string]$SourceName,
        [Parameter(Mandatory = $true)][string]$Destination
    )
    $dir = Split-Path -Parent $Destination
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir | Out-Null
    }
    Write-Host "Downloading $SourceName -> $Destination"
    Invoke-WebRequest -Uri "$BaseUrl/$SourceName" -OutFile $Destination -UseBasicParsing
}

Download-Proxy -SourceName $AnalysisLinuxName -Destination (Join-Path $Root "analysis\cloud-sql-proxy")
Download-Proxy -SourceName $WindowsName -Destination (Join-Path $Root "analysis\cloud-sql-proxy.exe")
Download-Proxy -SourceName $WindowsName -Destination (Join-Path $Root "web\cloud-sql-proxy.exe")

Write-Host ""
Write-Host "Done."
Write-Host "  Analysis (Docker / Linux): analysis\cloud-sql-proxy  ($AnalysisLinuxName)"
Write-Host "  Analysis (Windows host):   analysis\cloud-sql-proxy.exe"
Write-Host "  Web (Windows host):        web\cloud-sql-proxy.exe"
Write-Host "  Note: Windows web local DB should use TCP, not Unix sockets."
Write-Host "        Analysis Docker uses the Linux binary (no .exe) inside the container."
