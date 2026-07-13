"""
Gemini 适配器。

结论来自 KNOWN_TRAPS.md，改动前先看那份文件是否有更新：
- 只有一种生产模式，不做三态分支——Gemini 消费端界面没有强制搜索开关，
  真实用户从头到尾都在"自动"状态。dynamic_threshold 这条路在现役模型上
  直接报 400，不要再往这个方向尝试。
- 模型固定用 gemini-3.5-flash，不要用 gemini-2.5-flash（已过时，不是当前
  免费版实际使用的模型）。免费版从 2026 年 4 月起只能用 Flash / Flash-Lite。
- search_verified 判断依据：grounding_metadata 是否存在 且 web_search_queries 非空。
- 不覆盖 temperature，用 API 默认值。
"""

import os

from google import genai
from google.genai import types

MODEL = "gemini-3.5-flash"


def call(query: str, force_search: bool = False) -> dict:
    # force_search 在这里没有意义——Gemini 消费端界面没有对应的真实开关，
    # 真实用户从头到尾都在"自动"状态。接受这个参数只是为了跟其他适配器
    # 保持统一接口，scan_one() 不需要对不同引擎特殊处理。
    client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])

    resp = client.models.generate_content(
        model=MODEL,
        contents=query,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())]
        ),
    )

    gm = resp.candidates[0].grounding_metadata
    search_verified = bool(gm and getattr(gm, "web_search_queries", None))

    sources = []
    if gm and getattr(gm, "grounding_chunks", None):
        for chunk in gm.grounding_chunks:
            uri = getattr(getattr(chunk, "web", None), "uri", None)
            if uri:
                sources.append(uri)

    return {
        "search_verified": search_verified,
        "sources": sources,
        "raw_answer": resp.text,
        "cost": 0.0,  # Gemini 原生搜索目前免费，若未来计费需要更新
    }
