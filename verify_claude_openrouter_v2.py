"""
Claude（经 OpenRouter）补充验证 —— 路径二全挂之后，试另外两条线索

用法：
  export OPENROUTER_API_KEY=xxx
  python verify_claude_openrouter_v2.py > claude_result_v2.txt

跑完把 claude_result_v2.txt 完整内容贴回去，包括所有报错，不要自己摘要。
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


# ============================================================
# 线索一：OpenRouter 自己的 plugins 机制（路径一），
# 不透传 Claude 原生工具协议，看能不能绕开卡住路径二的问题
# ============================================================
sep("路径一 - OpenRouter plugins 机制（engine: native）")
call(
    {
        "model": MODEL,
        "plugins": [{"id": "web", "engine": "native"}],
        "messages": [{"role": "user", "content": PROBE}],
    },
    "plugins native",
)

# ============================================================
# 线索二：换更新的工具版本号，看是不是版本过期导致转发解析失败
# ============================================================
sep("路径二 - 换用更新的工具版本号 web_search_20260209")
call(
    {
        "model": MODEL,
        "tools": [{"type": "web_search_20260209", "name": "web_search"}],
        "tool_choice": {"type": "auto"},
        "messages": [{"role": "user", "content": PROBE}],
    },
    "web_search_20260209 + tool_choice=auto",
)

sep("跑完了。把这份完整输出贴回对话，不要自己总结或删减。")
