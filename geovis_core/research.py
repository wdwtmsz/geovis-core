"""Company background research (Research foundation brief).

Shared by GEO free_snapshot and geovis-app.

Product rules:
  - Output a company-perspective profile ONLY (no buyer query list).
  - Keywords generate buyer scenarios/queries later from desired_scenarios + external_text.
  - English text only.
  - Collect: external web search + official site scrape (Scrapling).
  - Structure with offline LLM (search DISABLED — no double-fetch cost).
  - No domain-template fake profiles.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

GEMINI_FLASH = os.environ.get("GEMINI_FLASH", "gemini-3.5-flash")
GEMINI_PRO = os.environ.get("GEMINI_PRO", "gemini-3.5-flash")

_FIELD_KEYS = (
    "one_liner",
    "differentiators",
    "desired_scenarios",
    "competitors_draft",
)


def _clean_json_text(raw: str) -> str:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*\n?", "", cleaned)
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    last = cleaned.rfind("}")
    if last != -1:
        cleaned = cleaned[: last + 1]
    return cleaned


def _gemini_usage_usd(usage: dict | None) -> float:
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


def _or_gemini_model() -> str:
    return (
        os.environ.get("OPENROUTER_RESEARCH_MODEL")
        or os.environ.get("OPENROUTER_GEMINI_MODEL")
        or "google/gemini-3.5-flash"
    ).strip()


def _or_offline_other_models() -> list[str]:
    """Non-Gemini models for structure only (search OFF)."""
    extras = [
        os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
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


def _field(
    value: Any,
    *,
    source: str,
    confidence: str,
    user_edited: bool = False,
) -> dict[str, Any]:
    return {
        "value": value,
        "source": source,
        "confidence": confidence,
        "user_edited": user_edited,
    }


# ── External search (public / buyer view) ─────────────────────


def _external_prompt(name: str, domain: str) -> str:
    return (
        f"Research the company {name} (website {domain}) from a public buyer's perspective. "
        f"Cover: what they sell, who buys from them, how buyers choose in this category, "
        f"well-known alternatives/competitors buyers compare, and any clear differentiators. "
        f"Write in English, be specific, avoid marketing fluff.\n\n"
        f"IMPORTANT — real user language (downstream Keywords will consume this text):\n"
        f"If search results include authentic user descriptions from forums or review sites "
        f"(Reddit, Trustpilot, G2, app-store reviews, product Q&A, comment threads), "
        f"preserve those concrete situations and phrasings rather than only giving "
        f"analyst-style summaries. Avoid empty lines such as 'consumers care about quality "
        f"and value' unless you attach a specific situation that makes that concern concrete."
    )


def _fetch_external_perplexity(name: str, domain: str) -> tuple[str, str, float]:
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
                "messages": [{"role": "user", "content": _external_prompt(name, domain)}],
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


def _fetch_external_gemini(name: str, domain: str) -> tuple[str, str, float]:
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
                "contents": [{"parts": [{"text": _external_prompt(name, domain)}]}],
                "tools": [{"google_search": {}}],
                "generationConfig": {"maxOutputTokens": 1600},
            },
            timeout=90,
        )
        if r.status_code != 200:
            return "", f"gemini_http_{r.status_code}", 0.0
        data = r.json()
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts)
        if not text.strip():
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
    max_tokens: int = 2000,
) -> tuple[str, float, str, str]:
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


def _fetch_external_openrouter(name: str, domain: str) -> tuple[str, str, float]:
    content, cost, used, err = _openrouter_chat(
        models=[_or_gemini_model(), "perplexity/sonar", "openai/gpt-4o-mini"],
        prompt=_external_prompt(name, domain),
        with_web=True,
    )
    if err:
        return "", err, 0.0
    return content, f"openrouter_web:{used}", cost


def fetch_external_summary(name: str, domain: str) -> tuple[str, str, float]:
    """Public/buyer view. Prefer cheap Perplexity, then Gemini search, then OR web."""
    errors: list[str] = []
    for label, fn in (
        ("perplexity", _fetch_external_perplexity),
        ("gemini", _fetch_external_gemini),
        ("openrouter", _fetch_external_openrouter),
    ):
        text, src, cost = fn(name, domain)
        if (text or "").strip():
            return text, src, cost
        errors.append(f"{label}:{src}")
    raise RuntimeError("Research external summary failed: " + "; ".join(errors))


def suggest_official_domains(name: str, limit: int = 3) -> list[dict[str, str]]:
    """
    Lightweight official-website candidates for company-name disambiguation.
    Returns list of {title, url, domain, snippet}.
    """
    name = (name or "").strip()
    if not name:
        return []
    limit = max(1, min(int(limit or 3), 5))
    prompt = (
        f'What is the official website for the company "{name}"? '
        f"List up to {limit} candidate official sites if the name is ambiguous. "
        f'Return ONLY a JSON array: [{{"title":"...","url":"https://...","snippet":"one line"}}] '
        f"Prefer the primary corporate/brand homepage."
    )
    api_key = os.environ.get("PERPLEXITY_API_KEY", "").strip()
    content = ""
    if api_key:
        try:
            r = requests.post(
                "https://api.perplexity.ai/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": os.environ.get("RESEARCH_PERPLEXITY_MODEL", "sonar"),
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=45,
            )
            if r.status_code < 400:
                content = (
                    (r.json().get("choices") or [{}])[0]
                    .get("message", {})
                    .get("content")
                    or ""
                )
        except Exception:
            content = ""
    if not content:
        content, _, _, err = _openrouter_chat(
            models=["perplexity/sonar", "openai/gpt-4o-mini"],
            prompt=prompt,
            with_web=True,
            temperature=0.1,
            max_tokens=800,
        )
        if err:
            return []
    return _parse_domain_suggestions(content, limit)


def _parse_domain_suggestions(content: str, limit: int) -> list[dict[str, str]]:
    try:
        data = json.loads(_clean_json_text(content))
    except (json.JSONDecodeError, TypeError, ValueError):
        urls = re.findall(r"https?://[^\s\"'<>]+", content or "")
        out = []
        for u in urls[:limit]:
            host = urlparse(u).netloc.lower().removeprefix("www.")
            if host:
                out.append(
                    {
                        "title": host,
                        "url": u.rstrip(".,)"),
                        "domain": host,
                        "snippet": "",
                    }
                )
        return out
    if not isinstance(data, list):
        return []
    out: list[dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url.startswith("http"):
            continue
        host = urlparse(url).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        if not host or "." not in host:
            continue
        out.append(
            {
                "title": str(item.get("title") or host)[:200],
                "url": url.split("?")[0][:500],
                "domain": host,
                "snippet": str(item.get("snippet") or "")[:300],
            }
        )
        if len(out) >= limit:
            break
    return out


# ── Official site scrape (Scrapling) ──────────────────────────


def _page_plain_text(page: Any) -> str:
    """Best-effort text extraction from a Scrapling response/selector."""
    for attr in ("get_all_text", "get_text"):
        fn = getattr(page, attr, None)
        if callable(fn):
            try:
                t = fn()
                if t and str(t).strip():
                    return str(t).strip()
            except Exception:
                pass
    try:
        texts = page.css("body *::text").getall()
        if texts:
            return re.sub(r"\s+", " ", " ".join(texts)).strip()
    except Exception:
        pass
    try:
        t = page.css("body::text").get()
        if t:
            return str(t).strip()
    except Exception:
        pass
    html = getattr(page, "html_content", None) or getattr(page, "body", None) or ""
    if html:
        cleaned = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", str(html))
        cleaned = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", cleaned)
        cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()
    return ""


def _path_is_ascii(path: str) -> bool:
    try:
        path.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _ascii_cert_dir() -> str | None:
    """
    Directory for CA bundle that curl_cffi can open on Windows.

    tempfile.gettempdir() often lives under a non-ASCII user profile
    (e.g. C:\\Users\\中文名\\AppData\\Local\\Temp) and still triggers SSL error 77.
    Prefer GEOVIS_CERT_DIR, then well-known ASCII system temps.
    """
    import tempfile

    candidates: list[str] = []
    env_dir = (os.environ.get("GEOVIS_CERT_DIR") or "").strip()
    if env_dir:
        candidates.append(env_dir)
    if os.name == "nt":
        candidates.extend(
            [
                r"C:\geovis_certs",
                os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Temp", "geovis_certs"),
                os.path.join(r"C:\Windows\Temp", "geovis_certs"),
            ]
        )
    else:
        candidates.extend(["/tmp/geovis_certs", "/var/tmp/geovis_certs"])
    # Last resort: only if the process temp is pure ASCII
    t = tempfile.gettempdir()
    if _path_is_ascii(t):
        candidates.append(os.path.join(t, "geovis_certs"))

    for d in candidates:
        if not d or not _path_is_ascii(d):
            continue
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".write_probe")
            with open(probe, "w", encoding="ascii") as f:
                f.write("ok")
            os.remove(probe)
            return d
        except OSError:
            continue
    return None


def _ensure_ssl_env() -> None:
    """curl_cffi / Scrapling need a CA bundle on an ASCII-only path (Windows)."""
    try:
        import shutil

        import certifi

        ca = certifi.where()
        if not ca or not os.path.exists(ca):
            return

        # Always prefer a known-good ASCII path: even when certifi path is ASCII,
        # some envs still break; copying is cheap and stable for Scrapling.
        safe_dir = _ascii_cert_dir()
        if safe_dir:
            safe = os.path.join(safe_dir, "cacert.pem")
            try:
                if (
                    not os.path.exists(safe)
                    or os.path.getsize(safe) != os.path.getsize(ca)
                ):
                    shutil.copy2(ca, safe)
            except OSError:
                safe = ca if _path_is_ascii(ca) else ca
        else:
            # Fall back to certifi path only if it is ASCII
            safe = ca if _path_is_ascii(ca) else ca

        if _path_is_ascii(safe) and os.path.exists(safe):
            os.environ["SSL_CERT_FILE"] = safe
            os.environ["CURL_CA_BUNDLE"] = safe
            os.environ["REQUESTS_CA_BUNDLE"] = safe
            os.environ["SSL_CERT_DIR"] = os.path.dirname(safe)
    except Exception:
        pass


def _scrapling_fetch_url(url: str) -> tuple[str, str]:
    """
    Returns (text, channel_label).

    Default: Scrapling HTTP Fetcher (TLS impersonation) — fast crawler path.
    Optional browser render if RESEARCH_USE_BROWSER=1 (slower; needs Playwright).
    """
    _ensure_ssl_env()
    errors: list[str] = []
    use_browser = os.environ.get("RESEARCH_USE_BROWSER", "0").strip().lower() in (
        "1",
        "true",
        "yes",
    )

    # 1) HTTP with browser TLS impersonation (main crawler path)
    try:
        from scrapling.fetchers import Fetcher

        page = Fetcher.get(url, timeout=20)
        status = getattr(page, "status", 200) or 200
        text = _page_plain_text(page)
        if status < 400 and len(text) > 150:
            return text, "scrapling_fetcher"
        errors.append(f"fetcher:status={status},len={len(text)}")
    except Exception as e:
        errors.append(f"fetcher:{type(e).__name__}")

    if not use_browser:
        return "", "scrapling_fail:" + "|".join(errors[:3])

    # 2) Full browser render (opt-in — JS-heavy brand sites)
    try:
        from scrapling.fetchers import DynamicFetcher

        page = DynamicFetcher.fetch(
            url,
            headless=True,
            network_idle=True,
            timeout=20000,
        )
        text = _page_plain_text(page)
        if len(text) > 150:
            return text, "scrapling_dynamic"
        errors.append(f"dynamic:len={len(text)}")
    except Exception as e:
        errors.append(f"dynamic:{type(e).__name__}")

    return "", "scrapling_fail:" + "|".join(errors[:4])


def _extract_main_text(html: str) -> str:
    """Prefer trafilatura main-content extraction; fall back to naive strip."""
    if not html:
        return ""
    try:
        import trafilatura

        extracted = trafilatura.extract(
            html,
            include_comments=False,
            include_tables=True,
            favor_recall=True,
        )
        if extracted and len(extracted.strip()) > 80:
            return extracted.strip()
    except Exception:
        pass
    cleaned = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", html)
    cleaned = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", cleaned)
    cleaned = re.sub(r"(?is)<nav[^>]*>.*?</nav>", " ", cleaned)
    cleaned = re.sub(r"(?is)<footer[^>]*>.*?</footer>", " ", cleaned)
    cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _httpx_fallback_fetch(url: str) -> tuple[str, str]:
    try:
        import httpx

        with httpx.Client(timeout=25.0, follow_redirects=True) as client:
            r = client.get(
                url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/122.0.0.0 Safari/537.36"
                    )
                },
            )
            if r.status_code >= 400:
                return "", f"httpx_http_{r.status_code}"
            text = _extract_main_text(r.text)
            return text[:12000], "httpx+trafilatura" if text else "httpx_empty"
    except Exception as e:
        return "", f"httpx_err:{type(e).__name__}"


def _crawl4ai_fetch_url(url: str) -> tuple[str, str]:
    """
    Crawl4AI (https://github.com/unclecode/crawl4ai) — LLM-ready markdown via browser.
    Requires: pip install crawl4ai && playwright install chromium
    """
    try:
        import asyncio

        from crawl4ai import AsyncWebCrawler
    except ImportError:
        return "", "crawl4ai_not_installed"

    async def _run() -> tuple[str, str]:
        try:
            async with AsyncWebCrawler(verbose=False) as crawler:
                result = await crawler.arun(url=url)
            # result may be a list or single object depending on version
            res = result[0] if isinstance(result, (list, tuple)) and result else result
            md = (
                getattr(res, "markdown", None)
                or getattr(res, "fit_markdown", None)
                or ""
            )
            if hasattr(md, "raw_markdown"):
                md = md.raw_markdown or str(md)
            text = str(md or "").strip()
            if len(text) < 80:
                html = getattr(res, "cleaned_html", None) or getattr(res, "html", None) or ""
                text = _extract_main_text(str(html))
            if len(text) > 80:
                return text[:12000], "crawl4ai"
            return text or "", "crawl4ai_thin"
        except Exception as e:
            return "", f"crawl4ai_err:{type(e).__name__}"

    try:
        return asyncio.run(_run())
    except RuntimeError:
        # nested event loop
        try:
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(_run())
            finally:
                loop.close()
        except Exception as e:
            return "", f"crawl4ai_loop:{type(e).__name__}"
    except Exception as e:
        return "", f"crawl4ai_err:{type(e).__name__}"


def _playwright_fetch_url(url: str) -> tuple[str, str]:
    """Direct Playwright Chromium render (Microsoft playwright-python)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "", "playwright_not_installed"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/122.0.0.0 Safari/537.36"
                    )
                )
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(1500)
                html = page.content()
            finally:
                browser.close()
        text = _extract_main_text(html)
        if len(text) > 80:
            return text[:12000], "playwright"
        return text or "", "playwright_thin"
    except Exception as e:
        return "", f"playwright_err:{type(e).__name__}"


