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
import threading
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SETTINGS_PATH = BASE_DIR / "settings.json"
HISTORY_JSONL = BASE_DIR / "history.jsonl"
HISTORY_JS = BASE_DIR / "history_data.js"

DEFAULT_SETTINGS = {
    "five_hour_token_budget": 5_000_000,
    "weekly_token_budget": 50_000_000,
    "enable_in_chat_warnings": True,
    "context_warn_pct": 60,
    "budget_5h_warn_pct": 80,
    "context_limits": {
        "gemini": 1_000_000,
        "claude": 1_000_000,
        "gpt": 400_000,
        "default": 1_000_000,
    },
}


def atomic_write_text(path: Path, content: str) -> None:
    """Thread- and process-safe atomic file write with Windows retry backoff."""
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(content)
        for attempt in range(6):
            try:
                os.replace(tmp_path, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.03 * (attempt + 1))
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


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


WRITE_TOOLS = {
    "write_file",
    "edit_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
}
EXEC_TOOLS = {
    "run_command",
    "invoke_subagent",
    "run_workflow",
}
READ_TOOLS = {
    "read_file",
    "view_file",
    "grep_search",
    "list_dir",
    "find_by_name",
    "search_web",
    "view_file_outline",
    "view_code_item",
    "read_url_content",
}


def compute_work_efficiency(
    billable_tokens: int,
    input_tokens: int,
    cache_read_tokens: int,
    output_tokens: int,
    model_calls: int,
    write_edits: int,
    cmd_runs: int,
    read_ops: int,
) -> dict:
    """
    Fair, work-aware efficiency scoring.
    Distinguishes productive big tasks (many edits/commands/outputs) from true waste
    (high tokens spent with tiny output, cold cache miss, or excessive spinning loops).
    """
    tot_in_cache = input_tokens + cache_read_tokens
    cache_hit_pct = round((cache_read_tokens / tot_in_cache) * 100, 1) if tot_in_cache > 0 else 0.0

    # Weighted concrete work delivered in this turn
    work_units = (
        1.0
        + (write_edits * 2.5)
        + (cmd_runs * 1.5)
        + (min(read_ops, 8) * 0.4)
        + (output_tokens / 800.0)
    )
    work_units = round(work_units, 2)
    tokens_per_work = round(billable_tokens / work_units) if work_units > 0 else billable_tokens

    # Determine fair class + clear reason
    reasons = []
    if write_edits > 0:
        reasons.append(f"{write_edits} edit/tulis file")
    if cmd_runs > 0:
        reasons.append(f"{cmd_runs} command")
    if read_ops > 0:
        reasons.append(f"{read_ops} baca/cari")
    if cache_hit_pct < 30 and input_tokens >= 30_000:
        reasons.append(f"cache rendah ({cache_hit_pct:.0f}%)")
    elif cache_hit_pct >= 80:
        reasons.append(f"cache tinggi ({cache_hit_pct:.0f}%)")
    if model_calls >= 12 and (write_edits + cmd_runs) <= 2:
        reasons.append(f"loop panjang ({model_calls}x)")

    if tokens_per_work <= 12_000 and billable_tokens < 80_000:
        rank, label = 1, "Sangat Efisien"
    elif billable_tokens >= 60_000 and work_units >= 5.0 and tokens_per_work <= 30_000:
        rank, label = 2, "Produktif (Tugas Besar)"
    elif tokens_per_work <= 30_000:
        rank, label = 3, "Wajar"
    elif tokens_per_work <= 65_000 and not (billable_tokens >= 150_000 and work_units < 3.0):
        rank, label = 4, "Overhead"
    else:
        rank, label = 5, "Boros"

    reason_text = ", ".join(reasons) if reasons else f"output {output_tokens} token"
    return {
        "workUnits": work_units,
        "tokensPerWorkUnit": tokens_per_work,
        "cacheHitPct": cache_hit_pct,
        "efficiencyRank": rank,
        "efficiencyLabel": label,
        "efficiencyReason": f"{tokens_per_work:,} tok/unit kerja ({reason_text})",
    }


GENERIC_DIRS = {
    "", "users", "home", Path.home().name.lower(), "desktop", "documents", "downloads",
    "windows", "system32", "temp", "tmp", "src", "app", "config", ".gemini",
    "antigravity", "brain", "logs", ".system_generated", "project", "projects",
    "www", "htdocs", "scratch", "repos", "workspace", "workspaces", "code", "dev",
}


