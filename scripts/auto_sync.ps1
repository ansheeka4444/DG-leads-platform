# Auto-sync this project to GitHub (run by the "DG-leads auto-sync" scheduled task).
# Commits any code changes and pushes them to origin/main. Secrets and lead data
# are excluded by .gitignore; as a second guard the push is refused if such a
# file is ever staged.

$ErrorActionPreference = "Continue"  # git writes progress/warnings to stderr
$repo = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $env:LOCALAPPDATA "DhampurGreen"
$log = Join-Path $logDir "auto_sync.log"
New-Item -ItemType Directory -Force $logDir | Out-Null

function Write-Log($message) {
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $message" | Add-Content -Path $log -Encoding utf8
}

try {
    Set-Location $repo
    $env:GIT_TERMINAL_PROMPT = "0"

    git add -A 2>$null
    $staged = git diff --cached --name-only
    if ($staged) {
        $blocked = $staged | Where-Object { $_ -match '(^|/)\.env$|\.db$|\.sqlite$|(^|/)backups?/|(^|/)uploads/|(^|/)secrets/|service_account' }
        if ($blocked) {
            git reset -q
            Write-Log "REFUSED: sensitive files staged ($($blocked -join ', ')). Nothing pushed."
            exit 1
        }
        git commit -q -m "Auto-sync: $(Get-Date -Format 'yyyy-MM-dd HH:mm')" 2>$null
        if ($LASTEXITCODE -ne 0) { throw "git commit failed" }
    }

    # Bring in changes made on GitHub (or another computer) before pushing.
    git pull -q --rebase --autostash origin main 2>&1 | Out-Null
    $ahead = git rev-list --count origin/main..HEAD
    if ([int]$ahead -gt 0) {
        git push -q origin main 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "git push failed" }
        Write-Log "Pushed $ahead commit(s): $(@($staged).Count) changed file(s)"
    }
} catch {
    Write-Log "ERROR: $($_.Exception.Message)"
    exit 1
}
