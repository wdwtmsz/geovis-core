"""
Gemini 适配器，经 OpenRouter 调用（已从直连 Google SDK 迁移）。

迁移原因（详见 KNOWN_TRAPS.md）：
- 直连 Google API 的个人 key，走的是公共低优先级资源池，高峰时段频繁
  503，且 Google SDK 内部自带 tenacity 重试层，与 scan.py 外层重试叠加，
  形成"重试乘法效应"（实际请求次数 = SDK重试 × scan.py重试），加重压力。
- OpenRouter 走企业级优先级通道，测试 5/5 全过，稳定性明显更高。
- 迁移后 SDK 那层 tenacity 消失，只剩 scan.py 一层重试，乘法效应解除。

search_verified 判断依据：annotations 数组是否包含 url_citation 类型条目，
跟 chatgpt.py、claude.py 一致（OpenRouter 对所有模型统一 annotations 格式）。

消费端界面（gemini.google.com）没有手动联网开关，真实用户从头到尾都在
"自动"状态，所以只做一种生产模式，不做三态分支。

模型用 google/gemini-3.5-flash（OpenRouter 侧的模型字符串），对应消费端
免费版的 Gemini 3.5 Flash，已验证可用。

cost 字段读取 OpenRouter 返回的 usage.cost，单位是美元，跟 chatgpt.py 一致。

sources 只从回答正文里用正则提取域名，不依赖 annotations 里的 url_citation
链接——实测过，Google Search Grounding 返回的这批链接全部是
vertexaisearch.cloud.google.com 这种加密重定向壳子，过滤掉之后一个能用
的都不剩，是纯噪音。真正有价值的候选竞品域名，全部来自 Gemini 在回答
文字里实际点名的公司/网站，正文提取才是唯一有效的来源。
"""

import os
import re

import requests

MODEL = "google/gemini-3.5-flash"
URL = "https://openrouter.ai/api/v1/chat/completions"

_DOMAIN_PATTERN = re.compile(
    r"\b(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+"
    r"(?:com|net|org|io|co|edu|gov|biz|info|ca|uk|de|cn|us)\b",
    re.IGNORECASE,
)


def call(
    query: str,
    force_search: bool = False,
    model: str | None = None,
    max_tool_calls: int | None = None,
) -> dict:
    # force_search 在这里没有意义——Gemini 消费端界面没有对应的真实开关，
    # 接受这个参数只是为了跟其他适配器保持统一接口。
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
        raise RuntimeError(f"OpenRouter returned an error: {data['error']}")

    msg = data["choices"][0]["message"]
    annotations = msg.get("annotations") or []
    search_verified = any(a.get("type") == "url_citation" for a in annotations)

    # sources 只从回答正文里提取域名——annotations 里的 url_citation 链接
    # 经过实测全部是 vertexaisearch.cloud.google.com 这种加密重定向壳子，
    # 过滤掉重定向链接之后一个能用的都不剩，等于是纯噪音。真正有价值的
    # 候选竞品域名，全部来自 Gemini 在回答文字里实际点名的公司/网站，
    # 所以直接从正文提取，不再依赖 annotations 这条路。
    raw_answer = msg.get("content", "")
    sources = list(dict.fromkeys(_DOMAIN_PATTERN.findall(raw_answer)))

    usage = data.get("usage", {}) or {}
    cost = usage.get("cost", 0.0)

    return {
        "search_verified": search_verified,
        "sources": sources,
        "raw_answer": raw_answer,
        "cost": cost,
        "engine_model": used_model,
        "usage": usage,
    }
