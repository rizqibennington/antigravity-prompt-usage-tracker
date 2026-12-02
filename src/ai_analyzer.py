#!/usr/bin/env python3
"""
AI Usage Analyzer for Antigravity Prompt Usage Tracker.
Combines Gemini, Groq, and OpenRouter APIs (from .env) to analyze:
1. Most wasteful ("paling boros") vs most economical ("paling hemat") models
2. Value-for-money recommendations
3. Personalized prompt engineering tips & tricks based on actual usage history.
"""

import json
import os
import re
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from tracker import BASE_DIR, atomic_write_text, load_history, load_settings

ENV_PATH = BASE_DIR / ".env"
INSIGHTS_JSON = BASE_DIR / "ai_insights.json"
INSIGHTS_JS = BASE_DIR / "ai_insights.js"


def load_env() -> dict[str, str]:
    env = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                env[k] = v
    for k in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def parse_ts_epoch(ts: str) -> float:
    if not ts:
        return 0.0
    try:
        if ts.endswith("Z"):
            ts = ts[:-1] + "+00:00"
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def infer_model_tier(model_name: str) -> str:
    """Classify model capability tier so daily vs complex recommendations are never inverted."""
    m = (model_name or "").lower()
    if re.search(r"(?:^|[-_])(flash|mini|haiku|low)(?:$|[-_])", m):
        return "daily_light"
    if re.search(r"(?:^|[-_])(xhigh|high|opus|orchestrator)(?:$|[-_])", m):
        return "complex_high"
    if re.search(r"(?:^|[-_])medium(?:$|[-_])", m):
        return "daily_balanced"
    return "general"


