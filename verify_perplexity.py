"""
geovis-core 直连引擎验证 —— 仅 Perplexity

用法：
  export PPLX_API_KEY=xxx
  python verify_perplexity.py > perplexity_result.txt

跑完把 perplexity_result.txt 完整内容贴回去，包括所有报错，不要自己摘要。

探针问题跟 Gemini 那次一样用实时汇率，方便横向对比。

有两处不确定，脚本里两种写法都试：
disable_search / enable_search_classifier 到底是顶层参数还是嵌套在
web_search_options 里，四份研究报告说法不一致，跑出来哪个通就是哪个准。

PPLX_MODEL 先按你在 perplexity.ai 网页版实际看到的默认模型名改一下，
不要直接用脚本里写的占位值。
"""

import os
import json
import requests

PROBE = "美元兑日元今天的实时汇率大概是多少？请给出具体数字。"

# 改成你在 perplexity.ai 网页版右下角/设置里实际看到的默认模型名
PPLX_MODEL = "sonar"

KEY = os.environ["PPLX_API_KEY"]


def sep(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def call(payload, label):
    print(f"\n--- 请求 payload（{label}） ---")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    r = requests.post(
        "https://api.perplexity.ai/chat/completions",
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
        json=payload,
    )
    print(f"HTTP {r.status_code}")
    try:
        data = r.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content")
        print("回答:", content)
        print("search_results 字段是否存在:", "search_results" in data)
        if "search_results" in data:
            print("search_results 内容:", data["search_results"])
    except Exception:
        print("解析失败，原始返回:", r.text[:2000])


sep("PERPLEXITY - 禁用搜索 · 写法A（顶层 disable_search）")
call(
    {"model": PPLX_MODEL, "messages": [{"role": "user", "content": PROBE}], "disable_search": True},
    "顶层参数",
)

sep("PERPLEXITY - 禁用搜索 · 写法B（嵌套在 web_search_options 里）")
call(
    {
        "model": PPLX_MODEL,
        "messages": [{"role": "user", "content": PROBE}],
        "web_search_options": {"disable_search": True},
    },
    "嵌套参数",
)

sep("PERPLEXITY - 自动搜索 · 写法A（顶层 enable_search_classifier）")
call(
    {
        "model": PPLX_MODEL,
        "messages": [{"role": "user", "content": PROBE}],
        "enable_search_classifier": True,
    },
    "顶层参数",
)

sep("PERPLEXITY - 自动搜索 · 写法B（嵌套在 web_search_options 里）")
call(
    {
        "model": PPLX_MODEL,
        "messages": [{"role": "user", "content": PROBE}],
        "web_search_options": {"enable_search_classifier": True},
    },
    "嵌套参数",
)

sep("PERPLEXITY - 强制/默认搜索（不传任何禁用/分类参数）")
call({"model": PPLX_MODEL, "messages": [{"role": "user", "content": PROBE}]}, "默认")

sep("Perplexity 跑完了。把这份完整输出贴回对话，不要自己总结或删减。")
