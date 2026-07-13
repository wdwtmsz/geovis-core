# 五大模型 API 搜索状态控制研究报告：禁用 / 自动 / 强制搜索的可行性与实现

## TL;DR
- **只有 xAI Grok 原生、完整地支持三种状态**（`search_parameters.mode` = `off` / `auto` / `on`），是唯一能在单一 endpoint 上一键切换的厂商；OpenAI 与 Anthropic 能做到"禁用+自动+强制"三态但强制态依赖 `tool_choice`（且有模型/思考模式限制）；Google Gemini 与 Perplexity 在"强制搜索"这一态上存在无法用官方参数完全消除的保真度缺口。
- **"自动搜索"是所有五家都能做到的公共基线**，因此跨模型可比性最高的实验设计应以"自动"为核心，"禁用"次之，"强制"最难统一。
- **区分客户端工具与服务端工具是关键**：搜索几乎都是服务端内建工具，`tool_choice`/`function_calling_config` 对内建工具的强制能力各家差异极大——OpenAI 支持对 `web_search` 强制、Anthropic 支持对 server tool 强制、而 Gemini 的 `function_calling_config` 完全管不到内建的 `google_search`。

## Key Findings（五家 × 三态 对比矩阵）

| 厂商 / 状态 | 禁用搜索 | 自动搜索 | 强制搜索 |
|---|---|---|---|
| **OpenAI (Responses API)** | ✅ 原生（不加 `web_search` 工具） | ✅ 原生（加工具 + `tool_choice:"auto"`） | ✅ 原生（`tool_choice:{"type":"web_search"}`） |
| **Google Gemini** | ✅ 原生（不加 `google_search` 工具） | ✅ 原生（加 `google_search` 工具） | ⚠️ 需变通（新模型无强制参数；旧模型可用 `dynamic_threshold=0`） |
| **Perplexity Sonar** | ⚠️ 需变通（`disable_search:true` 或选非搜索模型） | ✅ 原生（默认即搜索） | ✅ 原生（默认行为即"总是搜索"） |
| **Anthropic Claude** | ✅ 原生（`tool_choice:{"type":"none"}` 或不加工具） | ✅ 原生（加 `web_search` server tool，默认 auto） | ✅ 需变通（`tool_choice:{"type":"tool","name":"web_search"}`，受思考模式限制） |
| **xAI Grok** | ✅ 原生（`mode:"off"`） | ✅ 原生（`mode:"auto"`） | ✅ 原生（`mode:"on"`） |

图例：✅=官方参数可直接做到；⚠️=需变通/有保真度缺口。

## Details

### 1. OpenAI / ChatGPT

**核心结论**：三态全部可通过官方参数实现，推荐使用较新的 Responses API 及其内建 `web_search` 工具。

- **API 选择**：OpenAI 现主推 **Responses API**（`client.responses.create`），内建工具为 `{"type":"web_search"}`。旧的 `web_search_preview` 仍可用于遗留集成，但不支持新控件（`filters`、`external_web_access`、`return_token_budget`）。Chat Completions 侧则通过搜索专用模型 `gpt-4o-search-preview` + `web_search_options` 参数实现。
- **禁用搜索**：请求中不放入 `web_search` 工具即可，模型只依赖内部知识。
- **自动搜索**：`tools=[{"type":"web_search"}]` + `tool_choice="auto"`（默认），模型根据 prompt 自主决定是否搜索。
- **强制搜索**：`tool_choice={"type":"web_search"}`（对旧工具则为 `{"type":"web_search_preview"}`）。官方文档明确"可以通过将 tool_choice 设为 {type:'web_search_preview'} 来强制使用，从而降低延迟、结果更一致"。也可用 `tool_choice="required"`。
- **关键坑**：
  - **工具名与 tool_choice 必须匹配**：开发者社区报告，若 tools 里放的是 `web_search` 但 tool_choice 指定 `web_search_preview`，会报错 "Tool choice 'web_search_preview' not found in 'tools' parameter"。二者必须一致。
  - **搜索专用模型不做智能编排**：`gpt-4o-search-preview` 一旦启用工具就"无论问题能否凭内部知识回答都会尝试搜索"，即它不会因为"模型已知答案"而跳过搜索——这实际上更接近"强制搜索"而非"自动"。
  - **第三方 SDK 兼容问题**：Vercel AI SDK 曾无法正确传递对 web_search 的 tool_choice（被改写成 `type:'function'` 而报错）。做可复现实验时建议直连官方 SDK / REST。
