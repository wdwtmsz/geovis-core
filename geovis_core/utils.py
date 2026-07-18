_MULTI_PART_TLDS = {
    "co.uk", "com.au", "co.nz", "com.cn", "co.jp", "com.br",
    "co.in", "com.mx", "org.uk", "net.au", "co.za",
}

def normalize_domain(d: str) -> str:
    """去掉协议、路径、www./子域名前缀，只保留核心域名——避免
    petco.com 和 stores.petco.com 被当成两个不同的竞品。对 .com.au、
    .co.uk 这类复合顶级域名要留三段，不能只留最后两段，否则会把
    公司名切掉（比如 madpaws.com.au 被错误简化成 com.au）。"""
    d = d.lower().strip()
    d = d.split("://")[-1].split("/")[0]
    parts = d.split(".")
    if len(parts) > 2:
        last_two = ".".join(parts[-2:])
        if last_two in _MULTI_PART_TLDS and len(parts) >= 3:
            parts = parts[-3:]
        else:
            parts = parts[-2:]
    return ".".join(parts)
