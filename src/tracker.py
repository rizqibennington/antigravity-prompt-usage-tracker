#!/usr/bin/env python3
"""
Antigravity Global Prompt Usage Tracker (Stop Hook)
Works across Antigravity App, IDE, and CLI via ~/.gemini/config/hooks.json.
Reads exact token usage from transcript.jsonl and logs per-prompt history.
"""

import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SETTINGS_PATH = BASE_DIR / "settings.json"
HISTORY_JSONL = BASE_DIR / "history.jsonl"
HISTORY_JS = BASE_DIR / "history_data.js"

DEFAULT_SETTINGS = {
    "five_hour_token_budget": 5_000_000,
    "daily_token_budget": 20_000_000,
    "context_limits": {
        "gemini": 1_000_000,
        "claude": 200_000,
        "gpt": 400_000,
        "default": 1_000_000,
    },
}


def load_settings() -> dict:
    if SETTINGS_PATH.exists():
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                merged = dict(DEFAULT_SETTINGS)
                merged.update(data)
                return merged
        except Exception:
            pass
    return dict(DEFAULT_SETTINGS)


def detect_surface(transcript_path: str) -> str:
    p = (transcript_path or "").replace("\\", "/").lower()
    if "antigravity-cli" in p:
        return "CLI"
    if "antigravity-ide" in p:
        return "IDE"
    if "antigravity" in p:
        return "App"
    return "Unknown"


def get_context_limit(model_name: str, settings: dict) -> int:
    limits = settings.get("context_limits", DEFAULT_SETTINGS["context_limits"])
    m = (model_name or "").lower()
    for key, val in limits.items():
        if key != "default" and key.lower() in m:
            return int(val)
    return int(limits.get("default", 1_000_000))


def clean_prompt_text(raw: str) -> str:
    if not raw:
        return ""
    m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", raw, re.DOTALL)
    text = m.group(1) if m else raw
    text = re.sub(r"\s+", " ", text).strip()
    return text[:300]


def extract_model_from_settings(raw: str) -> str:
    if not raw or "Model Selection" not in raw:
        return ""
    m = re.search(r"Model Selection`\s+from\s+.*?\s+to\s+(.+?)\.(?:\s|$|<)", raw)
    if m:
        name = m.group(1).strip().lower()
        name = re.sub(r"[()]", "", name)
        name = re.sub(r"\s+", "-", name).strip("-")
        return name
    return ""


def parse_transcript_turns(transcript_path: str) -> list[dict]:
    """Parse transcript.jsonl into a list of user-turn summaries."""
    path = Path(transcript_path)
    if not path.exists():
        return []

    steps = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    steps.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except Exception:
        return []

    turns = []
    current_turn = None
    active_model = ""

    for step in steps:
        stype = step.get("type", "")
        if stype == "USER_INPUT":
            raw_content = step.get("content", "")
            detected = extract_model_from_settings(raw_content)
            if detected:
                active_model = detected
            if current_turn is not None:
                turns.append(current_turn)
            current_turn = {
                "user_step_index": step.get("step_index", 0),
                "last_step_index": step.get("step_index", 0),
                "started_at": step.get("created_at", ""),
                "ended_at": step.get("created_at", ""),
                "prompt": clean_prompt_text(raw_content),
                "model": active_model,
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "output_tokens": 0,
                "context_tokens": 0,
                "model_calls": 0,
            }
        elif stype == "PLANNER_RESPONSE" and current_turn is not None:
            inp = int(step.get("input_tokens") or 0)
            cache = int(step.get("cache_read_tokens") or 0)
            out = int(step.get("output_tokens") or 0)
            current_turn["input_tokens"] += inp
            current_turn["cache_read_tokens"] += cache
            current_turn["output_tokens"] += out
            current_turn["context_tokens"] = inp + cache
            current_turn["model_calls"] += 1
            current_turn["last_step_index"] = step.get("step_index", current_turn["last_step_index"])
            if step.get("created_at"):
                current_turn["ended_at"] = step["created_at"]
            if step.get("model"):
                active_model = step["model"]
                current_turn["model"] = step["model"]
            elif not current_turn["model"] and active_model:
                current_turn["model"] = active_model

    if current_turn is not None:
        turns.append(current_turn)

    return turns


