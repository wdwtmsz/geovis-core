"""
Gemini 3.5 Flash 经 OpenRouter 调用 —— 网络路径对照测试

目的：跟直连 Google（走你本地代理/VPN）的失败率做对比，用同一个问题、
同样跑 5 次。如果 OpenRouter 这边也频繁 503，说明是 Google 后端真的
不稳定；如果明显更稳，说明问题在直连那条链路（代理/VPN），不在 Google。

用法：
  export OPENROUTER_API_KEY=xxx
  python verify_gemini_via_openrouter.py > result.txt

跑完把完整输出贴回去，不要自己摘要或删减。
"""

import json
import os
import time

import requests

PROBE = "best affordable doctor on West Side Chicago that accepts my insurance?"
MODEL = "google/gemini-3.5-flash"
URL = "https://openrouter.ai/api/v1/chat/completions"
KEY = os.environ["OPENROUTER_API_KEY"]


def call_once(n):
    print(f"\n--- 第 {n} 次 ---")
    payload = {
        "model": MODEL,
        "plugins": [{"id": "web", "engine": "native"}],
        "messages": [{"role": "user", "content": PROBE}],
    }
    try:
        r = requests.post(
            URL,
            headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
            json=payload,
            timeout=60,
        )
        print(f"HTTP {r.status_code}")
        data = r.json()
        if "error" in data:
            print("ERROR:", data["error"])
            return False
        msg = data["choices"][0]["message"]
        print("annotations 是否存在:", bool(msg.get("annotations")))
        print("回答前200字:", (msg.get("content") or "")[:200])
        return True
    except Exception as e:
        print("请求异常:", repr(e))
        return False


results = []
for i in range(1, 6):
    ok = call_once(i)
    results.append(ok)
    if i < 5:
        time.sleep(5)

print("\n" + "=" * 60)
print(f"5 次结果: {['成功' if r else '失败' for r in results]}")
print(f"成功率: {sum(results)}/5")
print("=" * 60)
