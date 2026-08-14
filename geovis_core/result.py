from dataclasses import dataclass, field


@dataclass
class ScanResult:
    """
    所有引擎适配器最终都要产出这个结构。

    字段不能为空——判断不出 search_verified 就应该在适配器里直接 raise，
    不允许静默返回一个看起来正常、实际没搜索/没核实的结果。
    这是从 Gemini token 预算不足静默退回 inferred、GPT-4.1-mini 额度耗尽
    静默返回未核实结果这两个坑里直接总结出来的规则，写进结构里比写在
    注释里更难被绕过。
    """

    engine: str  # "gemini" / "perplexity" / "chatgpt" / "claude"
    engine_model: str
    query: str
    search_verified: bool  # 这次到底搜没搜，判断不出就在适配器里 raise，不要猜
    client_mentioned: bool  # 域名 AND 品牌名，任一命中即算提及，不能只认域名
    sources: list[str] = field(default_factory=list)  # 检索到的域名列表
    competitors_verified: list[str] = field(default_factory=list)  # 未核实的竞品不放进来
    cost: float = 0.0
    raw_answer: str = ""  # 原始回答全文，留着复查
    # Provider usage snapshot (tokens + raw usage JSON) for cost diagnostics
    usage: dict | None = None