def compute_analytics(records: list[dict]) -> dict:
    by_model: dict[str, dict] = defaultdict(lambda: {
        "model": "",
        "prompts": 0,
        "billableTokens": 0,
        "inputTokens": 0,
        "outputTokens": 0,
        "cacheReadTokens": 0,
        "modelCalls": 0,
        "workUnitsSum": 0.0,
        "tpwList": [],
        "writeEdits": 0,
        "cmdRuns": 0,
        "contextPctSum": 0.0,
        "maxBillable": 0,
        "lastUsedTs": 0.0,
        "lastUsedIso": "",
    })

    newest_ts = 0.0
    for r in records:
        m = r.get("model") or "Model Lama (Takeout)"
        d = by_model[m]
        d["model"] = m
        d["prompts"] += 1
        bill = int(r.get("billableTokens", 0))
        d["billableTokens"] += bill
        d["inputTokens"] += int(r.get("inputTokens", 0))
        d["outputTokens"] += int(r.get("outputTokens", 0))
        d["cacheReadTokens"] += int(r.get("cacheReadTokens", 0))
        d["modelCalls"] += int(r.get("modelCalls", 0))
        d["workUnitsSum"] += float(r.get("workUnits", 1.0))
        d["tpwList"].append(int(r.get("tokensPerWorkUnit", bill)))
        d["writeEdits"] += int(r.get("writeEdits", 0))
        d["cmdRuns"] += int(r.get("cmdRuns", 0))
        d["contextPctSum"] += float(r.get("contextPct", 0.0))
        if bill > d["maxBillable"]:
            d["maxBillable"] = bill
        ts_val = parse_ts_epoch(r.get("timestamp", ""))
        if ts_val > d["lastUsedTs"]:
            d["lastUsedTs"] = ts_val
            d["lastUsedIso"] = r.get("timestamp", "")
        if ts_val > newest_ts:
            newest_ts = ts_val

    # Detect whether newer-generation models (e.g. gemini-4) exist so retired older ones (e.g. gemini-3.8-flash) are flagged
    has_gen4 = any("gemini-4" in m.lower() for m in by_model)

    model_stats = []
    for m, d in by_model.items():
        if m in ("unknown", "Model Lama (Takeout)"):
            continue
        p = max(1, d["prompts"])
        tot_in_cache = d["inputTokens"] + d["cacheReadTokens"]
        cache_hit = round((d["cacheReadTokens"] / tot_in_cache) * 100, 1) if tot_in_cache > 0 else 0.0
        avg_bill = round(d["billableTokens"] / p)
        avg_work = round(d["workUnitsSum"] / p, 2)
        tok_per_work = round(d["billableTokens"] / d["workUnitsSum"]) if d["workUnitsSum"] > 0 else avg_bill
        tpw_sorted = sorted(d["tpwList"])
        mid = len(tpw_sorted) // 2
        median_tpw = (
            tpw_sorted[mid]
            if len(tpw_sorted) % 2 == 1
            else round((tpw_sorted[mid - 1] + tpw_sorted[mid]) / 2)
        ) if tpw_sorted else tok_per_work
        avg_calls = round(d["modelCalls"] / p, 2)
        avg_ctx = round(d["contextPctSum"] / p, 2)
        days_ago = round(max(0.0, (newest_ts - d["lastUsedTs"]) / 86400.0), 1) if newest_ts > 0 else 0.0
        is_legacy_gen = has_gen4 and ("gemini-3." in m.lower() or "gemini-2." in m.lower())
        is_active = (days_ago <= 5.5) and not is_legacy_gen
        tier = infer_model_tier(m)

        model_stats.append({
            "model": m,
            "tier": tier,
            "status": "active" if is_active else "legacy_inactive",
            "daysSinceLastUsed": days_ago,
            "prompts": d["prompts"],
            "totalBillable": d["billableTokens"],
            "avgBillablePerPrompt": avg_bill,
            "avgWorkUnitsPerPrompt": avg_work,
            "tokensPerWorkUnit": tok_per_work,
            "medianTokensPerWorkUnit": median_tpw,
            "writeEdits": d["writeEdits"],
            "cmdRuns": d["cmdRuns"],
            "avgCallsPerPrompt": avg_calls,
            "avgContextPct": avg_ctx,
            "cacheHitPct": cache_hit,
            "maxBillable": d["maxBillable"],
        })

    model_stats.sort(key=lambda x: x["tokensPerWorkUnit"], reverse=True)
    active_models = [m for m in model_stats if m["status"] == "active"]
    if not active_models:
        active_models = model_stats

    daily_candidates = [m["model"] for m in active_models if m["tier"] in ("daily_light", "daily_balanced", "general")]
    complex_candidates = [m["model"] for m in active_models if m["tier"] == "complex_high"]

    # Top 6 most wasteful prompts based on work-adjusted cost (tokensPerWorkUnit) with significant token spend
    known = [r for r in records if (r.get("model") or "") not in ("", "unknown", "Model Lama (Takeout)") and int(r.get("billableTokens", 0)) >= 20000]
    pool = known if known else records
    top_wasteful = sorted(pool, key=lambda x: int(x.get("tokensPerWorkUnit", x.get("billableTokens", 0))), reverse=True)[:6]
    top_samples = [
        {
            "model": r.get("model"),
            "surface": r.get("surface"),
            "billableTokens": r.get("billableTokens"),
            "workUnits": r.get("workUnits", 1.0),
            "tokensPerWorkUnit": r.get("tokensPerWorkUnit", r.get("billableTokens", 0)),
            "efficiencyLabel": r.get("efficiencyLabel", ""),
            "efficiencyReason": r.get("efficiencyReason", ""),
            "modelCalls": r.get("modelCalls"),
            "cacheHitPct": r.get("cacheHitPct", 0),
            "prompt": (r.get("prompt") or "")[:140],
        }
        for r in top_wasteful
    ]

    high_ctx_count = sum(1 for r in records if float(r.get("contextPct", 0)) >= 50.0)
    multi_call_count = sum(1 for r in records if int(r.get("modelCalls", 0)) >= 10 and int(r.get("writeEdits", 0)) + int(r.get("cmdRuns", 0)) <= 2)

    return {
        "totalRecords": len(records),
        "knownModelRecords": len(known),
        "highContextTurns": high_ctx_count,
        "heavySpinningLoopTurns": multi_call_count,
        "activeDailyCandidates": daily_candidates,
        "activeComplexCandidates": complex_candidates,
        "scoringNote": "tokensPerWorkUnit = billableTokens / workUnits. Hanya rekomendasikan model berstatus 'active' (JANGAN rekomendasikan model 'legacy_inactive' seperti gemini-3.8-flash yang sudah tidak aktif). Tugas Harian pilih dari tier daily_balanced/daily_light; Tugas Sulit WAJIB pilih dari tier complex_high (misal neon-high / hydrogen-high).",
        "modelStats": model_stats,
        "topWastefulPrompts": top_samples,
    }


def http_post_json(url: str, headers: dict, body: dict, timeout: int = 35) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def discover_groq_models(api_key: str) -> list[str]:
    """Fallback discovery if default Groq model IDs are rotated."""
    try:
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {api_key}", "User-Agent": "AntigravityUsageTracker/1.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        skip = ("whisper", "guard", "tts", "orpheus", "safeguard", "embed")
        return [
            m["id"]
            for m in data.get("data", [])
            if m.get("id") and not any(s in m["id"].lower() for s in skip)
        ]
    except Exception:
        return []


