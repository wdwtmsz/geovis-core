"""Company research + buyer query generation (shared by GEO free_snapshot and geovis-app).

Logic aligned with GEO free_snapshot.step2 (no CLI pause, no clients/ paths).
Returns plain dicts for any consumer (SaaS DB, CLI files, etc.).

Research is NOT a user-engine simulation — cheap web models (e.g. Perplexity Sonar)
are preferred for the web-summary step.

Iron rules:
  - No domain-template _fallback.
  - Structure: Gemini 直连 → OpenRouter Gemini → OpenRouter 可联网其它模型 → raise.
  - Web: Perplexity(便宜联网) → Gemini 直连搜索 → OpenRouter Gemini+web → OR 其它联网 → raise.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import requests

# Gemini 2.5 shuts down 2026-10-16 → default to 3.5 family
GEMINI_FLASH = os.environ.get("GEMINI_FLASH", "gemini-3.5-flash")
GEMINI_PRO = os.environ.get("GEMINI_PRO", "gemini-3.5-flash")


def _clean_json_text(raw: str) -> str:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*\n?", "", cleaned)
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    last = cleaned.rfind("}")
    if last != -1:
        cleaned = cleaned[: last + 1]
    return cleaned


def _gemini_usage_usd(usage: dict | None) -> float:
    """Estimate USD from Gemini usageMetadata (native API has no dollar field)."""
    if not usage:
        return 0.0
    try:
        prompt = int(usage.get("promptTokenCount") or 0)
        out = int(usage.get("candidatesTokenCount") or 0)
        thoughts = int(usage.get("thoughtsTokenCount") or 0)
        in_rate = float(os.environ.get("GEMINI_USD_PER_M_INPUT", "0.10"))
        out_rate = float(os.environ.get("GEMINI_USD_PER_M_OUTPUT", "0.40"))
        return (prompt / 1_000_000.0) * in_rate + ((out + thoughts) / 1_000_000.0) * out_rate
    except (TypeError, ValueError):
        return 0.0


def _web_research_prompt(name: str, domain: str) -> str:
    return (
        f"Search the web and give a detailed structured summary about: "
        f"{name} ({domain}) — what they sell, their main product lines, "
        f"who their target customers are, company background and scale, "
        f"and who their main competitors are. Write in English, be specific."
    )


def _or_gemini_model() -> str:
    return (
        os.environ.get("OPENROUTER_RESEARCH_MODEL")
        or os.environ.get("OPENROUTER_GEMINI_MODEL")
        or "google/gemini-3.5-flash"
    ).strip()


def _or_online_other_models() -> list[str]:
    """OpenRouter models that can web-search (native or via web plugin).

    Prefer built-in search families: Perplexity Sonar, then OpenAI/Anthropic with web plugin.
    """
    extras = [
        os.environ.get("OPENROUTER_RESEARCH_ONLINE_MODEL", "perplexity/sonar"),
        "perplexity/sonar",
        "openai/gpt-4o-mini",
        "anthropic/claude-3.5-haiku",
        "openai/gpt-4o",
    ]
    gem = _or_gemini_model()
    out: list[str] = []
    for m in extras:
        m = (m or "").strip()
        if not m or m == gem or m.startswith("google/gemini"):
            continue
        if m not in out:
            out.append(m)
    return out[:4]


def _perplexity_cost(data: dict[str, Any]) -> float:
    usage = data.get("usage") or {}
    raw_cost = usage.get("cost", 0)
    if isinstance(raw_cost, dict):
        try:
            return max(0.0, float(raw_cost.get("total_cost") or raw_cost.get("cost") or 0.0))
        except (TypeError, ValueError):
            return 0.0
    try:
        cost = float(raw_cost or 0.0)
    except (TypeError, ValueError):
        cost = 0.0
    if cost > 0:
        return cost
    try:
        pt = int(usage.get("prompt_tokens") or 0)
        ct = int(usage.get("completion_tokens") or 0)
        in_rate = float(os.environ.get("PERPLEXITY_USD_PER_M_INPUT", "1.0"))
        out_rate = float(os.environ.get("PERPLEXITY_USD_PER_M_OUTPUT", "1.0"))
        return (pt / 1_000_000.0) * in_rate + (ct / 1_000_000.0) * out_rate
    except (TypeError, ValueError):
        return 0.0


# ── Web summary channels ──────────────────────────────────────


def _fetch_web_summary_perplexity(name: str, domain: str) -> tuple[str, str, float]:
    """① Cheap native-search model — Research is not engine simulation."""
    api_key = os.environ.get("PERPLEXITY_API_KEY", "").strip()
    if not api_key:
        return "", "no_perplexity_key", 0.0
    model = os.environ.get("RESEARCH_PERPLEXITY_MODEL", "sonar").strip() or "sonar"
    try:
        r = requests.post(
            "https://api.perplexity.ai/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": _web_research_prompt(name, domain)}],
            },
            timeout=90,
        )
        if r.status_code >= 400:
            return "", f"perplexity_http_{r.status_code}", 0.0
        data = r.json()
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        if not text.strip():
            return "", "perplexity_empty", 0.0
        return text, f"perplexity:{model}", _perplexity_cost(data)
    except Exception as e:
        return "", f"perplexity_err:{type(e).__name__}", 0.0


def _fetch_web_summary_google(name: str, domain: str) -> tuple[str, str, float]:
    """② Google native Gemini + google_search tool."""
    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if not api_key:
        return "", "no_google_key", 0.0
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_FLASH}:generateContent?key={api_key}"
    )
    try:
        r = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": _web_research_prompt(name, domain)}]}],
                "tools": [{"google_search": {}}],
                "generationConfig": {"maxOutputTokens": 1200},
            },
            timeout=90,
        )
        if r.status_code != 200:
            return "", f"gemini_http_{r.status_code}", 0.0
        data = r.json()
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts)
        if not (text or "").strip():
            return "", "gemini_empty", 0.0
        return text, "gemini_search", _gemini_usage_usd(data.get("usageMetadata") or {})
    except Exception as e:
        return "", f"gemini_err:{type(e).__name__}", 0.0


def _openrouter_chat(
    *,
    models: list[str],
    prompt: str,
    with_web: bool,
    temperature: float = 0.3,
    max_tokens: int = 1600,
) -> tuple[str, float, str, str]:
    """
    Returns (content, cost, used_model, error).
    error empty on success.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return "", 0.0, "", "no_openrouter_key"
    if not models:
        return "", 0.0, "", "no_models"
    base = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    body: dict[str, Any] = {
        "model": models[0],
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if len(models) > 1:
        body["models"] = models[1:]
    if with_web:
        # native for Google/OpenAI/Anthropic/Perplexity; Exa for others
        body["plugins"] = [{"id": "web", "max_results": 5}]

    try:
        res = requests.post(
            f"{base.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=body,
            timeout=120,
        )
        if res.status_code >= 400:
            return "", 0.0, "", f"openrouter_http_{res.status_code}"
        data = res.json()
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        if not content.strip():
            return "", 0.0, "", "openrouter_empty"
        usage = data.get("usage") or {}
        cost = float(usage.get("cost") or 0.0)
        used = str(data.get("model") or models[0])
        return content, max(0.0, cost), used, ""
    except Exception as e:
        return "", 0.0, "", f"openrouter_err:{type(e).__name__}"


def _fetch_web_summary_openrouter_gemini(name: str, domain: str) -> tuple[str, str, float]:
    """③ OpenRouter Gemini + web plugin (native Google search when available)."""
    content, cost, used, err = _openrouter_chat(
        models=[_or_gemini_model()],
        prompt=_web_research_prompt(name, domain),
        with_web=True,
    )
    if err:
        return "", err, 0.0
    return content, f"openrouter_gemini_web:{used}", cost


def _fetch_web_summary_openrouter_online(name: str, domain: str) -> tuple[str, str, float]:
    """④ OpenRouter other models that can search (Sonar first, then plugin web)."""
    content, cost, used, err = _openrouter_chat(
        models=_or_online_other_models(),
        prompt=_web_research_prompt(name, domain),
        with_web=True,
    )
    if err:
        return "", err, 0.0
    return content, f"openrouter_online:{used}", cost


def _fetch_web_summary(name: str, domain: str) -> tuple[str, str, float]:
    """
    Web research channel order (not engine simulation):
      ① Perplexity Sonar (cheap + search)
      ② Gemini 直连 + google_search
      ③ OpenRouter Gemini + web
      ④ OpenRouter 其它可联网模型
    Raises if all channels fail.
    """
    errors: list[str] = []
    for label, fn in (
        ("perplexity", _fetch_web_summary_perplexity),
        ("gemini_direct", _fetch_web_summary_google),
        ("openrouter_gemini", _fetch_web_summary_openrouter_gemini),
        ("openrouter_online", _fetch_web_summary_openrouter_online),
    ):
        text, src, cost = fn(name, domain)
        if (text or "").strip():
            return text, src, cost
        errors.append(f"{label}:{src}")
    raise RuntimeError(
        "Research web summary failed on all channels: " + "; ".join(errors)
    )


# ── Structure (profile + queries JSON) ────────────────────────


def _structure_prompt(name: str, domain: str, research_text: str) -> str:
    ctx = research_text.strip()
    if not ctx:
        raise RuntimeError("Cannot structure research: empty research_text")
    return f"""You are a GEO analyst. Based on the following research about {name} ({domain}),
do two things:

RESEARCH NOTES:
---
{ctx[:6000]}
---

FIRST, write a concise business_profile object (use this exact key name):
{{
  "one_liner": "one English sentence, no marketing fluff",
  "core_business_en": "one sentence, no marketing fluff",
  "core_business_zh": "一句话中文,不要营销语言",
  "secondary_en": ["secondary line 1", "secondary line 2"],
  "secondary_zh": ["次要业务线1", "次要业务线2"],
  "target_buyer_en": "who they are and what situation they search in",
  "target_buyer_zh": "他们是什么人、什么场景下搜索",
  "search_context_en": "example of what a buyer would ask AI",
  "search_context_zh": "买家会向AI问什么的例子",
  "competitors": ["competitor1.com", "competitor2.com"]
}}

SECOND, generate exactly 12 search queries that real buyers would type into
ChatGPT or Perplexity.

RULES (any violation = invalid):
- NO brand names of ANY kind (not {name}, not competitors)
- NOT company marketing language
- NOT broad generic category words alone
- YES: buyer language, specific use scenario, verb-driven
- At least 6 "purchase" intent; rest "service"
- English only for "text"
- NO location-specific terms ("near me", city names)

Return ONLY valid JSON:
{{
  "business_profile": {{ ... }},
  "queries": [
    {{"text": "query 1", "category": "purchase", "zh": "中文1"}},
    {{"text": "query 2", "category": "service", "zh": "中文2"}}
  ]
}}
"""


def _parse_structure(raw: str) -> dict[str, Any] | None:
    try:
        data = json.loads(_clean_json_text(raw))
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    profile = data.get("business_profile") or data.get("business_summary")
    queries = data.get("queries")
    if not isinstance(profile, dict) or not isinstance(queries, list) or not queries:
        return None
    return data


def _structure_via_gemini(
    name: str, domain: str, research_text: str
) -> tuple[dict[str, Any] | None, float, str]:
    """① Gemini 直连. Returns (data|None, cost, error)."""
    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if not api_key:
        return None, 0.0, "GOOGLE_API_KEY not set"
    prompt = _structure_prompt(name, domain, research_text)
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_PRO}:generateContent?key={api_key}"
    )
    try:
        gr = requests.post(
            url,
            headers={"Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 4000, "temperature": 0.3},
            },
            timeout=120,
        )
        if gr.status_code != 200:
            return None, 0.0, f"gemini_http_{gr.status_code}"
        data = gr.json()
        parts = data["candidates"][0]["content"]["parts"]
        raw = "".join(p.get("text", "") for p in parts)
        parsed = _parse_structure(raw)
        if not parsed:
            return None, 0.0, "gemini unparseable structure JSON"
        cost = _gemini_usage_usd(data.get("usageMetadata") or {})
        return parsed, cost, ""
    except Exception as e:
        return None, 0.0, f"gemini_err:{type(e).__name__}: {e}"


