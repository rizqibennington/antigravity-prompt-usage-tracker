#!/usr/bin/env bash
set -euo pipefail

GEMINI_CONFIG="$HOME/.gemini/config"
TARGET_DIR="$GEMINI_CONFIG/prompt-usage-tracker"
HOOKS_PATH="$GEMINI_CONFIG/hooks.json"
BIN_PATH="$HOME/.local/bin/agy-usage"

echo ""
echo "=== Antigravity Prompt Usage Tracker Uninstaller (macOS / Linux) ==="

# 1. Stop running local dashboard server if any
pkill -f "prompt-usage-tracker.*server.py" 2>/dev/null || true

# 2. Remove only "prompt-usage-tracker" from ~/.gemini/config/hooks.json
if [ -f "$HOOKS_PATH" ]; then
  python3 - <<'PY'
import json
from pathlib import Path

hooks_path = Path.home() / ".gemini" / "config" / "hooks.json"
try:
    data = json.loads(hooks_path.read_text(encoding="utf-8"))
    data.pop("prompt-usage-tracker", None)
    if data:
        hooks_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print("[OK] Hook 'prompt-usage-tracker' dihapus (hook lain tetap utuh)")
    else:
        hooks_path.unlink()
        print("[OK] File hooks.json kosong dihapus")
except Exception as e:
    print(f"[WARN] Gagal memproses hooks.json: {e}")
PY
fi

# 3. Remove agy-usage CLI
if [ -f "$BIN_PATH" ]; then
  rm -f "$BIN_PATH"
  echo "[OK] Command agy-usage dihapus ($BIN_PATH)"
fi

# 4. Remove tracker directory
if [ -d "$TARGET_DIR" ]; then
  rm -rf "$TARGET_DIR"
  echo "[OK] Folder tracker dihapus ($TARGET_DIR)"
fi

echo ""
echo "Uninstall selesai!"
echo ""
