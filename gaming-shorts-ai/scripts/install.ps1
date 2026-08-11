# Windows install script. Run from an elevated PowerShell in the
# gaming-shorts-ai/ directory: .\scripts\install.ps1

Write-Host "== Gaming Shorts AI Factory: Windows setup ==" -ForegroundColor Cyan

Write-Host "`n[1/6] Checking for winget..."
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Error "winget not found. Install App Installer from the Microsoft Store, then re-run."
    exit 1
}

Write-Host "`n[2/6] Installing FFmpeg..."
winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements

Write-Host "`n[3/6] Installing Ollama (local LLM runtime)..."
winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
Write-Host "Pulling llama3.1:8b-instruct model (this is several GB, will take a while)..."
ollama pull llama3.1:8b-instruct-q4_K_M

Write-Host "`n[4/6] Creating Python virtual environment..."
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt

Write-Host "`n[5/6] Downloading local TTS models (Kokoro + Piper)..."
python scripts\download_models.py

Write-Host "`n[6/6] Initializing database and folders..."
Copy-Item -Path .env.example -Destination .env -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path data, logs, renders\final, renders\tmp, config\secrets | Out-Null
foreach ($game in "Roblox","Minecraft","Fortnite","GTA","AmongUs","GeometryDash","99NightsInTheForest","GrowAGarden","StealABrainrot","Doors") {
    New-Item -ItemType Directory -Force -Path "gameplay_footage\$game" | Out-Null
}
python scripts\run.py init

Write-Host "`n== Done ==" -ForegroundColor Green
Write-Host "Next steps:"
Write-Host "  1. Fill in .env (YOUTUBE_API_KEY) -- see INSTALL.md 'YouTube API setup'"
Write-Host "  2. Download your OAuth client JSON to config\secrets\client_secret.json"
Write-Host "  3. Run: python scripts\run.py auth --channel main"
Write-Host "  4. Drop a few gameplay clips into gameplay_footage\<Game>\"
Write-Host "  5. Run: python scripts\run.py doctor   (checks everything above)"
Write-Host "  6. Run: python -m uvicorn dashboard.app:app --host 0.0.0.0 --port 8420"
