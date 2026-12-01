#!/usr/bin/env python3
"""
Antigravity In-Chat Usage Guard (PreInvocation Hook)
Shows a lightweight inline warning (user_markdown only -> 0 tokens sent to model)
when context window % or 5-hour rolling budget % crosses configured thresholds.
Only triggers on invocationNum == 1 so it never spams during tool-call loops.
"""

import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from tracker import get_context_limit, load_history, load_settings


def read_latest_context_from_transcript(transcript_path: str) -> tuple[int, str]:
    """Read tail of transcript.jsonl quickly to find the latest PLANNER_RESPONSE context size."""
    p = Path(transcript_path)
    if not p.exists():
        return 0, ""
    try:
        size = p.stat().st_size
        read_bytes = min(size, 256_000)
        with open(p, "rb") as f:
            if size > read_bytes:
                f.seek(size - read_bytes)
            chunk = f.read().decode("utf-8", errors="replace")
        lines = chunk.splitlines()
        for line in reversed(lines):
            line = line.strip()
            if not line or '"PLANNER_RESPONSE"' not in line:
                continue
            try:
                step = json.loads(line)
            except json.JSONDecodeError:
                continue
            if step.get("type") == "PLANNER_RESPONSE":
                inp = int(step.get("input_tokens") or 0)
                cache = int(step.get("cache_read_tokens") or 0)
                model = str(step.get("model") or "")
                return inp + cache, model
    except Exception:
        pass
    return 0, ""


def compute_5h_billable() -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=5)
    total = 0
    for r in load_history():
        ts = r.get("timestamp", "")
        if not ts:
            continue
        try:
            if ts.endswith("Z"):
                ts = ts[:-1] + "+00:00"
            dt = datetime.fromisoformat(ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt >= cutoff:
                total += int(r.get("billableTokens", 0))
        except Exception:
            continue
    return total


def main() -> None:
    try:
        raw = sys.stdin.read().strip()
        if not raw:
            print("{}")
            return
        payload = json.loads(raw)

        # Only check once per user prompt (invocationNum == 1) to avoid mid-loop spam
        inv_num = int(payload.get("invocationNum") or 1)
        if inv_num > 1:
            print("{}")
            return

        settings = load_settings()
        if not settings.get("enable_in_chat_warnings", True):
            print("{}")
            return

        ctx_warn = float(settings.get("context_warn_pct", 60))
        b5h_warn = float(settings.get("budget_5h_warn_pct", 80))
        budget_5h = int(settings.get("five_hour_token_budget", 5_000_000))

        transcript_path = payload.get("transcriptPath", "")
        fallback_model = payload.get("modelName", "")

        warnings = []

        # 1. Context window check
        ctx_tokens, model = read_latest_context_from_transcript(transcript_path)
        active_model = model or fallback_model
        ctx_limit = get_context_limit(active_model, settings)
        if ctx_tokens > 0 and ctx_limit > 0:
            ctx_pct = (ctx_tokens / ctx_limit) * 100.0
            if ctx_pct >= ctx_warn:
                warnings.append(
                    f"Context window sudah **{ctx_pct:.1f}%** ({ctx_tokens // 1000}k / {ctx_limit // 1000}k) — pertimbangkan `/compact` atau chat baru agar hemat kuota."
                )

        # 2. Rolling 5-hour budget check
        if budget_5h > 0:
            used_5h = compute_5h_billable()
            pct_5h = (used_5h / budget_5h) * 100.0
            if pct_5h >= b5h_warn:
                warnings.append(
                    f"Pemakaian rolling 5-jam sudah **{pct_5h:.1f}%** ({used_5h / 1_000_000:.2f}M / {budget_5h / 1_000_000:.2f}M token). Pertimbangkan pakai model hemat untuk tugas ringan."
                )

        if warnings:
            msg = "> **Antigravity Usage Guard**\n> " + "\n> ".join(warnings)
            out = {
                "injectSteps": [
                    {
                        "systemMessage": {
                            "systemMessage": "",
                            "metadata": {"user_markdown": msg},
                        }
                    }
                ],
                "terminationBehavior": "",
            }
            print(json.dumps(out, ensure_ascii=False))
            return

        print("{}")
    except Exception:
        print("{}")


if __name__ == "__main__":
    main()