def load_history() -> list[dict]:
    if not HISTORY_JSONL.exists():
        return []
    records = []
    try:
        with open(HISTORY_JSONL, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except Exception:
        pass
    return records


def write_history_js(records: list[dict], settings: dict) -> None:
    payload = {
        "updatedAt": datetime.now(timezone.utc).astimezone().isoformat(),
        "settings": settings,
        "records": records[-2000:],  # Keep latest 2000 records in dashboard JS
    }
    tmp_path = HISTORY_JS.with_suffix(".js.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write("window.ANTIGRAVITY_USAGE_DATA = ")
        json.dump(payload, f, ensure_ascii=False)
        f.write(";\n")
    os.replace(tmp_path, HISTORY_JS)


def write_history_files(records: list[dict], settings: dict) -> None:
    records.sort(key=lambda r: r.get("timestamp", ""))
    tmp_jsonl = HISTORY_JSONL.with_suffix(".jsonl.tmp")
    with open(tmp_jsonl, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp_jsonl, HISTORY_JSONL)
    write_history_js(records, settings)


def normalize_turn_key(rec: dict) -> str:
    """Stable unique key per user prompt turn: conversationId:userStepIndex."""
    rid = rec.get("id", "")
    parts = rid.split(":")
    if len(parts) >= 2:
        return f"{parts[0]}:{parts[1]}"
    return rid


def upsert_records(records: list[dict], new_recs: list[dict]) -> tuple[list[dict], int]:
    """Merge new_recs into records, replacing partial turns with newer complete turns."""
    by_key: dict[str, dict] = {}
    for r in records:
        k = normalize_turn_key(r)
        if not k:
            continue
        prev = by_key.get(k)
        if prev is None or int(r.get("lastStepIndex", 0)) >= int(prev.get("lastStepIndex", 0)):
            r["id"] = k
            by_key[k] = r

    changed = 0
    for r in new_recs:
        k = normalize_turn_key(r)
        if not k:
            continue
        r["id"] = k
        prev = by_key.get(k)
        if prev is None:
            by_key[k] = r
            changed += 1
        else:
            if (
                int(r.get("lastStepIndex", 0)) > int(prev.get("lastStepIndex", 0))
                or int(r.get("totalTokens", 0)) > int(prev.get("totalTokens", 0))
            ):
                by_key[k] = r
                changed += 1

    merged = list(by_key.values())
    merged.sort(key=lambda r: r.get("timestamp", ""))
    return merged, changed


def sync_recent_transcripts(hours: int = 24) -> int:
    """Fast incremental sync of recently modified Antigravity transcripts (App, IDE, CLI)."""
    gemini_dir = Path.home() / ".gemini"
    settings = load_settings()
    records = load_history()
    cutoff_ts = datetime.now(timezone.utc).timestamp() - (hours * 3600)

    candidates: list[dict] = []
    for root_name in ("antigravity", "antigravity-ide", "antigravity-cli"):
        brain_dir = gemini_dir / root_name / "brain"
        if not brain_dir.exists():
            continue
        for transcript_path in brain_dir.glob("*/.system_generated/logs/transcript.jsonl"):
            try:
                if transcript_path.stat().st_mtime < cutoff_ts:
                    continue
            except OSError:
                continue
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

    if not candidates:
        return 0

    merged, changed = upsert_records(records, candidates)
    if changed > 0:
        write_history_files(merged, settings)
    return changed


def record_turn(
    conversation_id: str,
    transcript_path: str,
    surface: str,
    cwd: str,
    fallback_model: str,
    fallback_prompt: str,
    turn: dict,
    settings: dict,
    existing_keys: set,
) -> dict | None:
    dedup_key = f"{conversation_id}:{turn['user_step_index']}"
    if dedup_key in existing_keys:
        return None

    model = turn.get("model") or fallback_model or "Model Lama (Takeout)"
    if model.lower() == "unknown":
        model = "Model Lama (Takeout)"
    ctx_limit = get_context_limit(model, settings)
    ctx_tokens = turn.get("context_tokens", 0)
    ctx_pct = round((ctx_tokens / ctx_limit) * 100, 2) if ctx_limit > 0 else 0.0

    inp = turn.get("input_tokens", 0)
    cache = turn.get("cache_read_tokens", 0)
    out = turn.get("output_tokens", 0)
    billable_tokens = inp + out
    total_tokens = inp + cache + out

    # Skip records with no token telemetry (e.g. legacy transcripts without usage metadata)
    if total_tokens <= 0:
        return None

    budget_5h = int(settings.get("five_hour_token_budget", 5_000_000))
    turn_budget_pct = round((billable_tokens / budget_5h) * 100, 3) if budget_5h > 0 else 0.0

    ts = turn.get("ended_at") or datetime.now(timezone.utc).isoformat()
    prompt_text = turn.get("prompt") or clean_prompt_text(fallback_prompt)

    rec = {
        "id": dedup_key,
        "lastStepIndex": int(turn.get("last_step_index", 0)),
        "timestamp": ts,
        "surface": surface,
        "conversationId": conversation_id,
        "model": model,
        "cwd": cwd or "",
        "prompt": prompt_text,
        "modelCalls": turn.get("model_calls", 0),
        "inputTokens": inp,
        "cacheReadTokens": cache,
        "outputTokens": out,
        "billableTokens": billable_tokens,
        "totalTokens": total_tokens,
        "contextTokens": ctx_tokens,
        "contextLimit": ctx_limit,
        "contextPct": ctx_pct,
        "turnBudgetPct": turn_budget_pct,
    }
    return rec


def main() -> None:
    try:
        raw_stdin = sys.stdin.read().strip()
        if not raw_stdin:
            print("{}")
            return
        payload = json.loads(raw_stdin)

        conversation_id = payload.get("conversationId", "unknown")
        transcript_path = payload.get("transcriptPath", "")
        model_name = payload.get("modelName", "")
        last_user_input = payload.get("lastUserInput", "")
        cwd = payload.get("cwd", "")
        surface = detect_surface(transcript_path)

        settings = load_settings()
        records = load_history()

        turns = parse_transcript_turns(transcript_path)
        if turns:
            latest_turn = turns[-1]
            # Only log if the model actually ran at least once for this turn
            if latest_turn.get("model_calls", 0) > 0:
                rec = record_turn(
                    conversation_id=conversation_id,
                    transcript_path=transcript_path,
                    surface=surface,
                    cwd=cwd,
                    fallback_model=model_name,
                    fallback_prompt=last_user_input,
                    turn=latest_turn,
                    settings=settings,
                    existing_keys=set(),
                )
                if rec:
                    merged, changed = upsert_records(records, [rec])
                    if changed > 0:
                        write_history_files(merged, settings)
    except Exception:
        # Never block or fail Antigravity execution loop
        pass
    finally:
        print("{}")


if __name__ == "__main__":
    main()