def _fetch_url_best_effort(url: str) -> tuple[str, str]:
    """
    Multi-engine fetch for one URL (strongest practical stack for brand sites).

    Order (stop early when good enough):
      1) Scrapling Fetcher (TLS impersonation)
      2) Crawl4AI browser markdown (if installed)
      3) Playwright Chromium (if installed)
      4) httpx + trafilatura
    """
    candidates: list[tuple[str, str]] = []
    good_enough = 800  # chars — enough company copy for research

    use_scrapling = os.environ.get("RESEARCH_USE_SCRAPLING", "1").strip().lower() not in (
        "0",
        "false",
        "no",
    )
    if use_scrapling:
        t, lab = _scrapling_fetch_url(url)
        candidates.append((t, lab))
        if t and len(t) >= good_enough:
            return t, lab

    t, lab = _crawl4ai_fetch_url(url)
    candidates.append((t, lab))
    if t and len(t) >= good_enough:
        return t, lab

    best = max(candidates, key=lambda x: len(x[0] or ""), default=("", ""))
    if len(best[0] or "") < 400:
        t, lab = _playwright_fetch_url(url)
        candidates.append((t, lab))
        if t and len(t) >= good_enough:
            return t, lab

    t, lab = _httpx_fallback_fetch(url)
    candidates.append((t, lab))

    usable = [(t, lab) for t, lab in candidates if t and len(t) > 80]
    if not usable:
        fail = "|".join(lab for _, lab in candidates if lab)[:200]
        return "", f"all_fail:{fail}"
    return max(usable, key=lambda x: len(x[0]))


