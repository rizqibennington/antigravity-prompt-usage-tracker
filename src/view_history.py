#!/usr/bin/env python3
"""
CLI Viewer & Backfill Utility for Antigravity Prompt Usage Tracker.

Usage:
  python view_history.py                  # Show usage summary & recent prompts in terminal
  python view_history.py --open           # Open interactive HTML dashboard in browser
  python view_history.py --scan-existing  # Import historical turns from existing local transcripts
  python view_history.py --limit 30       # Show last N prompts in terminal
"""

import argparse
import json
import os
import subprocess
import urllib.request
import webbrowser
from datetime import datetime, timezone, timedelta
from pathlib import Path

from tracker import (
    BASE_DIR,
    HISTORY_JSONL,
    atomic_write_text,
    detect_surface,
    load_history,
    load_settings,
    parse_transcript_turns,
    record_turn,
    sync_recent_transcripts,
    upsert_records,
    write_history_files,
    write_history_js,
)

REPO_RAW_BASE = "https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main/src"
UPDATE_FILES = ("tracker.py", "guard.py", "ai_analyzer.py", "view_history.py", "server.py", "dashboard.html")


def self_update() -> None:
    """Update tracker scripts from GitHub without touching .env, settings.json, or history.jsonl."""
    repo_root = BASE_DIR.parent
    if (repo_root / ".git").exists():
        print(f"Updating Git repository at {repo_root}...")
        res = subprocess.run(["git", "-C", str(repo_root), "pull", "--ff-only"], text=True)
        if res.returncode == 0:
            print("[OK] Repository berhasil di-update! (.env & history aman tidak berubah)")
        else:
            print("[WARN] git pull gagal (mungkin ada perubahan lokal). Silakan cek `git status`.")
        return

    print(f"Mengunduh versi terbaru ke {BASE_DIR}...")
    updated = 0
    for fname in UPDATE_FILES:
        url = f"{REPO_RAW_BASE}/{fname}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AntigravityUsageTracker/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                content = resp.read().decode("utf-8")
            atomic_write_text(BASE_DIR / fname, content)
            updated += 1
        except Exception as e:
            print(f"[WARN] Gagal update {fname}: {e}")
    print(f"[OK] {updated}/{len(UPDATE_FILES)} file berhasil diperbarui (.env, settings.json, dan history.jsonl tetap aman).")

DASHBOARD_HTML = BASE_DIR / "dashboard.html"


def parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        if ts.endswith("Z"):
            ts = ts[:-1] + "+00:00"
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone()
    except Exception:
        return None