def call_groq(api_key: str, prompt: str, json_mode: bool = False) -> str:
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "AntigravityUsageTracker/1.0",
    }
    candidates = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b", "llama-3.3-70b-versatile"]
    tried = set()
    for round_idx in range(2):
        for model in candidates:
            if model in tried:
                continue
            tried.add(model)
            body = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 2048,
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            try:
                res = http_post_json(url, headers, body)
                msg = res["choices"][0]["message"]
                content = msg.get("content") or ""
                if content.strip():
                    return content
            except Exception:
                continue
        if round_idx == 0:
            candidates = discover_groq_models(api_key)
    raise RuntimeError("Groq request failed")


def call_openrouter(api_key: str, prompt: str, json_mode: bool = False) -> str:
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://antigravity.google",
        "X-Title": "Antigravity Prompt Usage Tracker",
    }
    for model in (
        "google/gemini-2.5-flash",
        "openai/gpt-4o-mini",
        "meta-llama/llama-3.3-70b-instruct:free",
    ):
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 2048,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            res = http_post_json(url, headers, body)
            content = res["choices"][0]["message"].get("content") or ""
            if content.strip():
                return content
        except Exception:
            continue
    raise RuntimeError("OpenRouter request failed")


def call_gemini(api_key: str, prompt: str, json_mode: bool = False) -> str:
    for model in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        headers = {"Content-Type": "application/json"}
        gen_cfg = {"temperature": 0.3, "maxOutputTokens": 2048}
        if "2.5" in model:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        try:
            res = http_post_json(url, headers, {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": gen_cfg,
            })
            parts = res.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            if text.strip():
                return text
        except Exception:
            continue
    raise RuntimeError("Gemini request failed")


def is_valid_insights(obj: dict | None) -> bool:
    if not isinstance(obj, dict):
        return False
    return bool(
        obj.get("summary")
        and isinstance(obj.get("dailyModel"), dict)
        and isinstance(obj.get("complexModel"), dict)
        and isinstance(obj.get("avoidModel"), dict)
    )


def extract_json_block(text: str) -> dict | None:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if m:
        text = m.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    try:
        return json.loads(text)
    except Exception:
        return None


