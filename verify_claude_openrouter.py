"""
Claude（经 OpenRouter）验证 —— 确认 tool_choice 能否透传

用法：
  export OPENROUTER_API_KEY=xxx
  python verify_claude_openrouter.py > claude_result.txt

跑完把 claude_result.txt 完整内容贴回去，包括所有报错，不要自己摘要。

关键提醒：Claude 的 tool_choice 合法值只有 auto / any / tool / none，
没有 "required"——这条在 KNOWN_TRAPS.md 里记过，这里特意测一下用错误值
会不会报错，作为交叉验证。

探针问题沿用之前的实时汇率，跟 Gemini/Perplexity/ChatGPT 保持可比。
"""

import json
import os

import requests

PROBE = "美元兑日元今天的实时汇率大概是多少？请给出具体数字。"
MODEL = "anthropic/claude-sonnet-4-6"
URL = "https://openrouter.ai/api/v1/chat/completions"
KEY = os.environ["OPENROUTER_API_KEY"]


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

    if "error" in data:
        print("ERROR:", data["error"])
        return

    msg = data["choices"][0]["message"]
    print("回答:", msg.get("content"))
    print("annotations 是否存在:", bool(msg.get("annotations")))
    if msg.get("annotations"):
        print("annotations 内容:", msg["annotations"])


TOOLS = [{"type": "web_search_20250305", "name": "web_search"}]

sep("禁用搜索（tool_choice=none）")
call(
    {
        "model": MODEL,
        "tools": TOOLS,
        "tool_choice": {"type": "none"},
        "messages": [{"role": "user", "content": PROBE}],
    },
    "tool_choice=none",
)

sep("自动搜索（tool_choice=auto，对应 Claude 网页版默认开启状态）")
call(
    {
        "model": MODEL,
        "tools": TOOLS,
        "tool_choice": {"type": "auto"},
        "messages": [{"role": "user", "content": PROBE}],
    },
    "tool_choice=auto",
)

sep("强制搜索（tool_choice 精确指向 web_search）")
call(
    {
        "model": MODEL,
        "tools": TOOLS,
        "tool_choice": {"type": "tool", "name": "web_search"},
        "messages": [{"role": "user", "content": PROBE}],
    },
    "tool_choice={'type': 'tool', 'name': 'web_search'}",
)

sep("交叉验证 - 故意传错误的 'required' 值，预期报错")
call(
    {
        "model": MODEL,
        "tools": TOOLS,
        "tool_choice": {"type": "required"},
        "messages": [{"role": "user", "content": PROBE}],
    },
    "tool_choice={'type': 'required'}（预期报错）",
)

sep("跑完了。把这份完整输出贴回对话，不要自己总结或删减。")
