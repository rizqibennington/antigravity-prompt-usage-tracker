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

from tracker import BASE_DIR, load_history, load_settings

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
        "writeEdits": 0,
        "cmdRuns": 0,
        "contextPctSum": 0.0,
        "maxBillable": 0,
    })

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
        d["writeEdits"] += int(r.get("writeEdits", 0))
        d["cmdRuns"] += int(r.get("cmdRuns", 0))
        d["contextPctSum"] += float(r.get("contextPct", 0.0))
        if bill > d["maxBillable"]:
            d["maxBillable"] = bill

    model_stats = []
    for m, d in by_model.items():
        p = max(1, d["prompts"])
        tot_in_cache = d["inputTokens"] + d["cacheReadTokens"]
        cache_hit = round((d["cacheReadTokens"] / tot_in_cache) * 100, 1) if tot_in_cache > 0 else 0.0
        avg_bill = round(d["billableTokens"] / p)
        avg_work = round(d["workUnitsSum"] / p, 2)
        tok_per_work = round(d["billableTokens"] / d["workUnitsSum"]) if d["workUnitsSum"] > 0 else avg_bill
        avg_calls = round(d["modelCalls"] / p, 2)
        avg_ctx = round(d["contextPctSum"] / p, 2)
        model_stats.append({
            "model": m,
            "prompts": d["prompts"],
            "totalBillable": d["billableTokens"],
            "avgBillablePerPrompt": avg_bill,
            "avgWorkUnitsPerPrompt": avg_work,
            "tokensPerWorkUnit": tok_per_work,
            "writeEdits": d["writeEdits"],
            "cmdRuns": d["cmdRuns"],
            "avgCallsPerPrompt": avg_calls,
            "avgContextPct": avg_ctx,
            "cacheHitPct": cache_hit,
            "maxBillable": d["maxBillable"],
        })

    model_stats.sort(key=lambda x: x["tokensPerWorkUnit"], reverse=True)

    # Top 8 most wasteful prompts based on work-adjusted cost (tokensPerWorkUnit) with significant token spend
    known = [r for r in records if (r.get("model") or "") not in ("", "unknown", "Model Lama (Takeout)") and int(r.get("billableTokens", 0)) >= 20000]
    pool = known if known else records
    top_wasteful = sorted(pool, key=lambda x: int(x.get("tokensPerWorkUnit", x.get("billableTokens", 0))), reverse=True)[:8]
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
            "prompt": (r.get("prompt") or "")[:160],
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
        "scoringNote": "tokensPerWorkUnit = billableTokens / workUnits (menghitung edit/tulis file, eksekusi command, riset, dan output). Semakin kecil tokensPerWorkUnit = semakin efisien/value for money. Tugas besar yang banyak edit/command dianggap produktif, bukan boros.",
        "modelStats": [m for m in model_stats if m["model"] not in ("unknown", "Model Lama (Takeout)")],
        "topWastefulPrompts": top_samples,
    }


def http_post_json(url: str, headers: dict, body: dict, timeout: int = 35) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def call_groq(api_key: str, prompt: str) -> str:
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "AntigravityUsageTracker/1.0",
    }
    for model in ("llama-3.3-70b-versatile", "llama-3.1-8b-instant"):
        try:
            res = http_post_json(url, headers, {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 1200,
            })
            return res["choices"][0]["message"]["content"]
        except Exception:
            continue
    raise RuntimeError("Groq request failed")


def call_openrouter(api_key: str, prompt: str) -> str:
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://antigravity.google",
        "X-Title": "Antigravity Prompt Usage Tracker",
    }
    for model in (
        "google/gemini-2.5-flash",
        "meta-llama/llama-3.3-70b-instruct:free",
        "openai/gpt-4o-mini",
    ):
        try:
            res = http_post_json(url, headers, {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 1200,
            })
            return res["choices"][0]["message"]["content"]
        except Exception:
            continue
    raise RuntimeError("OpenRouter request failed")