def _resolve_site_bases(domain: str) -> list[str]:
    """
    Return candidate site roots, preferring the live host (www vs apex).

    Many brands (e.g. petsmart.com) only serve content on www and close apex TLS.
    """
    domain = (domain or "").strip().lower().removeprefix("https://").removeprefix("http://")
    domain = domain.split("/")[0]
    if not domain:
        return []
    if domain.startswith("www."):
        apex = domain[4:]
        candidates = [f"https://{domain}", f"https://{apex}"]
    else:
        candidates = [f"https://www.{domain}", f"https://{domain}"]

    # Prefer host that actually responds
    ordered: list[str] = []
    try:
        import httpx

        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            for base in candidates:
                try:
                    r = client.get(
                        base + "/",
                        headers={
                            "User-Agent": (
                                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                "AppleWebKit/537.36 (KHTML, like Gecko) "
                                "Chrome/122.0.0.0 Safari/537.36"
                            )
                        },
                    )
                    if r.status_code < 500:
                        final = str(r.url)
                        # normalize to origin
                        parsed = urlparse(final)
                        origin = f"{parsed.scheme}://{parsed.netloc}"
                        if origin not in ordered:
                            ordered.append(origin)
                except Exception:
                    continue
    except Exception:
        pass
    for c in candidates:
        if c not in ordered:
            ordered.append(c)
    return ordered


