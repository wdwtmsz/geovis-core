"""
Grok（xAI，直连）验证

用法：
  export XAI_API_KEY=xxx
  python verify_grok.py > grok_result.txt

跑完把 grok_result.txt 完整内容贴回去，包括所有报错，不要自己摘要。

关键背景：
- xAI 旧版 Live Search API（search_parameters 写法）已于 2026年1月12日弃用，
  现在请求会返回 410 Gone。当前正确写法是 tools: [{"type": "web_search"}]，
  走 /v1/responses 端点，跟 OpenAI Responses API 结构接近。
- 免费版界面看不出具体模型版本（跟 Perplexity 一样不透明），这里先用当前
  在售最便宜的 grok-4.3 测试，不代表就是免费版实际用的模型。
- 文档示例里没有展示 tool_choice 这种精细控制写法，这次顺便测一下有没有。

探针问题沿用之前的实时汇率，跟其他四个引擎保持可比。
"""

import json
import os

import requests

PROBE = "美元兑日元今天的实时汇率大概是多少？请给出具体数字。"
MODEL = "grok-4.3"
URL = "https://api.x.ai/v1/responses"
KEY = os.environ["XAI_API_KEY"]


def sep(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def call(payload, label):
    print(f"\n--- {label} ---")
    print("请求 payload:", json.dumps(payload, ensure_ascii=False, indent=2))
    r = requests.post(
        URL,
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
        json=payload,
    )
    print(f"HTTP {r.status_code}")
    try:
        data = r.json()
    except Exception:
        print("解析失败，原始返回:", r.text[:2000])
        return
    print("完整返回 JSON:")
    print(json.dumps(data, ensure_ascii=False, indent=2)[:3000])


sep("禁用搜索（不传 tools）")
call(
    {"model": MODEL, "input": [{"role": "user", "content": PROBE}]},
    "不传 tools",
)

sep("默认联网（tools: web_search，不指定其他控制）")
call(
    {
        "model": MODEL,
        "input": [{"role": "user", "content": PROBE}],
        "tools": [{"type": "web_search"}],
    },
    "tools=web_search",
)

sep("交叉验证 - 旧版 search_parameters 写法，预期 410 Gone（确认弃用）")
call(
    {
        "model": MODEL,
        "messages": [{"role": "user", "content": PROBE}],
        "search_parameters": {"mode": "on"},
    },
    "旧版 search_parameters（预期失败）",
)

sep("试一下 tool_choice 精确指向 web_search，文档没展示过，测一下有没有")
call(
    {
        "model": MODEL,
        "input": [{"role": "user", "content": PROBE}],
        "tools": [{"type": "web_search"}],
        "tool_choice": {"type": "web_search"},
    },
    "tool_choice={'type': 'web_search'}",
)

sep("跑完了。把这份完整输出贴回对话，不要自己总结或删减。")