def _structure_via_openrouter_gemini(
    name: str, domain: str, research_text: str
) -> tuple[dict[str, Any] | None, float, str]:
    """② OpenRouter Gemini only (notes already from web; web plugin optional)."""
    prompt = _structure_prompt(name, domain, research_text)
    content, cost, used, err = _openrouter_chat(
        models=[_or_gemini_model()],
        prompt=prompt,
        with_web=False,
        max_tokens=4000,
    )
    if err:
        return None, 0.0, err
    parsed = _parse_structure(content)
    if not parsed:
        return None, cost, f"openrouter_gemini unparseable ({used})"
    return parsed, cost, ""


def _structure_via_openrouter_online(
    name: str, domain: str, research_text: str
) -> tuple[dict[str, Any] | None, float, str]:
    """③ OpenRouter other models that can web-search (if notes thin / need refresh)."""
    prompt = _structure_prompt(name, domain, research_text)
    content, cost, used, err = _openrouter_chat(
        models=_or_online_other_models(),
        prompt=prompt,
        with_web=True,  # user rule: 其它模型也要能联网
        max_tokens=4000,
    )
    if err:
        return None, 0.0, err
    parsed = _parse_structure(content)
    if not parsed:
        return None, cost, f"openrouter_online unparseable ({used})"
    return parsed, cost, ""