def fmt_num(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def scan_existing_transcripts() -> int:
    """Scan ~/.gemini/antigravity*, find transcript.jsonl files, and import turns."""
    gemini_dir = Path.home() / ".gemini"
    settings = load_settings()
    records = load_history()

    candidates = []
    for root_name in ("antigravity", "antigravity-ide", "antigravity-cli"):
        brain_dir = gemini_dir / root_name / "brain"
        if not brain_dir.exists():
            continue
        for transcript_path in brain_dir.glob("*/.system_generated/logs/transcript.jsonl"):
            conv_id = transcript_path.parents[2].name
            surface = detect_surface(str(transcript_path))
            turns = parse_transcript_turns(str(transcript_path))
            for turn in turns:
                if turn.get("model_calls", 0) <= 0:
                    continue
                rec = record_turn(
                    conversation_id=conv_id,
                    transcript_path=str(transcript_path),
                    surface=surface,
                    cwd="",
                    fallback_model="",
                    fallback_prompt="",
                    turn=turn,
                    settings=settings,
                    existing_keys=set(),
                )
                if rec:
                    candidates.append(rec)

    merged, changed = upsert_records(records, candidates)
    write_history_files(merged, settings)
    return changed


def print_summary(limit: int = 15) -> None:
    settings = load_settings()
    records = load_history()
    records.sort(key=lambda r: r.get("timestamp", ""))

    now = datetime.now().astimezone()
    cutoff_5h = now - timedelta(hours=5)
    start_today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    billable_5h = 0
    prompts_5h = 0
    billable_today = 0
    prompts_today = 0
    by_surface = {"App": 0, "IDE": 0, "CLI": 0, "Unknown": 0}

    for r in records:
        dt = parse_iso(r.get("timestamp", ""))
        b = int(r.get("billableTokens", 0))
        surf = r.get("surface", "Unknown")
        by_surface[surf] = by_surface.get(surf, 0) + 1
        if dt:
            if dt >= cutoff_5h:
                billable_5h += b
                prompts_5h += 1
            if dt >= start_today:
                billable_today += b
                prompts_today += 1

    budget_5h = int(settings.get("five_hour_token_budget", 5_000_000))
    budget_day = int(settings.get("daily_token_budget", 20_000_000))
    pct_5h = (billable_5h / budget_5h * 100) if budget_5h else 0
    pct_day = (billable_today / budget_day * 100) if budget_day else 0

    print("\n=== ANTIGRAVITY PROMPT USAGE SUMMARY ===")
    print(f"5-Hour Window : {fmt_num(billable_5h)} / {fmt_num(budget_5h)} tokens ({pct_5h:.2f}%) | {prompts_5h} prompts")
    print(f"Today         : {fmt_num(billable_today)} / {fmt_num(budget_day)} tokens ({pct_day:.2f}%) | {prompts_today} prompts")
    print(f"Total Logged  : {len(records)} prompts (App: {by_surface['App']}, IDE: {by_surface['IDE']}, CLI: {by_surface['CLI']})")
    print("-" * 96)
    print(f"{'Time':<16} {'Surf':<5} {'Ctx%':>6} {'Billable':>9} {'Cache':>8} {'Model':<22} Prompt")
    print("-" * 96)

    for r in records[-limit:]:
        dt = parse_iso(r.get("timestamp", ""))
        t_str = dt.strftime("%m-%d %H:%M:%S") if dt else "-"
        surf = r.get("surface", "?")[:4]
        ctx_pct = f"{r.get('contextPct', 0):.1f}%"
        bill = fmt_num(int(r.get("billableTokens", 0)))
        cache = fmt_num(int(r.get("cacheReadTokens", 0)))
        model = (r.get("model", "-") or "-")[:21]
        prompt = (r.get("prompt", "") or "").replace("\n", " ")[:42]
        print(f"{t_str:<16} {surf:<5} {ctx_pct:>6} {bill:>9} {cache:>8} {model:<22} {prompt}")

    print("-" * 96)
    print(f"Dashboard: {DASHBOARD_HTML}")
    print("Tip: jalankan `python view_history.py --open` untuk buka dashboard visual di browser.\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Antigravity Prompt Usage Viewer")
    parser.add_argument("--open", action="store_true", help="Open HTML dashboard in browser")
    parser.add_argument("--scan-existing", action="store_true", help="Backfill history from existing transcripts")
    parser.add_argument("--analyze", action="store_true", help="Run combined AI analysis (Gemini + Groq + OpenRouter)")
    parser.add_argument("--update", action="store_true", help="Update tracker to latest version from GitHub")
    parser.add_argument("--limit", type=int, default=15, help="Number of recent prompts to display")
    args = parser.parse_args()

    if args.update:
        self_update()
        return

    if args.scan_existing:
        count = scan_existing_transcripts()
        print(f"Imported/updated {count} prompt turn(s) from local transcripts.")
    else:
        sync_recent_transcripts(hours=24)
        write_history_js(load_history(), load_settings())

    if args.analyze:
        from ai_analyzer import run_ai_analysis
        res = run_ai_analysis()
        print("AI Analysis complete! Providers:", ", ".join(res.get("providersUsed", [])) or "Local Fallback")

    print_summary(limit=args.limit)

    if args.open and DASHBOARD_HTML.exists():
        webbrowser.open(DASHBOARD_HTML.as_uri())


if __name__ == "__main__":
    main()
