"""
verify_competitors() —— 从 AI 回答原文里找出所有被提及的公司/品牌，
逐一核实是否为真实竞品。

跟旧版最根本的区别：旧版是"这里有一批候选域名，帮我核实"，只能抓到
回答里明确写了域名的那部分；这版是"这是完整回答原文，帮我先找出所有
被提到的公司（不管是写了域名还是只写了品牌名），再核实"——很多情况下
AI 回答只会说"你也可以看看 Petco、Purina"这种纯品牌名，不带任何域名，
旧版会把这类真实提及的竞品完全漏掉，这版直接从原文里识别，不再依赖
域名字符串是否出现。

跟 scan_one() 不一样的地方：这不是"搜一个问题"，是"发一个大的结构化
分类任务、解析 JSON 输出"，所以不复用 adapters/perplexity.py 的
call()，是独立实现。

引擎选择：走 Perplexity 直连，不是 Gemini/OpenRouter——原来用的是
gemini-3.5-flash 经 OpenRouter，实测跟 Perplexity（sonar）对比过同一段
回答原文，16/17 个实体判断完全一致，唯一分歧是一处真实的边界案例（不是
系统性偏差），但成本差了近 9 倍（Gemini ~$0.07/次，Perplexity
~$0.008/次）。Free Snapshot 一份报告要做 30 次核实调用，这个成本差距
值得换。

失败处理：跟 scan_one() 的"宁可炸掉不许糊弄"原则一致——核实调用出错、
或者返回内容解析不出合法 JSON，一律直接 raise。如果模型确实找出了竞品
条目，至少要有一条带真实 source_url 才算通过验证；如果模型判断这段
回答里根本没有任何竞品提及，返回空数组视为合法结果，不强制要求
source_url（没有条目就没有可供验证的东西，不能对着空气要证据）。

已知坑：Perplexity 官方论坛上有多起报告，Sonar 的搜索/索引层会间歇性
退化——模型本身健康，但拿不到搜索结果，于是"正确地"返回空输出（不是
报错，是 200 状态码 + 合法但空的结果）。这跟 prompt 长度无关，是
Perplexity 那边偶发的服务降级。因为空数组本身被我们当成"没有竞品提及"
这个合法结果放行、不要求佐证，这类静默降级不会被 search_verified 那道
检查拦住——所以对空数组结果额外加了一次重试，试过还是空，才真的当成
"这段回答确实没有竞品"接受。
"""

import json
import os
import re
import time

import requests

URL = "https://api.perplexity.ai/chat/completions"
MODEL = "sonar"

VERIFY_PROMPT = """I asked an AI assistant this question: "{query}"

Here is the assistant's complete answer:
\"\"\"
{raw_answer}
\"\"\"

{client_name} is a company whose website is {client_domain}.
Here is what {client_name} actually does: {client_brief}

STEP 1 — IDENTIFY MENTIONS: Read the answer above carefully and identify
every company, brand, product line, or organization mentioned that could
plausibly be an alternative option for the buyer — whether it's referenced
by a domain name, a plain brand name, or just a company name in the text.
Do NOT limit yourself to things that look like URLs — a mention like
"Purina" or "Petco" counts just as much as "purina.com" does. If the
answer mentions no such companies at all, skip to the output instructions
below and return an empty array.

STEP 2 — FOR EACH MENTION, search the web and classify it using these
checks, in this order:

CHECK 0 — DOES THIS COMPANY ACTUALLY EXIST: Search for it. If you cannot
  find a real, currently-operating company (i.e. it looks hallucinated,
  or you cannot verify it exists), set "is_competitor": false and
  "reason": "could not be verified to exist" — do NOT guess.

CHECK 0.5 — IS THIS THE CLIENT'S OWN ASSET: Search for who owns/operates
  it. If it turns out to be owned by {client_name} itself (e.g. a separate
  consumer-facing or product-specific brand they run, a subsidiary, or a
  rebrand), set "is_competitor": false and "reason": "this is
  {client_name}'s own brand/asset, not a competitor" — this is a critical
  check, get it right.

If CHECK 0 and CHECK 0.5 both pass (it's real AND not owned by the
client), THEN apply these three competitor tests, all must pass:

TEST 1 — INDUSTRY MATCH: Does this company specifically target the SAME
  industry vertical as {client_name}? A general-purpose tool that happens
  to work in any industry does NOT count as a competitor just because it
  can also serve this use case. The company must be BUILT FOR or PRIMARILY
  SERVE the same industry.

TEST 2 — PRODUCT COMPANY, NOT CONSULTING: Does this company sell a
  product/technology solution of its own? Consultants, integrators, and
  agencies that "help you implement" someone else's product are NOT
  competitors unless they ALSO have their own proprietary product.

TEST 3 — SAME BUYER PROBLEM: Would a buyer searching with the exact query
  above reasonably consider this company as a genuine alternative to
  {client_name}?

EXCLUDE (always, regardless of tests): media outlets, review/listicle
sites, government/research sites (.gov, .edu, NIH, etc), video platforms
(YouTube), market-research firms, analyst firms, directories, blogs,
stock photo sites, generic content aggregators.

Output ONLY a JSON array, no markdown fences, no explanation. For each
mention, include its name as it appeared, the domain you found for it via
search (empty string if you couldn't find one or CHECK 0 failed), and the
full URL of the page where you found the company's own description, as
proof you actually looked it up:
[
  {{"name": "Purina", "domain": "purinamills.com", "source_url": "https://www.purinamills.com/about", "is_competitor": true, "what_they_do": "one sentence", "industry": "their target industry", "reason": "one sentence explaining the result of CHECK 0, CHECK 0.5, and the three tests"}}
]

If no plausible competitor/alternative mentions exist in the answer at
all, output exactly: []"""


