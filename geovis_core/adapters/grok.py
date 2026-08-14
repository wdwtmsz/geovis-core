"""
Grok（xAI）适配器，直连调用（无需 OpenRouter）。

结论来自 KNOWN_TRAPS.md，改动前先看那份文件是否有更新：
- 直连 api.x.ai，走 /v1/responses 端点，能直接刷卡。
- 免费版界面看不出具体模型版本（跟 Perplexity 一样不透明），也没找到
  DeepSearch 之类的手动开关。模型暂用 grok-4.3（当前在售最便宜的版本，
  2026年5月那批老模型退休后都重定向到这个价位），不是确认的免费版对应关系。
- 旧版 search_parameters 写法已经不再使用，统一用 tools:
  [{"type": "web_search"}]。
- tool_choice 不支持——实测返回 "data did not match any variant of
  untagged enum ModelToolChoice"，Grok 没有精细的自动/强制区分，
  只做一种生产状态，跟 Gemini 是同一类情况。
- search_verified 判断依据：output 数组里是否存在 type 为 web_search_call
  且 status 为 completed 的条目。
- raw_answer 的提取路径（output 数组里 type 为 message 的内容块）是按
  OpenAI Responses API 的通用结构猜的，还没有拿真实数据验证过，第一次
  跑 PetSmart 回归测试时如果发现是空字符串，先查这里。
- cost 字段读取 usage.cost_in_usd_ticks，除以 10^10 换算成美元——这是
  xAI 官方文档确认的换算比例，已经包含 token 费用和工具调用费用，不需要
  自己按官方费率表分开算。
"""

import os

import requests

MODEL = "grok-4.3"
URL = "https://api.x.ai/v1/responses"


def call(
    query: str,
    force_search: bool = False,
    model: str | None = None,
    max_tool_calls: int | None = None,
) -> dict:
    # force_search 在这里没有意义——Grok 不支持 tool_choice 精细控制，
    # 接受这个参数只是为了跟其他适配器保持统一接口。
    _ = max_tool_calls
    key = os.environ["XAI_API_KEY"]
    used_model = (model or MODEL).strip() or MODEL

    payload = {
        "model": used_model,
        "input": [{"role": "user", "content": query}],
        "tools": [{"type": "web_search"}],
    }

    r = requests.post(
        URL,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=payload,
    )
    r.raise_for_status()
    data = r.json()

    output = data.get("output", []) or []
    web_search_calls = [
        item
        for item in output
        if item.get("type") == "web_search_call" and item.get("status") == "completed"
    ]
    search_verified = bool(web_search_calls)

    sources = []
    for call_item in web_search_calls:
        action = call_item.get("action", {}) or {}
        for src in action.get("sources", []) or []:
            src_url = src.get("url") if isinstance(src, dict) else src
            if src_url:
                sources.append(src_url)

    raw_answer = ""
    for item in output:
        if item.get("type") == "message":
            for content in item.get("content", []) or []:
                if content.get("type") in ("output_text", "text"):
                    raw_answer += content.get("text", "")

    # cost_in_usd_ticks 是 xAI 官方的计费单位，1 美元 = 100 亿 ticks（10^10）。
    # 这个值已经包含了 token 费用和 web search 等工具调用费用，不需要自己
    # 按官方费率表分开算。
    usage = data.get("usage", {}) or {}
    cost = usage.get("cost_in_usd_ticks", 0) / 1e10

    return {
        "search_verified": search_verified,
        "sources": sources,
        "raw_answer": raw_answer,
        "cost": cost,
        "engine_model": used_model,
        "usage": usage,
    }
