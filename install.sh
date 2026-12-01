#!/usr/bin/env bash
set -euo pipefail

REPO_RAW_BASE="https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main"
GEMINI_CONFIG="$HOME/.gemini/config"
TARGET_DIR="$GEMINI_CONFIG/prompt-usage-tracker"
HOOKS_PATH="$GEMINI_CONFIG/hooks.json"
BIN_DIR="$HOME/.local/bin"
BIN_PATH="$BIN_DIR/agy-usage"

FILES=(
  "tracker.py"
  "guard.py"
  "ai_analyzer.py"
  "view_history.py"
  "server.py"
  "dashboard.html"
  "settings.json"
)

echo ""
echo "=== Antigravity Prompt Usage Tracker Installer (macOS / Linux) ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 tidak ditemukan. Install Python 3 terlebih dahulu."
  exit 1
fi
echo "[OK] Menggunakan $(python3 --version)"

mkdir -p "$TARGET_DIR" "$BIN_DIR"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
USE_LOCAL=0
if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/src/tracker.py" ]; then
  USE_LOCAL=1
fi

for f in "${FILES[@]}"; do
  dest="$TARGET_DIR/$f"
  if [ "$f" = "settings.json" ] && [ -f "$dest" ]; then
    echo "[SKIP] settings.json sudah ada"
    continue
  fi
  if [ "$USE_LOCAL" -eq 1 ]; then
    cp "$SCRIPT_DIR/src/$f" "$dest"
  else
    curl -fsSL "$REPO_RAW_BASE/src/$f" -o "$dest"
  fi
done

if [ "$USE_LOCAL" -eq 1 ] && [ -f "$SCRIPT_DIR/.env.example" ]; then
  cp "$SCRIPT_DIR/.env.example" "$TARGET_DIR/.env.example"
else
  curl -fsSL "$REPO_RAW_BASE/.env.example" -o "$TARGET_DIR/.env.example" || true
fi
echo "[OK] File tracker terpasang di $TARGET_DIR"

# Merge Stop hook safely into ~/.gemini/config/hooks.json
python3 - <<'PY'
import json
from pathlib import Path

hooks_path = Path.home() / ".gemini" / "config" / "hooks.json"
data = {}
if hooks_path.exists():
    try:
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
    except Exception:
        hooks_path.rename(hooks_path.with_suffix(".json.bak"))
        data = {}

data["prompt-usage-tracker"] = {
    "enabled": True,
    "PreInvocation": [
        {
            "type": "command",
            "command": 'python3 "prompt-usage-tracker/guard.py"',
            "timeout": 5,
        }
    ],
    "Stop": [
        {
            "type": "command",
            "command": 'python3 "prompt-usage-tracker/tracker.py"',
            "timeout": 10,
        }
    ],
}
hooks_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY
echo "[OK] Global hook terdaftar di $HOOKS_PATH"

cat > "$BIN_PATH" <<'EOF'
#!/usr/bin/env bash
DIR="$HOME/.gemini/config/prompt-usage-tracker"
if [ $# -eq 0 ]; then
  exec python3 "$DIR/server.py"
elif [ "$1" = "--analyze" ]; then
  python3 "$DIR/view_history.py" --analyze
  exec python3 "$DIR/server.py"
else
  exec python3 "$DIR/view_history.py" "$@"
fi
EOF
chmod +x "$BIN_PATH"
echo "[OK] Command 'agy-usage' terpasang di $BIN_PATH"

echo "[INFO] Mengimpor riwayat prompt lokal yang sudah ada..."
python3 "$TARGET_DIR/view_history.py" --scan-existing --limit 5

echo ""
echo "Instalasi selesai!"
echo "Pastikan \$HOME/.local/bin ada di PATH, lalu ketik 'agy-usage' untuk membuka dashboard."
echo "(Opsional) Isi API key di $TARGET_DIR/.env untuk mengaktifkan analisa AI."
echo ""