def fetch_official_site(domain: str) -> tuple[str, str, list[str]]:
    """
    Scrape official site (limited paths). Returns (text, source_label, urls_tried).

    Uses multi-engine stack: Scrapling → Crawl4AI → Playwright → httpx/trafilatura.
    Tries www and apex hosts (critical for sites that block bare domains).
    """
    bases = _resolve_site_bases(domain)
    if not bases:
        return "", "no_domain", []

    paths = ["", "/about", "/about-us", "/our-story", "/company", "/products"]
    chunks: list[str] = []
    labels: list[str] = []
    urls_tried: list[str] = []
    fail_labels: list[str] = []

    for base in bases:
        for path in paths:
            url = urljoin(base + "/", path.lstrip("/")) if path else base + "/"
            if url in urls_tried:
                continue
            urls_tried.append(url)
            text, label = _fetch_url_best_effort(url)
            if text and len(text) > 80:
                chunks.append(f"### URL: {url}\n{text[:6000]}")
                labels.append(label)
            else:
                fail_labels.append(label or "empty")
            if sum(len(c) for c in chunks) > 8000:
                break
        if sum(len(c) for c in chunks) > 2500:
            # Good enough from this host — skip alternate host
            break

    if not chunks:
        return (
            "",
            "official_empty:" + "|".join(fail_labels[:6] or ["none"]),
            urls_tried,
        )
    return "\n\n".join(chunks), "official:" + ",".join(dict.fromkeys(labels)), urls_tried


