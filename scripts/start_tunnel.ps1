# Opens the dashboard on the internet through a free Cloudflare quick tunnel.
# The database and server stay on this PC; the link works while the PC and
# the dashboard are on. The link changes every time the tunnel restarts, so
# the current one is written to ONLINE_LINK.txt (next to the project folder).
# Login: DASHBOARD_PASSWORD in .env (the tunnel refuses to start without it).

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
if (Get-Process cloudflared -ErrorAction SilentlyContinue) {
    Write-Host "Tunnel already running:"; Get-Content $linkFile -ErrorAction SilentlyContinue; exit 0
}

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