- **计费与引用**：web_search 走底层模型的分层速率限制；`sources` 字段返回完整检索 URL 列表，`include=["web_search_call.action.sources"]` 可取回。底层搜索引擎方面，据 Microsoft Learn（"Web search with the Responses API", Foundry 文档）："Web Search 使用 Grounding with Bing Search 和/或 Grounding with Bing Custom Search，属受 Grounding with Bing 使用条款约束的第一方消费服务。"同一文档还提示 Grounding with Bing 在 Foundry 上**不支持 gpt-4o-mini(2024-07-18) 与 gpt-5 系列**——若在 Azure/Foundry 上跑实验须注意模型可用性。

最小可运行示例（强制搜索）：
```python
from openai import OpenAI
client = OpenAI()
resp = client.responses.create(
    model="gpt-5.5",
    tools=[{"type": "web_search"}],
    tool_choice={"type": "web_search"},   # 强制
    include=["web_search_call.action.sources"],
    input="今天有什么正面新闻？"
)
print(resp.output_text)
```

### 2. Google Gemini

**核心结论**：禁用与自动原生可做，"强制搜索"在当前模型上没有官方参数——这是最大的保真度缺口。

- **当前工具**：所有现役模型（Gemini 2.0 / 2.5 / 3.x）使用内建工具 `google_search`（即 Grounding with Google Search）。旧模型（Gemini 1.5）用的是 `google_search_retrieval`。
- **禁用搜索**：唯一方法是不在 `tools` 数组里放 `google_search`。没有单独的 off 开关。
- **自动搜索**：`tools=[{"google_search": {}}]`。启用后由**模型自主决定**是否检索——官方流程描述为"模型分析 prompt 并判断 Google 搜索能否改进答案"（ai.google.dev/gemini-api/docs/google-search，页面标注 Last updated 2026-07-06）。
- **强制搜索（关键缺口）**：**`tool_config` / `function_calling_config` 的 AUTO/ANY/NONE 模式只作用于用户自定义的 `function_declarations`，管不到内建的 `google_search` 工具**。Google AI Developers 官方论坛工作人员 GUNAND_MAYANGLAMBAM（2025-03-17，帖 "googleSearchRetrieval on gemini 2 flash"）明确表示："我认为我们无法强制 gemini-2.0 模型给出 grounded 响应，因为 google_search 工具是内部实现的，模型有自主权决定何时使用……它带有 agentic 性质。"因此当前模型**没有官方的"强制搜索"参数**。
  - **旧模型变通**：Gemini 1.5 支持 `google_search_retrieval` + `dynamic_retrieval_config`，`dynamic_threshold` 是 [0,1] 浮点数。据 Google Cloud 文档（docs.cloud.google.com/generative-ai-app-builder/docs/grounded-gen）："该阈值是 [0,1] 范围内的浮点值，默认 0.7……如果阈值为零，响应将始终基于 Google 搜索 grounding。"即 `dynamic_threshold=0` ≈ 强制搜索，接近 1 ≈ 禁用。但**该机制仅 Gemini 1.5 兼容，2.0+ 会报 400 要求改用 google_search 字段**，且 Gemini 1.5 已弃用。（注意：不同 Google 文档对默认阈值有 0.7 与 0.3 两种说法，存在不一致。）
  - **实操变通**：对现役模型，若要做"强制搜索"实验，只能靠 system instruction 施压（不保证），或退回到"预先手动执行一次搜索，把结果作为 context 注入"的方式。
- **AI Studio (generativelanguage) vs Vertex AI**：grounding 语义相同，差异仅在 client 初始化与 endpoint。Firebase AI Logic 文档明确"该机制在 Gemini API 与 Vertex AI 之间是一致的"。Vertex 额外支持更多 grounding 源（Vertex AI Search 数据存储、Google Maps 等）。两者都要求在生产中展示 Search Suggestions（`searchEntryPoint`）。
- **工具组合**：老模型一次只能用一种工具类型（启用 grounding 就不能同时用 code execution / function calling，报 "Tool use with function calling is unsupported by the model"）。Gemini 3.x 起支持内建工具 + 自定义函数组合（Preview），但此时 `function_calling_config` 默认变为 VALIDATED，不支持 auto。
- **计费**：Gemini 3 按模型实际发起的每次搜索查询计费（一个 prompt 内多次搜索算多次）；Gemini 2.5 及更早按 prompt 计费。
- **引用格式**：返回 `groundingMetadata`（`webSearchQueries`、`groundingChunks`、`groundingSupports`），需自行拼接 inline 引用。