def _structure_company(
    name: str, domain: str, research_text: str
) -> tuple[dict[str, Any], str, float]:
    """
    Structure channel order:
      ① Gemini 直连 → ② OpenRouter Gemini → ③ OpenRouter 可联网其它 → raise
    No domain-template fallback.
    """
    errors: list[str] = []
    for label, fn in (
        ("gemini_direct", _structure_via_gemini),
        ("openrouter_gemini", _structure_via_openrouter_gemini),
        ("openrouter_online", _structure_via_openrouter_online),
    ):
        structured, cost, err = fn(name, domain, research_text)
        if structured:
            return structured, label, float(cost or 0.0)
        errors.append(f"{label}: {err or 'failed'}")
    raise RuntimeError(
        "Research structure failed on all channels: " + "; ".join(errors)
    )


def research_company(name: str, domain: str) -> dict[str, Any]:
    """
    Shared research entrypoint.

    Returns:
      profile, queries, research_text, source, competitors, web_source, api_cost_usd

    Raises RuntimeError if web or structure cannot be completed with real LLMs.
    """
    research_text, web_src, web_cost = _fetch_web_summary(name, domain)
    api_cost = float(web_cost or 0.0)

    structured, struct_src, struct_cost = _structure_company(name, domain, research_text)
    api_cost += float(struct_cost or 0.0)
    src = f"web:{web_src}|struct:{struct_src}"

    profile = structured.get("business_profile") or structured.get("business_summary") or {}
    if not isinstance(profile, dict):
        profile = {}
    if not profile.get("one_liner") and profile.get("core_business_en"):
        profile["one_liner"] = profile["core_business_en"]

    queries = structured.get("queries") or []
    if not isinstance(queries, list):
        queries = []
    norm: list[dict[str, str]] = []
    for q in queries:
        if isinstance(q, str) and len(q.strip()) >= 4:
            norm.append({"text": q.strip(), "category": "purchase", "zh": ""})
        elif isinstance(q, dict) and q.get("text"):
            norm.append(
                {
                    "text": str(q["text"]).strip(),
                    "category": str(q.get("category") or "purchase"),
                    "zh": str(q.get("zh") or ""),
                }
            )

    if not norm:
        raise RuntimeError(
            f"Research structure returned no valid queries (source={src})"
        )

    competitors = (
        profile.get("competitors") if isinstance(profile.get("competitors"), list) else []
    )

    return {
        "profile": profile,
        "queries": norm,
        "research_text": research_text,
        "source": src,
        "competitors": competitors,
        "web_source": web_src,
        "api_cost_usd": round(max(0.0, api_cost), 6),
    }


# Alias used by some call sites
run_research = research_company
