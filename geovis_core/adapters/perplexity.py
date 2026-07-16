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


def call(query: str, force_search: bool = False) -> dict:
    # force_search 在这里没有意义——Perplexity 消费端界面没有关闭搜索的选项，
    # 真实用户永远在"搜索"状态。接受这个参数只是为了跟其他适配器保持统一接口。
    key = os.environ["PERPLEXITY_API_KEY"]

    r = requests.post(
        "https://api.perplexity.ai/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"model": MODEL, "messages": [{"role": "user", "content": query}]},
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

    return {
        "search_verified": search_verified,
        "sources": sources,
        "raw_answer": data["choices"][0]["message"]["content"],
        "cost": 0.005,  # 占位值，拿到实际账单后回填准确数字
        "engine_model": MODEL,
    }