def call_gemini(api_key: str, prompt: str, json_mode: bool = False) -> str:
    for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        headers = {"Content-Type": "application/json"}
        gen_cfg = {"temperature": 0.3, "maxOutputTokens": 1800}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        try:
            res = http_post_json(url, headers, {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": gen_cfg,
            })
            return res["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            continue
    raise RuntimeError("Gemini request failed")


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

    stats_json = json.dumps(analytics, ensure_ascii=False, indent=2)
    providers_used = []
    partial_notes = []

    # Step 1: Groq -> Fast quantitative pattern check
    if env.get("GROQ_API_KEY"):
        try:
            groq_prompt = (
                "Kamu analis efisiensi token AI yang adil berbasis HASIL KERJA (work-aware). "
                "Jangan menilai boros hanya dari besaran token mentah — lihat `tokensPerWorkUnit` (biaya per unit kerja nyata: edit/tulis file, eksekusi command, output) dan `cacheHitPct`. "
                "Berdasarkan data JSON berikut, identifikasi singkat (max 250 kata, bahasa Indonesia): "
                "(1) model mana yang paling efisien vs paling boros PER UNIT KERJA (`tokensPerWorkUnit`), "
                "(2) penyebab pemborosan nyata (cache miss 0% pada pertanyaan pendek, atau loop muter-muter tanpa hasil kerja).\n\n"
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
                "Kamu konsultan prompt engineering & optimasi kuota AI. Dari data berikut, berikan 4 tips konkret "
                "cara menulis prompt agar hemat token tapi tetap akurat, serta rekomendasi kapan pakai model Flash vs Neon/Hydrogen/Claude.\n\n"
                f"DATA:\n{stats_json}"
            )
            or_out = call_openrouter(env["OPENROUTER_API_KEY"], or_prompt)
            providers_used.append("OpenRouter")
            partial_notes.append(f"[Analisis OpenRouter]\n{or_out}")
        except Exception as e:
            partial_notes.append(f"[OpenRouter unavailable: {e}]")

    # Step 3: Gemini -> Synthesize everything into strict JSON schema
    synthesis_prompt = (
        "Kamu adalah AI Usage & Cost Optimizer untuk Google Antigravity yang menilai secara ADIL berdasarkan HASIL KERJA.\n"
        "PENTING: Jangan mencap tugas besar (banyak edit/tulis file/command/output) sebagai boros hanya karena total tokennya besar. "
        "Gunakan `tokensPerWorkUnit` (token per unit kerja nyata) sebagai patokan utama efisiensi dan Value for Money!\n"
        "Gabungkan data statistik aktual user DAN insight dari analis lain (jika ada) menjadi JSON valid berbahasa Indonesia.\n"
        "Format JSON WAJIB persis seperti ini:\n"
        "{\n"
        '  "summary": "Ringkasan eksekutif 2-3 kalimat tentang pola pemakaian user",\n'
        '  "mostWasteful": {"model": "nama model", "reason": "alasan singkat berdasar angka rata-rata token & tool calls"},\n'
        '  "mostEconomical": {"model": "nama model", "reason": "alasan singkat berdasar angka rata-rata token & cache"},\n'
        '  "bestValueForMoney": {"model": "nama model", "reason": "keseimbangan terbaik antara kemampuan dan hemat kuota"},\n'
        '  "wastefulHabits": ["kebiasaan boros 1 dari data", "kebiasaan boros 2", "kebiasaan boros 3"],\n'
        '  "tipsAndTricks": [\n'
        '    {"title": "Judul Tip", "detail": "Penjelasan praktis & contoh cara prompt hemat"},\n'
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
            parsed = extract_json_block(gem_out)
            if parsed:
                providers_used.append("Gemini")
        except Exception:
            pass

    # Fallback synthesis via Groq or OpenRouter if Gemini failed
    if not parsed and env.get("GROQ_API_KEY"):
        try:
            fallback_out = call_groq(env["GROQ_API_KEY"], synthesis_prompt + "\nOutput HANYA JSON valid.")
            parsed = extract_json_block(fallback_out)
        except Exception:
            pass

    if not parsed and env.get("OPENROUTER_API_KEY"):
        try:
            fallback_out = call_openrouter(env["OPENROUTER_API_KEY"], synthesis_prompt + "\nOutput HANYA JSON valid.")
            parsed = extract_json_block(fallback_out)
        except Exception:
            pass

    if not parsed:
        # Deterministic fallback if all APIs are offline
        ms = analytics["modelStats"]
        wasteful = ms[0]["model"] if ms else "-"
        economical = ms[-1]["model"] if ms else "-"
        parsed = {
            "summary": "Analisis lokal selesai. Gunakan model Flash untuk tugas ringan dan lakukan /compact saat context >50%.",
            "mostWasteful": {"model": wasteful, "reason": "Rata-rata token per prompt tertinggi di history kamu."},
            "mostEconomical": {"model": economical, "reason": "Rata-rata token per prompt paling rendah."},
            "bestValueForMoney": {"model": "gemini-3.8-flash-high", "reason": "Hemat token per turn namun cukup kuat untuk mayoritas tugas harian."},
            "wastefulHabits": [
                f"Ada {analytics['highContextTurns']} prompt dijalankan saat context window >= 50%.",
                f"Ada {analytics['heavyAgentLoopTurns']} prompt memicu >= 5 kali pemanggilan model dalam satu giliran.",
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

    INSIGHTS_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    INSIGHTS_JS.write_text(
        "window.ANTIGRAVITY_AI_INSIGHTS = " + json.dumps(result, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )
    return result


if __name__ == "__main__":
    res = run_ai_analysis()
    print("AI Analysis complete! Providers used:", ", ".join(res["providersUsed"]) or "Local Fallback")
    print("Summary:", res["insights"].get("summary", ""))