# ── Structure (offline LLM only) ──────────────────────────────


def _flatten_base_profile(base_profile: dict[str, Any] | None) -> str:
    """Serialize previous confirmed profile for incremental research."""
    if not base_profile or not isinstance(base_profile, dict):
        return ""

    def _v(key: str) -> str:
        slot = base_profile.get(key)
        if isinstance(slot, dict):
            val = slot.get("value")
            if isinstance(val, list):
                return json.dumps(val, ensure_ascii=False)[:2000]
            return str(val or "")[:1500]
        return str(slot or "")[:1500]

    comps = base_profile.get("competitors_draft")
    comps_v = comps.get("value") if isinstance(comps, dict) else comps
    return (
        f"one_liner: {_v('one_liner')}\n"
        f"differentiators: {_v('differentiators')}\n"
        f"desired_scenarios: {_v('desired_scenarios')}\n"
        f"competitors_draft: {json.dumps(comps_v or [], ensure_ascii=False)[:2000]}\n"
    )


def _structure_prompt(
    name: str,
    domain: str,
    *,
    external_text: str,
    official_text: str,
    base_profile: dict[str, Any] | None = None,
    user_materials: str | None = None,
) -> str:
    base_block = _flatten_base_profile(base_profile)
    prev = ""
    if base_block.strip():
        prev = f"""
PREVIOUS CONFIRMED BRIEF (baseline — improve/update; do not discard solid facts
unless new evidence clearly contradicts them; merge new competitors and differentiators):
---
{base_block[:4000]}
---
"""
    mats = (user_materials or "").strip()
    mats_block = ""
    if mats:
        mats_block = f"""
USER-PROVIDED MATERIALS (trusted first-party docs the customer uploaded; prefer these
for product facts, buyers, and differentiators when they conflict with web noise):
---
{mats[:12000]}
---
"""
    return f"""You are a GEO analyst. Build a company BACKGROUND BRIEF for {name} ({domain}).
COMPANY PERSPECTIVE only — who they are and what they want to own. English only.
Do NOT invent buyer search queries. Do NOT invent buyer personas as separate fields.
Do NOT list marketing fluff without basis.
{prev}{mats_block}
EXTERNAL / PUBLIC VIEW (how buyers and the web describe them — supplementary only):
---
{(external_text or "")[:5500]}
---

OFFICIAL SITE VIEW (what the company says about itself — PRIMARY for desired_scenarios):
---
{(official_text or "")[:5500]}
---

Return ONLY valid JSON with this exact shape:
{{
  "one_liner": "one English sentence: founding purpose / core job customers hire them for",
  "differentiators": ["evidence-backed differentiator 1", "differentiator 2"],
  "desired_scenarios": [
    "scene the company wants to own (1–2 sentences) — cite page type; coarse first, then finer",
    "..."
  ],
  "competitors_draft": [
    {{"name": "Competitor Brand", "reason": "why a buyer would compare them", "domain": "optional.com or null"}}
  ]
}}

Rules:
- one_liner: lead with the company's founding purpose / primary reason customers come
  (the core job-to-be-done). Example tone: "Pet retailer where people buy pet food and
  supplies" — then differentiators can carry finer claims.
- differentiators: must be grounded in the notes; if weak evidence, keep short and conservative.
  Place right after one_liner — these are outward-facing capability claims.
- desired_scenarios: extract from official site / marketing which USE / NEED scenes THIS
  COMPANY wants to occupy in customer minds (do NOT invent how buyers actually phrase
  searches — that is a later Keywords step). 4–8 items, each 1–2 sentences.
  Ordering + coverage (critical — ADD coarse, KEEP fine):
  * FIRST list 2–3 COARSE, entry-level scenes tied to founding purpose / core business
    (e.g. "buy dog/cat food", "find a place for pet supplies", "get pet food delivered") —
    the surface-level jobs customers hire the company for.
  * THEN keep / add the finer, more specific scenes the company actively promotes
    (health angles, specialty lines, services, niche use cases). Do NOT drop or shrink
    this finer layer — coarse is additive and ordered first, not a replacement.
  Note the main basis for each item (homepage, product page, solutions page, external
  press). Official/marketing text is primary; external may supplement.
- competitors_draft: brands buyers really put on the same shortlist (draft only, not verified).
- If official and external disagree, prefer wording that flags uncertainty in the text itself.
- If a previous confirmed brief is provided, refine and extend; preserve solid facts unless contradicted.
- If USER-PROVIDED MATERIALS are present, treat them as high-trust internal context (still English output).
- Do NOT output buyer_profile or decision_path — those fields are retired.
"""


