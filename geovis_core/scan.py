"""
scan_one() 是 geovis-core 对外暴露的唯一入口。

所有调用方——冷邮件的 teaser_check.py、Free Snapshot、未来的 Module 4——
都只应该调这一个函数，不应该直接 import 某个具体的 adapter。这样以后修
提及检测逻辑，只需要改这一份文件，四个引擎、所有调用方同时生效。
"""

import time

from .adapters import chatgpt, claude, gemini, grok, perplexity
from .result import ScanResult

_ADAPTERS = {
    "gemini": gemini,
    "perplexity": perplexity,
    "chatgpt": chatgpt,
    "claude": claude,
    "grok": grok,
}

# 出现这些字样的报错，判定为"临时性"，值得重试——高负载、限流、超时、
# 以及代理/VPN 链路不稳定导致的连接中断，都属于过一会儿再试大概率能成的
# 情况，不是代码或参数写错了。
_RETRYABLE_SIGNALS = (
    "503", "504", "UNAVAILABLE", "429", "rate limit", "timeout", "Timeout",
    "disconnected", "Disconnected", "EOF", "Connection", "connection",
    "SSL", "Reset", "reset",
)


def _is_retryable(error: Exception) -> bool:
    return any(sig in str(error) for sig in _RETRYABLE_SIGNALS)


def scan_one(
    engine: str,
    query: str,
    client_domain: str,
    client_name: str,
    force_search: bool = False,
    max_retries: int = 3,
    backoff_seconds: int = 20,
    model: str | None = None,
    max_tool_calls: int | None = None,
    reasoning_effort: str | None = None,
) -> ScanResult:
    """
    force_search 只对 chatgpt/claude 有意义——这两家消费端界面都有真实的手动
    联网开关，且"默认状态"和"手动切换后的状态"是两个真实用户都会遇到的情况。
    Gemini、Perplexity 没有对应的真实开关，适配器会直接忽略这个参数。
    """
    if engine not in _ADAPTERS:
        raise ValueError(f"unknown engine: {engine}; expected one of {list(_ADAPTERS.keys())}")

    adapter = _ADAPTERS[engine]
    last_error = None
    raw = None

    for attempt in range(max_retries):
        try:
            kwargs: dict = {"force_search": force_search}
            if model:
                kwargs["model"] = model
            if max_tool_calls is not None:
                kwargs["max_tool_calls"] = max_tool_calls
            if engine == "grok" and reasoning_effort:
                kwargs["reasoning_effort"] = reasoning_effort
            raw = adapter.call(query, **kwargs)
            break
        except NotImplementedError:
            raise  # 占位就是占位，重试没有意义，立刻报出去
        except Exception as e:
            last_error = e
            if not _is_retryable(e) or attempt == max_retries - 1:
                raise  # 参数错这类问题重试也不会好，直接抛出去，不要浪费时间
            time.sleep(backoff_seconds * (attempt + 1))  # 递增等待，不要每次都等一样久

    if raw is None:
        raise RuntimeError(f"{engine} failed {max_retries} times in a row: {last_error}")

    client_mentioned = _check_mentioned(
        raw["raw_answer"], raw["sources"], client_domain, client_name
    )

    return ScanResult(
        engine=engine,
        engine_model=raw.get("engine_model", "unknown"),
        query=query,
        search_verified=raw["search_verified"],
        client_mentioned=client_mentioned,
        sources=raw["sources"],
        cost=raw.get("cost", 0.0),
        raw_answer=raw["raw_answer"],
        usage=raw.get("usage"),
    )


def _check_mentioned(
    answer: str, sources: list[str], client_domain: str, client_name: str
) -> bool:
    """
    PetSmart 教训：只匹配域名会漏掉"AI 提到了品牌名但没写域名"的情况，
    真实 7/10 被误报成 0/10。这里域名和品牌名任一命中都算提及。

    这是最简单的字符串匹配版本，先让它能跑起来。品牌名匹配以后可能需要
    处理大小写、常见后缀变体（Inc / Co / Ltd）这些，但先不要过度设计，
    等看到更多真实误判案例再迭代——现在写复杂了反而更难验证对不对。
    """
    domain_hit = any(client_domain.lower() in s.lower() for s in sources)
    name_hit = client_name.lower() in answer.lower()
    return domain_hit or name_hit