最小可运行示例（自动搜索）：
```python
from google import genai
from google.genai import types
client = genai.Client()
resp = client.models.generate_content(
    model="gemini-3.5-flash",
    contents="谁赢得了欧洲杯2024？",
    config=types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())]
    ),
)
print(resp.text)
```

### 3. Perplexity Sonar

**核心结论**：Perplexity 是"搜索原生"产品，自动/强制天然成立，"禁用搜索"才是需要处理的一态。

- **模型家族**：`sonar`（轻量）、`sonar-pro`（多源）、`sonar-reasoning-pro`（推理，注意 `sonar-reasoning` 已于 2025-12-15 弃用）、`sonar-deep-research`（多步深研）。
- **自动/强制搜索**：Sonar 模型默认即联网搜索并返回引用——对它而言"强制搜索"就是默认行为，"自动"与"强制"在实践上难以区分（模型几乎总会搜索）。`sonar-pro` 的 Pro Search 支持 `search_type:"auto"` 让系统按复杂度路由。
- **禁用搜索（关键）**：官方 Chat Completions API Reference（docs.perplexity.ai/api-reference/chat-completions-post）现已提供 **`disable_search` 参数**："当为 true 时，禁用所有网络搜索能力，模型仅基于其训练数据响应。"这是官方推荐的"禁用"路径。
  - **历史变通（已过时）**：过去唯一的离线选择是 `r1-1776` 模型（DeepSeek-R1 的去审查版本，"不使用 perplexity 搜索子系统"）——但该模型已于 **2025-08-01 从 API 移除**，不能再作为跨模型实验的基线。
  - 早期开发者论坛反复出现"如何关闭搜索"的提问且长期无官方参数，说明 `disable_search` 是较近期才补齐的能力，做实验前应验证其在目标模型上的实际生效情况。
- **相关参数**：`search_mode`（`web` / `academic`）、`web_search_options.search_context_size`（low/medium/high，影响检索量与计费）、`search_domain_filter`、`search_recency_filter` / 日期过滤、`return_related_questions`。注意 **Perplexity 不支持 function calling**——`tools` / `tool_choice` 会被静默丢弃，因此无法用 tool_choice 来控制搜索。
- **计费**：据 Perplexity 官方定价文档（docs.perplexity.ai），基础 Sonar 每请求固定费为 **\$5/1,000（Low）到 \$12/1,000（High）**；Sonar Pro 在同一 Low–High 区间为 **\$6 到 \$14/1,000**；Sonar Deep Research 在 \$2/\$8 的 token 基价之上另加 \$2/1M citation tokens、\$3/1M reasoning tokens 与 \$5/1,000 search queries。这些 request 费叠加在 token 费之上，`usage.cost` 字段给出明细。（独立的 raw Search API 则据 Finout "Perplexity Pricing in 2026" 为固定 \$5/1,000 请求、无额外 token 费；较新的 Agentic Research API 按 web search 工具调用 \$0.005/次、URL fetch \$0.0005/次计费。）
- **引用格式**：`search_results`（title/url/date/last_updated/snippet）；旧的 `citations` 字段已弃用移除。

最小可运行示例（禁用搜索）：
```bash
curl -X POST https://api.perplexity.ai/chat/completions \
  -H "Authorization: Bearer $PPLX_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "sonar-pro",
    "messages": [{"role":"user","content":"用一句话解释相对论"}],
    "disable_search": true
  }'
```

### 4. Anthropic Claude

**核心结论**：三态可做，禁用与自动最干净，强制搜索需用 `tool_choice` 指定 server tool 且受"扩展思考"限制。