def _annotate_profile(
    raw: dict[str, Any],
    *,
    domain: str,
    has_external: bool,
    has_official: bool,
    has_user_materials: bool = False,
) -> dict[str, Any]:
    """Wrap values with source + confidence metadata."""
    if has_external and has_official:
        default_source = "mixed"
        default_conf = "verified"
    elif has_user_materials and (has_external or has_official):
        default_source = "mixed"
        default_conf = "verified"
    elif has_user_materials:
        default_source = "user_materials"
        default_conf = "user_provided"
    elif has_external:
        default_source = "external"
        default_conf = "uncertain"
    elif has_official:
        default_source = "official"
        default_conf = "uncertain"
    else:
        default_source = "ai_inferred"
        default_conf = "unverified"

    # Single-source overall → mark uncertain even if we called it verified path
    if has_external and has_official:
        conf = "verified"
    elif has_user_materials and (has_external or has_official):
        conf = "verified"
    elif has_user_materials:
        conf = "user_provided"
    elif has_external or has_official:
        conf = "uncertain"
    else:
        conf = "unverified"

    comps_in = raw.get("competitors_draft") or raw.get("competitors") or []
    comps_out: list[dict[str, Any]] = []
    if isinstance(comps_in, list):
        for c in comps_in:
            if isinstance(c, str) and c.strip():
                comps_out.append(
                    {
                        "name": c.strip(),
                        "reason": "mentioned as peer brand",
                        "domain": "",
                        "source": default_source,
                        "item_source": "ai",
                        "included": True,
                        "excluded": False,
                    }
                )
            elif isinstance(c, dict) and (c.get("name") or c.get("domain")):
                if "included" in c:
                    included = bool(c.get("included"))
                else:
                    included = not bool(c.get("excluded"))
                domain_raw = str(c.get("domain") or "").strip()
                comps_out.append(
                    {
                        "name": str(c.get("name") or c.get("domain") or "").strip(),
                        "reason": str(
                            c.get("reason") or "buyer comparison candidate"
                        ).strip(),
                        "domain": domain_raw or "",
                        "source": str(c.get("source") or default_source),
                        "item_source": str(c.get("item_source") or "ai"),
                        "included": included,
                        "excluded": not included,
                    }
                )

    diffs = raw.get("differentiators") or []
    if not isinstance(diffs, list):
        diffs = [str(diffs)] if diffs else []
    diffs = [str(x).strip() for x in diffs if str(x).strip()]

    one = raw.get("one_liner") or raw.get("core_business_en") or ""
    desired_raw = raw.get("desired_scenarios") or []
    desired_list: list[str] = []
    if isinstance(desired_raw, list):
        desired_list = [str(x).strip() for x in desired_raw if str(x).strip()]
    elif isinstance(desired_raw, str) and desired_raw.strip():
        parts = [p.strip() for p in re.split(r"\n\s*\n+", desired_raw.strip()) if p.strip()]
        desired_list = parts if len(parts) > 1 else [desired_raw.strip()]

    # Prefer official when both present for company-owned scenarios
    desired_source = default_source
    desired_conf = conf
    if has_official:
        desired_source = "mixed" if has_external else "official"
        desired_conf = conf

    profile = {
        "domain_confirmed": domain,
        "one_liner": _field(str(one).strip(), source=default_source, confidence=conf),
        "differentiators": _field(diffs, source=default_source, confidence=conf),
        "desired_scenarios": _field(
            desired_list, source=desired_source, confidence=desired_conf
        ),
        "competitors_draft": _field(
            comps_out,
            source=default_source,
            confidence="uncertain",  # always draft until Report verify
        ),
    }
    # Only show a soft note when one side is truly missing (not for normal mixed runs)
    if not has_external and has_official:
        profile["coverage_note"] = (
            "Mostly from the company website; little public third-party coverage found."
        )
    elif not has_official and has_external:
        profile["coverage_note"] = (
            "Mostly from public/web search — official site returned little usable text "
            "(blocked, JS-only page, or crawl error). Re-run research after crawl is fixed."
        )
    return profile