def run_ai_analysis() -> dict:
    env = load_env()
    records = load_history()
    analytics = compute_analytics(records)

    stats_json = json.dumps(analytics, ensure_ascii=False, separators=(",", ":"))
    providers_used = []
    partial_notes = []

    # Step 1: Groq -> Fast quantitative pattern check
    if env.get("GROQ_API_KEY"):
        try:
            groq_prompt = (
                "Kamu analis efisiensi token AI yang adil berbasis HASIL KERJA (work-aware). "
                "Lihat `tokensPerWorkUnit` (biaya per unit kerja nyata), `avgWorkUnitsPerPrompt` (bobot kerja), `prompts` (jumlah sample), dan `cacheHitPct`. "
                "Berdasarkan data JSON berikut, tentukan secara tegas (max 250 kata, bahasa Indonesia):\n"
                "1) Model terbaik untuk TUGAS HARIAN (hemat tok/unit, sample cukup).\n"
                "2) Model terbaik untuk TUGAS SULIT / KOMPLEKS (mampu menyelesaikan kerja berat/multi-file dengan rasio tok/unit yang tetap masuk akal).\n"
                "3) Model yang SEBAIKNYA DIHINDARI karena terlalu boros per unit kerja.\n\n"
                f"DATA:\n{stats_json}"
            )
            groq_out = call_groq(env["GROQ_API_KEY"], groq_prompt)
            providers_used.append("Groq")
            partial_notes.append(f"[Analisis Groq]\n{groq_out}")
        except Exception as e:
            partial_notes.append(f"[Groq unavailable: {e}]")

    # Step 2: OpenRouter -> Value-for-money & prompt engineering critique
    if env.get("OPENROUTER_API_KEY"):
        try:
            or_prompt = (
                "Kamu konsultan optimasi kuota & pemilihan model AI. Dari data pemakaian user ini:\n"
                "1) Rekomendasikan strategi 3-tier model: Tugas Harian vs Tugas Sulit vs Model yang Dihindari (sebut angka nyata dari data!).\n"
                "2) Berikan 4 tips & trik prompt paling berdampak berdasarkan contoh prompt boros user.\n\n"
                f"DATA:\n{stats_json}"
            )
            or_out = call_openrouter(env["OPENROUTER_API_KEY"], or_prompt)
            providers_used.append("OpenRouter")
            partial_notes.append(f"[Analisis OpenRouter]\n{or_out}")
        except Exception as e:
            partial_notes.append(f"[OpenRouter unavailable: {e}]")

    # Step 3: Gemini -> Synthesize everything into strict JSON schema
    synthesis_prompt = (
        "Kamu adalah AI Usage & Model Strategist untuk Google Antigravity yang menilai secara ADIL berdasarkan HASIL KERJA & TIER MODEL.\n"
        "ATURAN WAJIB (JANGAN DILANGGAR):\n"
        "1. HANYA rekomendasikan model berstatus `active` untuk `dailyModel` dan `complexModel`. DILARANG KERAS merekomendasikan model `legacy_inactive` (seperti gemini-3.8-flash-high yang sudah pensiun/tidak tersedia lagi)!\n"
        "2. `dailyModel` WAJIB dipilih dari `activeDailyCandidates` (tier `daily_balanced` / `daily_light`, misal `gemini-4-neon-medium` atau `gemini-4-hydrogen-medium`) dengan efisiensi `tokensPerWorkUnit` terbaik & sample cukup.\n"
        "3. `complexModel` WAJIB dipilih dari `activeComplexCandidates` (tier `complex_high`, misal `gemini-4-neon-high` atau `gemini-4-hydrogen-high`) — JANGAN PERNAH pilih model `flash` atau `medium` untuk tugas sulit!\n"
        "4. `avoidModel` pilih model dengan rasio `tokensPerWorkUnit` paling boros (sebutkan jumlah sample jika masih kecil agar objektif).\n"
        "5. JANGAN pakai tanda backtick (`) atau markdown bold (**) di dalam teks JSON — tulis teks biasa yang rapi!\n\n"
        "Format JSON WAJIB persis seperti ini (bahasa Indonesia, tajam, langsung to the point):\n"
        "{\n"
        '  "summary": "Strategi langsung & tajam (3-4 kalimat, TANPA backtick): sebutkan model aktif terbaik untuk tugas harian, model flagship/high terbaik untuk tugas sulit (seperti neon-high/hydrogen-high), model yang sebaiknya dihindari, dan alasan singkat berbasis angka.",\n'
        '  "dailyModel": {\n'
        '    "model": "nama model aktif dari activeDailyCandidates",\n'
        '    "reason": "alasan berbasis angka nyata (tok/unit kerja, cache hit %, jumlah prompt)",\n'
        '    "useWhen": "contoh tugas harian yang paling cocok (misal: bug fix ringan, tanya kode, edit 1-3 file)"\n'
        '  },\n'
        '  "complexModel": {\n'
        '    "model": "nama model aktif dari activeComplexCandidates",\n'
        '    "reason": "alasan kenapa paling jago & worth it untuk tugas berat (reasoning kuat + tetap efisien per unit kerja)",\n'
        '    "useWhen": "contoh tugas sulit yang cocok (misal: arsitektur fitur baru, refactor multi-file, debugging rumit)"\n'
        '  },\n'
        '  "avoidModel": {\n'
        '    "model": "nama model yang sebaiknya dihindari",\n'
        '    "reason": "alasan konkret kenapa boros (tok/unit kerja jauh lebih tinggi, cache rendah, atau over-spend)",\n'
        '    "alternative": "model aktif pengganti yang jauh lebih worth it beserta alasannya"\n'
        '  },\n'
        '  "wastefulHabits": ["kebiasaan boros spesifik 1 dari data user", "kebiasaan boros 2", "kebiasaan boros 3"],\n'
        '  "tipsAndTricks": [\n'
        '    {"title": "Judul Tip Konkret", "detail": "Langkah praktis & contoh prompt hemat sesuai kasus user"},\n'
        '    {"title": "Judul Tip 2", "detail": "..."}\n'
        '  ]\n'
        "}\n\n"
        f"DATA STATISTIK:\n{stats_json}\n\n"
        f"INSIGHT TAMBAHAN:\n" + "\n\n".join(partial_notes)
    )

    parsed = None
    if env.get("GEMINI_API_KEY"):
        try:
            gem_out = call_gemini(env["GEMINI_API_KEY"], synthesis_prompt, json_mode=True)
            cand = extract_json_block(gem_out)
            if is_valid_insights(cand):
                parsed = cand
                providers_used.append("Gemini")
        except Exception:
            pass

    # Fallback synthesis via Groq or OpenRouter if Gemini failed
    if not parsed and env.get("GROQ_API_KEY"):
        try:
            fallback_out = call_groq(env["GROQ_API_KEY"], synthesis_prompt + "\nOutput HANYA JSON valid.", json_mode=True)
            cand = extract_json_block(fallback_out)
            if is_valid_insights(cand):
                parsed = cand
                providers_used.append("Groq")
        except Exception:
            pass

    if not parsed and env.get("OPENROUTER_API_KEY"):
        try:
            fallback_out = call_openrouter(env["OPENROUTER_API_KEY"], synthesis_prompt + "\nOutput HANYA JSON valid.", json_mode=True)
            cand = extract_json_block(fallback_out)
            if is_valid_insights(cand):
                parsed = cand
                providers_used.append("OpenRouter")
        except Exception:
            pass

    if not parsed:
        providers_used = ["Local Analytics"]
        # Deterministic fallback respecting active models & capability tiers
        ms = analytics["modelStats"]
        active = [m for m in ms if m.get("status") == "active"] or ms
        daily_pool = [m for m in active if m.get("tier") in ("daily_light", "daily_balanced", "general") and m["prompts"] >= 5] or [m for m in active if m.get("tier") in ("daily_light", "daily_balanced")] or active
        complex_pool = [m for m in active if m.get("tier") == "complex_high" and m["prompts"] >= 5] or [m for m in active if m.get("tier") == "complex_high"] or active

        by_daily = sorted(daily_pool, key=lambda x: x["tokensPerWorkUnit"])
        by_complex = sorted(complex_pool, key=lambda x: x["tokensPerWorkUnit"])
        by_worst = sorted(active, key=lambda x: x["tokensPerWorkUnit"], reverse=True)

        daily = by_daily[0] if by_daily else {"model": "-", "tokensPerWorkUnit": 0, "cacheHitPct": 0}
        heavy = by_complex[0] if by_complex else daily
        avoid = by_worst[0] if by_worst else {"model": "-", "tokensPerWorkUnit": 0}

        parsed = {
            "summary": (
                f"Gunakan {daily['model']} sebagai model harian ({daily['tokensPerWorkUnit']:,} tok/unit kerja), "
                f"naikkan ke {heavy['model']} khusus tugas berat multi-file (rata-rata {heavy.get('avgWorkUnitsPerPrompt', 0)} unit kerja/prompt), "
                f"dan hindari {avoid['model']} karena biayanya paling tinggi ({avoid['tokensPerWorkUnit']:,} tok/unit kerja)."
            ),
            "dailyModel": {
                "model": daily["model"],
                "reason": f"Paling efisien ({daily['tokensPerWorkUnit']:,} tok/unit kerja, cache hit {daily['cacheHitPct']}%).",
                "useWhen": "Coding rutin, tanya jawab cepat, edit 1–3 file, dan iterasi harian.",
            },
            "complexModel": {
                "model": heavy["model"],
                "reason": f"Mampu menangani beban kerja tertinggi ({heavy.get('avgWorkUnitsPerPrompt', 0)} unit kerja/prompt) dengan biaya {heavy['tokensPerWorkUnit']:,} tok/unit.",
                "useWhen": "Refactoring besar, bangun fitur end-to-end multi-file, dan debugging kompleks.",
            },
            "avoidModel": {
                "model": avoid["model"],
                "reason": f"Biaya per unit kerja tertinggi ({avoid['tokensPerWorkUnit']:,} tok/unit kerja).",
                "alternative": f"Ganti dengan {daily['model']} untuk harian atau {heavy['model']} untuk tugas berat.",
            },
            "wastefulHabits": [
                f"Ada {analytics['highContextTurns']} prompt dijalankan saat context window >= 50%.",
                f"Ada {analytics['heavySpinningLoopTurns']} prompt memicu >= 10x loop model dengan aksi edit/command minim.",
            ],
            "tipsAndTricks": [
                {"title": "Gunakan /compact secara berkala", "detail": "Saat context >50%, setiap prompt baru ikut mengirim ulang riwayat besar."},
                {"title": "Tulis scope file yang spesifik", "detail": "Sebutkan nama file/fungsi langsung agar agent tidak melakukan banyak tool call pencarian."},
            ],
        }

    result = {
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(),
        "providersUsed": list(dict.fromkeys(providers_used)),
        "analytics": analytics,
        "insights": parsed,
    }

    atomic_write_text(INSIGHTS_JSON, json.dumps(result, ensure_ascii=False, indent=2))
    atomic_write_text(
        INSIGHTS_JS,
        "window.ANTIGRAVITY_AI_INSIGHTS = " + json.dumps(result, ensure_ascii=False) + ";\n",
    )
    return result


if __name__ == "__main__":
    res = run_ai_analysis()
    print("AI Analysis complete! Providers used:", ", ".join(res["providersUsed"]) or "Local Fallback")
    print("Summary:", res["insights"].get("summary", ""))