def detect_project_name(cwd: str, touched_paths: list[str]) -> str:
    """Infer clean project/workspace folder name from cwd or touched file paths."""
    def extract_from_path(raw_path: str) -> str:
        if not raw_path:
            return ""
        p = raw_path.strip().strip('"').strip("'").replace("\\", "/")
        parts = [seg for seg in p.split("/") if seg and ":" not in seg]
        if not parts:
            return ""
        # Check known container roots like Project/<name>, www/<name>, scratch/<name>, repos/<name>
        for idx, seg in enumerate(parts[:-1]):
            if seg.lower() in ("project", "projects", "www", "htdocs", "scratch", "repos", "workspace", "workspaces", "code", "dev"):
                cand = parts[idx + 1]
                if cand.lower() not in GENERIC_DIRS and not cand.startswith("."):
                    return cand
        # Otherwise use parent directory of file (or last dir if directory path)
        for seg in reversed(parts):
            if "." in seg and seg == parts[-1]:
                continue
            if seg.lower() not in GENERIC_DIRS and not seg.startswith("."):
                return seg
        return ""

    if cwd:
        name = extract_from_path(cwd)
        if name:
            return name

    counts: dict[str, int] = {}
    for tp in touched_paths:
        name = extract_from_path(tp)
        if name:
            counts[name] = counts.get(name, 0) + 1
    if counts:
        return max(counts.items(), key=lambda kv: kv[1])[0]
    return "Umum / Tanpa Workspace"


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
                "write_edits": 0,
                "cmd_runs": 0,
                "read_ops": 0,
                "touched_paths": [],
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
            for tc in (step.get("tool_calls") or []):
                tname = str(tc.get("name") or "").lower()
                if tname in WRITE_TOOLS:
                    current_turn["write_edits"] += 1
                elif tname in EXEC_TOOLS:
                    current_turn["cmd_runs"] += 1
                elif tname in READ_TOOLS:
                    current_turn["read_ops"] += 1
                args = tc.get("args") or {}
                if isinstance(args, dict):
                    for k in ("Path", "TargetFile", "AbsolutePath", "DirectoryPath", "SearchPath", "Cwd"):
                        val = args.get(k)
                        if isinstance(val, str) and val.strip():
                            current_turn["touched_paths"].append(val.strip())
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
    ordered = sorted(records, key=lambda r: r.get("timestamp", ""))
    payload = {
        "updatedAt": datetime.now(timezone.utc).astimezone().isoformat(),
        "settings": settings,
        "records": ordered[-2000:],  # Keep latest 2000 records in dashboard JS
    }
    content = "window.ANTIGRAVITY_USAGE_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n"
    atomic_write_text(HISTORY_JS, content)


def write_history_files(records: list[dict], settings: dict) -> None:
    records.sort(key=lambda r: r.get("timestamp", ""))
    lines = "\n".join(json.dumps(rec, ensure_ascii=False) for rec in records) + ("\n" if records else "")
    atomic_write_text(HISTORY_JSONL, lines)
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
                or ("workUnits" in r and "workUnits" not in prev)
                or ("project" in r and "project" not in prev)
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
    write_edits = int(turn.get("write_edits", 0))
    cmd_runs = int(turn.get("cmd_runs", 0))
    read_ops = int(turn.get("read_ops", 0))
    model_calls = int(turn.get("model_calls", 0))
    project_name = detect_project_name(cwd, turn.get("touched_paths") or [])

    eff = compute_work_efficiency(
        billable_tokens=billable_tokens,
        input_tokens=inp,
        cache_read_tokens=cache,
        output_tokens=out,
        model_calls=model_calls,
        write_edits=write_edits,
        cmd_runs=cmd_runs,
        read_ops=read_ops,
    )

    rec = {
        "id": dedup_key,
        "lastStepIndex": int(turn.get("last_step_index", 0)),
        "timestamp": ts,
        "surface": surface,
        "conversationId": conversation_id,
        "model": model,
        "project": project_name,
        "cwd": cwd or "",
        "prompt": prompt_text,
        "modelCalls": model_calls,
        "writeEdits": write_edits,
        "cmdRuns": cmd_runs,
        "readOps": read_ops,
        "inputTokens": inp,
        "cacheReadTokens": cache,
        "outputTokens": out,
        "billableTokens": billable_tokens,
        "totalTokens": total_tokens,
        "contextTokens": ctx_tokens,
        "contextLimit": ctx_limit,
        "contextPct": ctx_pct,
        "turnBudgetPct": turn_budget_pct,
        **eff,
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
