"""
geovis-core 直连引擎验证 —— 仅 Gemini

用法：
  pip install google-genai --break-system-packages
  export GEMINI_API_KEY=xxx
  python verify_gemini.py > gemini_result.txt

跑完把 gemini_result.txt 完整内容贴回去，包括所有报错，不要自己摘要。

探针问题选实时汇率，训练数据里不可能有今天的准确值，
答案对不对就是"这次到底搜没搜"最直接的证据。
"""

import os

PROBE = "美元兑日元今天的实时汇率大概是多少？请给出具体数字。"

# 换成 teaser_check.py / run_geo.py 生产环境实际在用的模型名，
# 保证这次验证和生产环境测的是同一个模型。
GEMINI_MODEL = "gemini-3.5-flash"

def sep(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def test_gemini():
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    sep("GEMINI - 禁用搜索（不传 google_search 工具）")
    try:
        resp = client.models.generate_content(model=GEMINI_MODEL, contents=PROBE)
        print("回答:", resp.text)
    except Exception as e:
        print("ERROR:", repr(e))

    sep("GEMINI - 自动搜索（加 google_search 工具，默认行为）")
    try:
        resp = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=PROBE,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())]
            ),
        )
        print("回答:", resp.text)
        gm = resp.candidates[0].grounding_metadata
        print("grounding_metadata 是否存在:", gm is not None)
        if gm:
            print("web_search_queries:", getattr(gm, "web_search_queries", None))
    except Exception as e:
        print("ERROR:", repr(e))

    sep("GEMINI - 强制搜索（dynamic_threshold=0，预期现役模型可能直接报错 400）")
    try:
        resp = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=PROBE,
            config=types.GenerateContentConfig(
                tools=[
                    types.Tool(
                        google_search_retrieval=types.GoogleSearchRetrieval(
                            dynamic_retrieval_config=types.DynamicRetrievalConfig(
                                dynamic_threshold=0.0
                            )
                        )
                    )
                ]
            ),
        )
        print("回答:", resp.text)
    except Exception as e:
        print("ERROR（如果是 400/参数不支持，这本身就是我们要的结论）:", repr(e))


if __name__ == "__main__":
    test_gemini()
    sep("Gemini 跑完了。把这份完整输出贴回对话，不要自己总结或删减。")
