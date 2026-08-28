"""
Claude 适配器，经 OpenRouter 调用。

结论来自 KNOWN_TRAPS.md，改动前先看那份文件是否有更新：
- 只能走 OpenRouter 自己的 plugins 机制（"路径一"）。原生 Anthropic
  tools/tool_choice 协议（"路径二"）在这个 OpenRouter 账号的全部后端路由
  （Anthropic 直连、Amazon Bedrock、Google Vertex AI）上都失败——Bedrock
  结构性不支持 web_search 这个工具类型；Vertex AI 被 OpenRouter 自己的
  组织策略显式禁止；Anthropic 直连会把工具名解析成空字符串，疑似 OpenRouter
  转发层的 bug。web_search_20250305 已确认是当前有效版本，不是版本过期
  导致的，试过更新版本号 web_search_20260209 反而被所有后端拒绝。
- plugins 仍是默认联网（对标网页版开着搜索）。2026-08-14 实测
  plugins 上可以加 max_uses，且会真压 web_search_requests。
  默认 4 = 防跑飞的天花板，不是故意搜得比真人浅：我们题上 Claude
  自然是 0–2 轮，4 不会改典型结果。设 1 会砍掉对比题（2→1）。
  CLAUDE_MAX_USES=0/空 = 不传。
- search_verified 判断依据：annotations 数组是否存在且包含 url_citation
  类型条目——跟 chatgpt.py 用的是同一套信号，因为 plugins 机制返回的
  annotations 格式与原生路径一致。
- cost 字段直接读取 OpenRouter 返回的 usage.cost，走 plugins 机制这条路
  同样带这个字段，不需要单独处理。
"""

import os

import requests

MODEL = "anthropic/claude-sonnet-4-6"
URL = "https://openrouter.ai/api/v1/chat/completions"
# Consumer-like ceiling (not a cheapening default). Typical buyer Qs use 0–2.
DEFAULT_MAX_USES = 4


def _max_uses(override: int | None) -> int | None:
    if override is not None:
        return int(override) if int(override) > 0 else None
    raw = os.environ.get("CLAUDE_MAX_USES", str(DEFAULT_MAX_USES)).strip()
    if not raw:
        return None
    try:
        n = int(raw)
    except ValueError:
        return DEFAULT_MAX_USES
    if n <= 0:
        return None
    return n


def call(
    query: str,
    force_search: bool = False,
    model: str | None = None,
    max_tool_calls: int | None = None,
) -> dict:
    # force_search 在这里没有意义——网页版默认开搜索。
    # max_tool_calls 映射到 plugins.max_uses（2026-08-14 已验证压得住）。
    key = os.environ["OPENROUTER_API_KEY"]
    used_model = (model or MODEL).strip() or MODEL
    plugin: dict = {"id": "web", "engine": "native"}
    uses = _max_uses(max_tool_calls)
    if uses is not None:
        plugin["max_uses"] = uses

    payload = {
        "model": used_model,
        "plugins": [plugin],
        "messages": [{"role": "user", "content": query}],
    }

    r = requests.post(
        URL,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=payload,
    )
    r.raise_for_status()
    data = r.json()

    if "error" in data:
        raise RuntimeError(f"OpenRouter returned an error: {data['error']}")

    msg = data["choices"][0]["message"]
    annotations = msg.get("annotations") or []
    search_verified = any(a.get("type") == "url_citation" for a in annotations)

    sources = [
        a["url_citation"]["url"]
        for a in annotations
        if a.get("type") == "url_citation" and "url_citation" in a
    ]

    usage = data.get("usage", {}) or {}
    cost = usage.get("cost", 0.0)

    return {
        "search_verified": search_verified,
        "sources": sources,
        "raw_answer": msg.get("content", ""),
        "cost": cost,
        "engine_model": used_model,
        "usage": usage,
    }