- **工具版本**：`web_search_20250305`（基础版），以及支持动态过滤的较新 `web_search_20260318` / `web_search_20260209`。搜索为**服务端工具（server tool）**，在 Anthropic 基础设施上执行，开发者无需实现，直接拿到结果。搜索提供方为 Brave Search——据 TechCrunch（2025-03-21，"Anthropic appears to be using Brave to power web searches for its Claude chatbot"），Anthropic 已将 "Brave Search" 加入其子处理方清单，Simon Willison 发现该搜索工具定义中含名为 "BraveSearchParams" 的参数；Profound 的独立分析发现 Claude 引用结果与 Brave 前排自然结果有 86.7%（15 中 13）重合（p<0.0001）。
- **禁用搜索**：不放工具，或显式 `tool_choice={"type":"none"}`。
- **自动搜索**：`tools=[{"type":"web_search_20250305","name":"web_search","max_uses":5}]`，默认 `tool_choice={"type":"auto"}`，模型自主决定是否搜索。
- **强制搜索**：`tool_choice` 四值为 `auto` / `any`（必须用某个工具）/ `tool`（强制指定工具）/ `none`。要强制搜索用 `tool_choice={"type":"tool","name":"web_search"}`。文档确认 `tool` 可"强制 Claude 总是使用某个特定工具"——这同样适用于 server tool。
  - **关键坑 1（思考模式冲突）**：使用扩展思考（extended thinking）时，`tool_choice` 的 `any` 与 `tool` **不被支持，会报错**；只有 `auto` 和 `none` 兼容。因此如果你的实验需要 Claude 的 thinking 模式，就无法用 tool_choice 强制搜索，只能靠 prompt。
  - **关键坑 2（特定模型不支持强制）**：文档明确 "Claude Mythos Preview 不支持强制工具使用"，`any` 或 `tool` 会返回 400。做跨版本实验时须逐模型验证。
  - **关键坑 3（强制会抑制文字）**：强制工具调用时响应通常只含 tool_use 块、不含解释性散文。
- **组织级开关**：web search 需在 Claude Console 中为组织启用；若管理员禁用，带该工具的请求会返回 400 "web search is not enabled"。
- **`max_uses`**：限制单请求内搜索次数。
- **平台可用性**：据 Anthropic 官方文档（docs.anthropic.com/en/docs/agents-and-tools/tool-use/web-search-tool），web search（含/不含动态过滤）在 Claude API、Claude Platform on AWS、Microsoft Foundry 可用；Google Cloud 上仅基础版（无动态过滤）；**"Web search is not available on Amazon Bedrock"（Bedrock 不支持）**。早期在 Bedrock 上直接传 `web_search_20250305` 会因 type 不匹配报 ValidationException。
- **第三方框架坑**：LangGraph 的 `create_react_agent` 不支持 server tool；LiteLLM 在 server_tool_use 多轮对话上有 bug（server_tool_use 被错误转成 tool_use）。做实验建议直连官方 SDK。

最小可运行示例（强制搜索，非思考模式）：
```python
import anthropic
client = anthropic.Anthropic()
resp = client.messages.create(
    model="claude-sonnet-4-5",
    max_tokens=1024,
    messages=[{"role":"user","content":"英伟达今天的股价是多少？"}],
    tools=[{"type":"web_search_20250305","name":"web_search","max_uses":5}],
    tool_choice={"type":"tool","name":"web_search"},   # 强制
)
print(resp)
```

### 5. xAI Grok

**核心结论**：唯一在单一参数上原生、完整支持三态的厂商，是跨模型实验里最"干净"的对照组。

- **两条路径**：
  1. **Legacy Chat Completions + `search_parameters`**（Live Search）：`search_parameters.mode` 取 **`off` / `auto` / `on`** 三值，精确对应禁用/自动/强制三态。这是最直接的三态开关。
  2. **较新的 Responses API + Agent Tools**：内建工具 `{"type":"web_search"}`（server-side tool），xAI 现推荐用 Responses API 做 server-side tools（docs.x.ai web search 页，Last updated 2026-05-27）。
- **禁用搜索**：`search_parameters={"mode":"off"}`（Chat Completions 路径）。
- **自动搜索**：`search_parameters={"mode":"auto"}`，Grok 自主决定是否搜索。
- **强制搜索**：`search_parameters={"mode":"on"}`，强制每次请求都联网搜索。
- **`sources` 配置**：可指定数据源类型 `web` / `news` / `x`（X 平台）/ `rss`，并支持 `allowed_websites` / `excluded_websites` / `included_x_handles` 等；`max_search_results`（1–50）、`from_date` / `to_date`、`return_citations`。
- **Web Search 工具参数（Responses API 路径）**：`allowed_domains`（最多5）、`excluded_domains`（最多5，二者互斥）、`enable_image_understanding`、`enable_image_search`。
- **迁移提示**：Promptfoo 等工具指出 xAI 当前文档推荐用 Responses API 做 server-side tools，legacy `search_parameters` 仍作向后兼容透传保留。做长期实验须注意两条路径的行为差异——`search_parameters.mode` 的三态开关目前是 legacy Chat Completions 路径的能力。
- **计费**：Live Search Beta 期曾免费（截至 2025-06-05），之后按搜索计费。