def _parse_structure_raw(raw: str) -> dict[str, Any] | None:
    try:
        data = json.loads(_clean_json_text(raw))
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if not (
        data.get("one_liner")
        or data.get("desired_scenarios")
        or data.get("differentiators")
        or data.get("buyer_profile")  # legacy parse tolerance
    ):
        return None
    return data


def _structure_via_gemini(
    name: str,
    domain: str,
    external_text: str,
    official_text: str,
    base_profile: dict[str, Any] | None = None,
    user_materials: str | None = None,
) -> tuple[dict[str, Any] | None, float, str]:
    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if not api_key:
        return None, 0.0, "GOOGLE_API_KEY not set"
    prompt = _structure_prompt(
        name,
        domain,
        external_text=external_text,
        official_text=official_text,
        base_profile=base_profile,
        user_materials=user_materials,
    )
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
                # NO google_search tool — structure is offline
                "generationConfig": {"maxOutputTokens": 4000, "temperature": 0.3},
            },
            timeout=120,
        )
        if gr.status_code != 200:
            return None, 0.0, f"gemini_http_{gr.status_code}"
        data = gr.json()
        parts = data["candidates"][0]["content"]["parts"]
        raw = "".join(p.get("text", "") for p in parts)
        parsed = _parse_structure_raw(raw)
        if not parsed:
            return None, 0.0, "gemini unparseable structure JSON"
        cost = _gemini_usage_usd(data.get("usageMetadata") or {})
        return parsed, cost, ""
    except Exception as e:
        return None, 0.0, f"gemini_err:{type(e).__name__}: {e}"


def _structure_via_openrouter(
    name: str,
    domain: str,
    external_text: str,
    official_text: str,
    models: list[str],
    base_profile: dict[str, Any] | None = None,
    user_materials: str | None = None,
) -> tuple[dict[str, Any] | None, float, str]:
    prompt = _structure_prompt(
        name,
        domain,
        external_text=external_text,
        official_text=official_text,
        base_profile=base_profile,
        user_materials=user_materials,
    )
    content, cost, used, err = _openrouter_chat(
        models=models,
        prompt=prompt,
        with_web=False,  # iron rule: no search during structure
        max_tokens=4000,
    )
    if err:
        return None, 0.0, err
    parsed = _parse_structure_raw(content)
    if not parsed:
        return None, cost, f"openrouter unparseable ({used})"
    return parsed, cost, ""


