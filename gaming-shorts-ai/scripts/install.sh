#!/usr/bin/env bash
# Linux/macOS install script. Run from the gaming-shorts-ai/ directory:
#   bash scripts/install.sh
set -euo pipefail

echo "== Gaming Shorts AI Factory: Linux/macOS setup =="

echo -e "\n[1/6] Checking for ffmpeg..."
if ! command -v ffmpeg >/dev/null; then
  if command -v apt-get >/dev/null; then sudo apt-get update && sudo apt-get install -y ffmpeg
  elif command -v brew >/dev/null; then brew install ffmpeg
  else echo "Please install ffmpeg manually, then re-run this script."; exit 1
  fi
fi

echo -e "\n[2/6] Installing Ollama..."
if ! command -v ollama >/dev/null; then
  curl -fsSL https://ollama.com/install.sh | sh
fi
ollama pull llama3.1:8b-instruct-q4_K_M &

echo -e "\n[3/6] Creating Python virtual environment..."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

wait  # let the ollama pull finish before continuing

echo -e "\n[4/6] Downloading local TTS models (Kokoro + Piper)..."
python scripts/download_models.py

echo -e "\n[5/6] Initializing database and folders..."
cp -n .env.example .env || true
mkdir -p data logs renders/final renders/tmp config/secrets
for game in Roblox Minecraft Fortnite GTA AmongUs GeometryDash 99NightsInTheForest GrowAGarden StealABrainrot Doors; do
  mkdir -p "gameplay_footage/$game"
done
python scripts/run.py init

echo -e "\n[6/6] Done."
cat <<'EOF'

Next steps:
  1. Fill in .env (YOUTUBE_API_KEY) -- see INSTALL.md 'YouTube API setup'
  2. Download your OAuth client JSON to config/secrets/client_secret.json
  3. Run: python scripts/run.py auth --channel main
  4. Drop a few gameplay clips into gameplay_footage/<Game>/
  5. Run: python scripts/run.py doctor   (checks everything above)
  6. Run: python -m uvicorn dashboard.app:app --host 0.0.0.0 --port 8420
EOF
