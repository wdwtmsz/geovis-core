"""
ChatGPT 适配器，经 OpenRouter 调用 OpenAI 官方 API。

结论来自 KNOWN_TRAPS.md，改动前先看那份文件是否有更新：
- OpenRouter 会原样透传 OpenAI 官方的 tools/tool_choice 格式（"路径二"已验证），
  不用 OpenRouter 自己的 plugins 机制——后者分不出自动/强制的区别，没有路径二精细。
- 模型固定用 openai/gpt-5.5，这是 ChatGPT 免费版当前实际默认的模型（GPT-5.5 Instant）。
  GPT-5.6 系列 2026 年 7 月上线后仍只对付费版开放常规对话，不要用来测试。
- 消费端界面已实测确认：Web Search 按钮默认关闭，但关闭状态下模型依然会自己判断
  要不要搜索（不是"绝对禁用"）；按钮打开后则无论如何都会搜索。没有真正意义上的
  "完全禁用搜索"这个真实用户状态，因此：
    - force_search=False（多数真实用户的默认体验）→ tool_choice="auto"
    - force_search=True（用户手动打开开关）→ tool_choice={"type": "web_search"}
- search_verified 判断依据：annotations 数组是否存在且包含 url_citation 类型条目。
- cost 字段直接读取 OpenRouter 返回的 usage.cost——这是 OpenRouter 给出的
  真实美元花费，不需要自己按 token 数估算。
- max_tool_calls：硬限 web_search 轮次，压高检索题 prompt 膨胀成本。
  实验 E final（Q40）：4 轮 vs 基线 9 轮，API 约 −52%，品牌 jaccard 0.667。
  默认 4；环境变量 CHATGPT_MAX_TOOL_CALLS 可调；设 0/空 = 不传（回滚无限轮）。
"""

import os

import requests

MODEL = "openai/gpt-5.5"
URL = "https://openrouter.ai/api/v1/chat/completions"
# Production default after cost experiment E final (docs/cost-exp-e-final-chatgpt-max-tool-calls.md).
DEFAULT_MAX_TOOL_CALLS = 4


def _max_tool_calls() -> int | None:
    """Return positive int for payload, or None to omit (unlimited / rollback)."""
    raw = os.environ.get("CHATGPT_MAX_TOOL_CALLS", str(DEFAULT_MAX_TOOL_CALLS)).strip()
    if not raw:
        return None
    try:
        n = int(raw)
    except ValueError:
        return DEFAULT_MAX_TOOL_CALLS
    if n <= 0:
        return None
    return n


def call(
    query: str,
    force_search: bool = False,
    model: str | None = None,
    max_tool_calls: int | None = None,
) -> dict:
    key = os.environ["OPENROUTER_API_KEY"]
    used_model = (model or MODEL).strip() or MODEL

    payload: dict = {
        "model": used_model,
        "tools": [{"type": "web_search"}],
        "tool_choice": {"type": "web_search"} if force_search else "auto",
        "messages": [{"role": "user", "content": query}],
    }
    cap = max_tool_calls if max_tool_calls is not None else _max_tool_calls()
    if cap is not None:
        # Top-level OpenAI / OpenRouter field (experiment E-hard verified web_search_requests=4).
        payload["max_tool_calls"] = cap

    r = requests.post(
        URL,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=payload,
    )
    r.raise_for_status()
    data = r.json()

    if "error" in data:
        raise RuntimeError(f"OpenRouter 返回错误: {data['error']}")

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
