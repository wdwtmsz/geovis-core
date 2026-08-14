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
- 因为 plugins 机制只是一个二元开关（带/不带），没有 tool_choice 那种
  auto/强制的精细控制，所以只做一种生产状态——默认带上这个插件，对应
  Claude 网页版默认开启、绝大多数真实用户体验到的状态。这跟 Gemini、
  Perplexity 是同一类情况：技术上做不出"强制"这一态，产品上也确实
  不需要（Claude 网页版本来就没有这第三态）。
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


def call(
    query: str,
    force_search: bool = False,
    model: str | None = None,
    max_tool_calls: int | None = None,
) -> dict:
    # force_search 在这里没有意义——plugins 机制是二元开关，做不出比
    # "默认开启"更强的状态，接受这个参数只是为了跟其他适配器保持统一接口。
    _ = max_tool_calls
    key = os.environ["OPENROUTER_API_KEY"]
    used_model = (model or MODEL).strip() or MODEL

    payload = {
        "model": used_model,
        "plugins": [{"id": "web", "engine": "native"}],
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