最小可运行示例（三态切换，Chat Completions 路径）：
```python
import os, requests
def grok(mode, prompt):
    return requests.post(
        "https://api.x.ai/v1/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['XAI_API_KEY']}",
                 "Content-Type": "application/json"},
        json={
            "model": "grok-4.5",
            "messages": [{"role":"user","content":prompt}],
            "search_parameters": {"mode": mode}   # "off" / "auto" / "on"
        }).json()
```

## Recommendations（面向可控对比实验）

**第一阶段——建立可比基线（先做"自动"与"禁用"）**
1. **以"自动搜索"为主实验轴**：这是五家唯一都能原生做到的状态，可比性最高。配置：OpenAI `tool_choice:"auto"` + web_search 工具；Gemini 加 `google_search`；Perplexity 默认 sonar；Claude web_search server tool + 默认 auto；Grok `mode:"auto"`。
2. **"禁用搜索"作为第二轴**：OpenAI/Gemini/Claude 直接不加工具（Claude 可加 `tool_choice:"none"` 更明确）；Perplexity 用 `disable_search:true`；Grok `mode:"off"`。**上线前务必用一个"必须联网才能答"的探针问题（如"今天的日期/最新新闻"）验证每家确实没有联网**——尤其 Perplexity 的 `disable_search` 与 Gemini 的"仅靠不加工具"。

**第二阶段——处理"强制搜索"的不对称**
3. 能原生强制的三家：OpenAI（`tool_choice:{"type":"web_search"}`）、Claude（`tool_choice:{"type":"tool","name":"web_search"}`，**关闭扩展思考**）、Grok（`mode:"on"`）。
4. **Gemini 的强制搜索无官方解**：采用统一的变通策略以保证可比——推荐"**预检索注入**"（先用一次独立搜索 API 取结果，作为 context 注入 prompt，并在 system 指令中要求"只依据所提供资料作答"）。这条变通也可平行套用到其他家，从而构造一个"完全不依赖各家内建强制机制"的、真正统一可比的强制搜索条件。

**触发重新评估的阈值/信号**
5. 若探针测试显示某家"禁用"态仍返回了实时信息 → 立即改用预检索注入或换 endpoint。
6. 若 Gemini/Anthropic 发布了对内建搜索工具的显式强制参数（关注官方 changelog）→ 可弃用预检索注入变通。
7. 记录每次请求的实际搜索次数/来源字段（OpenAI `sources`、Gemini `groundingMetadata`、Perplexity `search_results`/`num_search_queries`、Claude server_tool_use、Grok `server_side_tool_usage`），用于事后核验状态是否真的生效——这是保证可复现性的关键。

## Caveats
- **文档与实际行为可能不符**：多处社区证据显示参数在真实调用中有偏差（Gemini 2.0 grounding 在 AI Studio 有效但 API 返回空、Vercel/LiteLLM 对 server tool 的 tool_choice 转换 bug、Perplexity `disable_search` 补齐较晚）。任何结论都应以你自己的探针测试为准。
- **"自动"与"强制"在搜索原生产品上难以区分**：Perplexity 与 `gpt-4o-search-preview` 几乎总会搜索，其"自动"实质接近"强制"，与 Grok `auto` / Claude auto 的"真自主决定"语义不同——这是一种无法完全消除的语义差异。
- **模型迭代快**：本报告基于 2026 年 7 月的文档（如 Gemini google-search 页 2026-07-06、xAI web search 页 2026-05-27 更新）。模型名（gpt-5.5、gemini-3.5-flash、claude-sonnet-4-5、grok-4.5 等）与参数可能继续变化。
- **计费差异影响大规模实验成本**：搜索多为按次/按请求计费（Gemini 3 按查询、Perplexity 按 request_cost、Claude/Grok 按搜索），强制搜索态会显著抬升成本。
- **客户端 vs 服务端工具的根本差异**：本报告反复强调的这一点，直接决定强制/禁用的可行性——Gemini 的 function_calling_config 管不到内建 google_search 是最典型的"服务端工具无法被 tool_choice 强制"案例；反观 OpenAI 与 Anthropic 允许对服务端搜索工具用 tool_choice 强制，正是它们能原生做到"强制搜索"的原因。