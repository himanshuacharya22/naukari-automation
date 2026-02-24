# setup.ps1 — One-time setup script for Naukri Automation
# Run from the project root: .\setup.ps1

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "═══════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "  Naukri Automation — Setup" -ForegroundColor Cyan
Write-Host "═══════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host ""

# ── 1. Create virtual environment if missing ─────────────────────────────────
if (-Not (Test-Path ".venv")) {
    Write-Host "► Creating virtual environment..." -ForegroundColor Yellow
    python -m venv .venv
    Write-Host "  ✔ .venv created" -ForegroundColor Green
} else {
    Write-Host "  ✔ .venv already exists — skipping" -ForegroundColor DarkGray
}

# ── 2. Install Python dependencies ──────────────────────────────────────────
Write-Host ""
Write-Host "► Installing Python dependencies..." -ForegroundColor Yellow
& .\.venv\Scripts\pip install --upgrade pip --quiet
& .\.venv\Scripts\pip install -r requirements.txt
Write-Host "  ✔ Dependencies installed" -ForegroundColor Green

# ── 3. Install Playwright browsers ──────────────────────────────────────────
Write-Host ""
Write-Host "► Installing Playwright browsers (Chromium)..." -ForegroundColor Yellow
& .\.venv\Scripts\playwright install chromium
Write-Host "  ✔ Playwright browsers installed" -ForegroundColor Green

# ── 4. Create .env from example if missing ───────────────────────────────────
if (-Not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host ""
    Write-Host "  ✔ .env created from .env.example" -ForegroundColor Green
    Write-Host "  ⚠  Open .env and add your GEMINI_API_KEY before running." -ForegroundColor Yellow
} else {
    Write-Host ""
    Write-Host "  ✔ .env already exists — skipping" -ForegroundColor DarkGray
}

# ── Done ─────────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "═══════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "  Setup complete! Next steps:" -ForegroundColor Cyan
Write-Host ""
Write-Host "  1. Add your GEMINI_API_KEY to .env" -ForegroundColor White
Write-Host "  2. Run:  .\.venv\Scripts\python main.py init-session" -ForegroundColor White
Write-Host "  3. Run:  .\.venv\Scripts\python main.py run" -ForegroundColor White
Write-Host "═══════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host ""