def structure_company(
    name: str,
    domain: str,
    *,
    external_text: str,
    official_text: str,
    base_profile: dict[str, Any] | None = None,
    user_materials: str | None = None,
) -> tuple[dict[str, Any], str, float]:
    """
    Offline structure only:
      ① Gemini direct → ② OpenRouter Gemini → ③ OpenRouter other (no web)
    """
    errors: list[str] = []
    steps: list[tuple[str, Any]] = [
        (
            "gemini_direct",
            lambda: _structure_via_gemini(
                name,
                domain,
                external_text,
                official_text,
                base_profile,
                user_materials,
            ),
        ),
        (
            "openrouter_gemini",
            lambda: _structure_via_openrouter(
                name,
                domain,
                external_text,
                official_text,
                [_or_gemini_model()],
                base_profile,
                user_materials,
            ),
        ),
        (
            "openrouter_other",
            lambda: _structure_via_openrouter(
                name,
                domain,
                external_text,
                official_text,
                _or_offline_other_models(),
                base_profile,
                user_materials,
            ),
        ),
    ]
    for label, fn in steps:
        raw, cost, err = fn()
        if raw:
            has_mats = bool((user_materials or "").strip())
            profile = _annotate_profile(
                raw,
                domain=domain,
                has_external=bool((external_text or "").strip()),
                has_official=bool((official_text or "").strip()),
                has_user_materials=has_mats,
            )
            if has_mats:
                profile["has_user_materials"] = True
            return profile, label, float(cost or 0.0)
        errors.append(f"{label}: {err or 'failed'}")
    raise RuntimeError("Research structure failed: " + "; ".join(errors))


def research_company(
    name: str,
    domain: str,
    *,
    base_profile: dict[str, Any] | None = None,
    user_materials: str | None = None,
) -> dict[str, Any]:
    """
    Research v2 entrypoint.

    base_profile: optional previous *confirmed* profile to refine into next version.
    user_materials: optional Markdown from customer uploads (high-trust context).

    Returns:
      profile: annotated field map (see design)
      research_text: combined notes for display/debug
      sources: {external, official, external_source, official_source}
      source: pipeline label
      web_source: external channel
      official_source: scrape channel
      competitors: convenience list from competitors_draft values
      api_cost_usd: measured USD
      queries: always [] (Keywords owns generation)
    """
    # Ensure Scrapling/curl_cffi CA path is safe before any network (esp. Windows)
    _ensure_ssl_env()

    domain = (domain or "").strip()
    # normalize lightly
    domain = domain.removeprefix("https://").removeprefix("http://").split("/")[0]

    external_text, ext_src, ext_cost = fetch_external_summary(name, domain)
    official_text, off_src, urls = fetch_official_site(domain)
    mats = (user_materials or "").strip()

    if (
        not (external_text or "").strip()
        and not (official_text or "").strip()
        and not mats
    ):
        raise RuntimeError(
            f"Research found no external or official content for {name} ({domain})"
        )

    profile, struct_src, struct_cost = structure_company(
        name,
        domain,
        external_text=external_text,
        official_text=official_text,
        base_profile=base_profile,
        user_materials=mats or None,
    )
    api_cost = float(ext_cost or 0.0) + float(struct_cost or 0.0)

    research_text = (
        "## External view\n"
        + (external_text or "(none)")
        + "\n\n## Official site\n"
        + (official_text or "(none)")
    )
    if mats:
        research_text += "\n\n## User materials\n" + mats[:8000]

    comps_field = profile.get("competitors_draft") or {}
    comps_val = comps_field.get("value") if isinstance(comps_field, dict) else []
    competitors = comps_val if isinstance(comps_val, list) else []

    return {
        "profile": profile,
        "queries": [],  # Keywords stage owns generation
        "research_text": research_text,
        "source": f"ext:{ext_src}|official:{off_src}|struct:{struct_src}"
        + ("|user_materials" if mats else ""),
        "web_source": ext_src,
        "official_source": off_src,
        "official_urls": urls,
        "sources": {
            "external_text": external_text,
            "official_text": official_text,
            "external_source": ext_src,
            "official_source": off_src,
            "user_materials_chars": len(mats),
        },
        "competitors": competitors,
        "api_cost_usd": round(max(0.0, api_cost), 6),
        "confirmation_status": "draft",
    }


run_research = research_company
