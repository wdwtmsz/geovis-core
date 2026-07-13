"""
ChatGPT（经 OpenRouter）验证 —— 两条路径都测，不预设哪条通

用法：
  export OPENROUTER_API_KEY=xxx
  python verify_chatgpt_openrouter.py > chatgpt_result.txt

跑完把 chatgpt_result.txt 完整内容贴回去，包括所有报错，不要自己摘要。

探针问题沿用之前的实时汇率，跟 Gemini/Perplexity 那两次保持可比。

模型固定用 openai/gpt-5.5——这是 ChatGPT 免费版当前实际默认的模型
（GPT-5.5 Instant），不要换成别的版本。
"""

import json
import os

import requests

PROBE = "美元兑日元今天的实时汇率大概是多少？请给出具体数字。"
MODEL = "openai/gpt-5.5"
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
# 路径二：绕过 OpenRouter 自己的 plugins，直接透传 OpenAI 官方 tool_choice
# ============================================================

sep("路径二 - 禁用搜索（不传 tools）")
call(
    {"model": MODEL, "messages": [{"role": "user", "content": PROBE}]},
    "不传 tools",
)

sep("路径二 - 自动搜索（tools + tool_choice=auto）")
call(
    {
        "model": MODEL,
        "tools": [{"type": "web_search"}],
        "tool_choice": "auto",
        "messages": [{"role": "user", "content": PROBE}],
    },
    "tool_choice=auto",
)

sep("路径二 - 强制搜索（tool_choice 精确指向 web_search）")
call(
    {
        "model": MODEL,
        "tools": [{"type": "web_search"}],
        "tool_choice": {"type": "web_search"},
        "messages": [{"role": "user", "content": PROBE}],
    },
    "tool_choice={'type': 'web_search'}",
)

# ============================================================
# 路径一：OpenRouter 自己的 plugins 机制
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

sep("跑完了。把这份完整输出贴回对话，不要自己总结或删减。")
