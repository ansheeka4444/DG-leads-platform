# Opens the dashboard on the internet through a free Cloudflare quick tunnel.
# The database and server stay on this PC; the link works while the PC and
# the dashboard are on. The link changes every time the tunnel restarts, so
# the current one is written to ONLINE_LINK.txt (next to the project folder).
# Login: DASHBOARD_PASSWORD in .env (the tunnel refuses to start without it).
#
#   start_tunnel.ps1          start once and print the link
#   start_tunnel.ps1 -Watch   keep it alive: every 2 minutes, restart the tunnel
#                             if Cloudflare dropped it (it does after a network
#                             cut: "Tunnel not found") and write the new link

param([switch]$Watch)

$root = Split-Path -Parent $PSScriptRoot
$tools = Join-Path (Split-Path -Parent $root) "tools"
$exe = Join-Path $tools "cloudflared.exe"
$log = Join-Path $tools "tunnel.log"
$linkFile = Join-Path (Split-Path -Parent $root) "ONLINE_LINK.txt"

if (-not (Select-String -Path (Join-Path $root ".env") -Pattern "^DASHBOARD_PASSWORD=." -Quiet)) {
    Write-Host "DASHBOARD_PASSWORD is not set in .env - not opening the dashboard to the internet."
    exit 1
}
if (-not (Test-Path $exe)) {
    New-Item -ItemType Directory -Force $tools | Out-Null
    Invoke-WebRequest "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $exe -UseBasicParsing
}

function Test-TunnelDown {
    if (-not (Get-Process cloudflared -ErrorAction SilentlyContinue)) { return $true }
    if (-not (Test-Path $log)) { return $true }  # a tunnel started elsewhere: its health is unknown, restart
    # The newest status line decides: a registered connection after an error means it recovered.
    $last = Select-String -Path $log -Pattern "Registered tunnel connection|Tunnel not found" | Select-Object -Last 1
    return [bool]($last -and $last.Line -match "Tunnel not found")
}

function Start-Tunnel {
    # Only this dashboard's tunnel: the Delight Studio has its own (port 8765).
    Get-CimInstance Win32_Process -Filter "Name='cloudflared.exe'" |
        Where-Object { $_.CommandLine -match "127\.0\.0\.1:8000" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -Confirm:$false }
    Start-Sleep -Seconds 1
    Remove-Item $log -ErrorAction SilentlyContinue
    # cloudflared prints the link on stderr ("--logfile" did not always write it).
    Start-Process -FilePath $exe -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8000" -RedirectStandardError $log -WindowStyle Hidden
    $url = $null
    for ($n = 0; $n -lt 60 -and -not $url; $n++) {
        Start-Sleep -Seconds 1
        if (Test-Path $log) {
            $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
            if ($m) { $url = $m.Matches[0].Value }
        }
    }
    if ($url) {
        "$url/app/   (started $(Get-Date -Format 'dd MMM yyyy HH:mm'))" | Set-Content -Encoding utf8 $linkFile
        Write-Host "Online link: $url/app/"
    } else {
        Write-Host "The tunnel did not give a link - check $log"
    }
}

if ($Watch) {
    while ($true) {
        if (Test-TunnelDown) { Start-Tunnel }
        Start-Sleep -Seconds 120
    }
}

if (Test-TunnelDown) {
    Start-Tunnel
} else {
    Write-Host "Tunnel already running:"; Get-Content $linkFile -ErrorAction SilentlyContinue
}