def _call_once(prompt: str, key: str) -> tuple[list[dict], float]:
    """单次调用 Perplexity，返回 (解析结果, 本次花费)。不做重试、不做
    空结果的特殊处理，这些逻辑留给外层 verify_competitors() 决定。"""
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
    }

    r = requests.post(
        URL,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=payload,
    )
    r.raise_for_status()
    data = r.json()

    if "error" in data:
        raise RuntimeError(f"Perplexity returned an error: {data['error']}")

    msg = data["choices"][0]["message"]
    content = msg.get("content", "")
    cleaned = re.sub(r"^```(?:json)?\s*\n?", "", content.strip())
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    parsed = json.loads(cleaned)  # 解析失败直接抛出去，不吞掉

    if not isinstance(parsed, list):
        raise ValueError("competitor verification did not return a JSON array")

    usage_cost = data.get("usage", {}).get("cost", 0)
    cost = usage_cost.get("total_cost", 0) if isinstance(usage_cost, dict) else usage_cost

    return parsed, cost


def verify_competitors(
    raw_answer: str,
    client_domain: str,
    client_name: str,
    query: str,
    client_brief: str = "See website for details",
) -> tuple[list[dict], float]:
    """
    raw_answer: AI 引擎返回的完整回答原文（比如 ScanResult.raw_answer）——
        不是候选域名列表，是整段文字，由这个函数自己去里面找竞品提及。
    返回: (核实结果列表, 本次调用花费总和)
        核实结果每条形如：
        {"name": str, "domain": str, "source_url": str, "is_competitor": bool,
         "what_they_do": str, "industry": str, "reason": str}
        domain 可能是空字符串（提到了品牌名但搜不到对应官网时，或者是
        被判定非竞品的产品线/子品牌——这种情况留空不影响结果，反正不会
        进入 is_competitor=true 的清单）。

    失败直接 raise，不返回空列表或 None 掩盖失败。空数组第一次出现时
    会自动重试一次（见文件顶部"已知坑"说明），重试后依然是空数组，
    才当成"这段回答确实没有竞品"这个合法结果接受。
    """
    if not raw_answer or not raw_answer.strip():
        return [], 0.0

    key = os.environ["PERPLEXITY_API_KEY"]
    prompt = VERIFY_PROMPT.format(
        query=query,
        raw_answer=raw_answer,
        client_name=client_name,
        client_domain=client_domain,
        client_brief=client_brief,
    )

    parsed, cost = _call_once(prompt, key)

    if not parsed:
        # 空数组可能是真的没有竞品，也可能是 Perplexity 搜索层间歇性
        # 降级导致的静默空结果——重试一次，不能一次性直接采信。
        time.sleep(3)
        parsed2, cost2 = _call_once(prompt, key)
        cost += cost2
        parsed = parsed2

    # 空数组是合法结果（模型确认没有任何竞品提及），不需要 source_url
    # 佐证；只要有条目，就至少要有一条真实 source_url 才算通过验证。
    if parsed:
        search_verified = any(item.get("source_url") for item in parsed)
        if not search_verified:
            raise RuntimeError("competitor verification returned brands without any source URL — search may not have actually run; result discarded")

    return parsed, cost
