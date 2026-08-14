"""
Perplexity 适配器。

结论来自 KNOWN_TRAPS.md，改动前先看那份文件是否有更新：
- 只有一种生产模式，不做三态分支——消费端界面没有关闭搜索的选项，
  真实用户永远在"搜索"状态。
- 模型用 sonar。免费版实际路由 Perplexity 官方不公开（界面故意不显示
  具体用了哪个 Sonar 变体），这是已知的不透明，不是我们没查到，需要
  定期用真实网页端结果抽查对照。
- search_verified 判断依据：search_results 字段是否存在且非空——
  四个引擎里目前最干净的信号。
- 如果哪天需要做禁用搜索的对照测试：disable_search 必须写在请求体顶层，
  绝不能嵌套在 web_search_options 里——嵌套写法会被静默忽略、继续搜索，
  而且不报错，这是验证过程里最危险的一类坑。
"""

import os

import requests

MODEL = "sonar"


def call(
    query: str,
    force_search: bool = False,
    model: str | None = None,
    max_tool_calls: int | None = None,
) -> dict:
    # force_search 在这里没有意义——Perplexity 消费端界面没有关闭搜索的选项，
    # 真实用户永远在"搜索"状态。接受这个参数只是为了跟其他适配器保持统一接口。
    _ = max_tool_calls
    key = os.environ["PERPLEXITY_API_KEY"]
    used_model = (model or MODEL).strip() or MODEL

    r = requests.post(
        "https://api.perplexity.ai/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"model": used_model, "messages": [{"role": "user", "content": query}]},
    )
    r.raise_for_status()
    data = r.json()

    search_results = data.get("search_results")
    search_verified = bool(search_results)

    sources = []
    if search_results:
        for item in search_results:
            url = item.get("url")
            if url:
                sources.append(url)

    # Prefer provider-reported USD cost; never hardcode a placeholder.
    usage = data.get("usage") or {}
    raw_cost = usage.get("cost", 0)
    if isinstance(raw_cost, dict):
        cost = float(raw_cost.get("total_cost") or raw_cost.get("cost") or 0.0)
    else:
        try:
            cost = float(raw_cost or 0.0)
        except (TypeError, ValueError):
            cost = 0.0
    # Some Perplexity responses omit usage.cost — fall back to token estimate.
    if cost <= 0:
        try:
            pt = int(usage.get("prompt_tokens") or 0)
            ct = int(usage.get("completion_tokens") or 0)
            # Rough Sonar-class rates (USD / 1M tokens); override via env if needed.
            in_rate = float(os.environ.get("PERPLEXITY_USD_PER_M_INPUT", "1.0"))
            out_rate = float(os.environ.get("PERPLEXITY_USD_PER_M_OUTPUT", "1.0"))
            cost = (pt / 1_000_000.0) * in_rate + (ct / 1_000_000.0) * out_rate
        except (TypeError, ValueError):
            cost = 0.0

    return {
        "search_verified": search_verified,
        "sources": sources,
        "raw_answer": data["choices"][0]["message"]["content"],
        "cost": max(0.0, cost),
        "engine_model": used_model,
        "usage": usage if isinstance(usage, dict) else {"cost": raw_cost},
    }
