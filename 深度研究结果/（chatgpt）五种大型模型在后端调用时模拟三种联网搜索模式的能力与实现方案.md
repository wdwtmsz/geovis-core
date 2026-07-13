# 执行摘要

本文详细比较了五种大型模型（OpenAI 的 ChatGPT、Google 的 Gemini、Perplexity、Anthropic 的 Claude、xAI 的 Grok）在后端调用时模拟三种联网搜索模式的能力与实现方案：**A. 禁用搜索**（完全不联网查询）、**B. 自动搜索**（模型根据上下文自决是否调用网络查询）、**C. 强制搜索**（每次提问前均进行实时网络搜索）。对于每种模型，我们根据官方文档和权威资源说明其是否支持各模式，并给出对应的 API 参数、示例请求/响应、所需权限或插件、性能成本、安全隐私等信息，以及如果搜索功能不可用时的降级处理。还提供了建议的后端实现方案（包括如何使用工具调用网络搜索、如何手动预查询等），以及验证测试示例代码片段。最后给出模型间支持情况与易用性对比表，并绘制了“强制搜索”与“自动搜索”两种架构流程图。

**关键结论：**  
- **ChatGPT (OpenAI)：** 新版GPT-4o/GPT-5.5系统支持内置网络搜索工具（Responses API）。禁用搜索即不传`tools`参数；自动搜索模式下调用`tools:[{type:"web_search"}]`并设置`tool_choice:"auto"`（默认）；强制搜索则将`tool_choice:"required"`。示例请求见。调用需要OpenAI API KEY，工具调用有额外计费。若网络搜索不可用，模型退回到静态知识库答案。推荐后端先行查询并传入上下文以强制搜索，或信任`tool_choice`参数。  

- **Google Gemini：** 支持“Grounding with Google Search”。禁用搜索即不使用工具；自动搜索时在生成请求中加入`tools=[Tool(google_search=GoogleSearch())]`，可配合`dynamic_retrieval_config`让模型按阈值自动搜索；强制搜索可设置`dynamic_retrieval_config.mode=MODE_ALWAYS`或阈值为0（文档暗示可强制调用）。示例见。需Google Cloud API Key 并启用相应模型；调用收费，延时受搜索服务影响。若搜索失败，模型仅用自身知识回答。建议后端可先行搜索并将结果附入提示，或利用Threshold配置引导搜索。  

- **Perplexity：** 提供统一 Agent API（兼容 OpenAI Responses 接口）。禁用搜索即不传`tools`；自动搜索时传`tools:[{"type":"web_search"}]`（示例见），模型内部自动决定调用；强制搜索可尝试添加`tool_choice:"required"`（兼容OpenAI格式）或使用内置预设（如`preset:"pro-search"`）。使用Perplexity API KEY。每次工具调用（搜索）有额外费用。若搜索不可用，正常返回基于自身知识的答案。建议后端手动执行搜索并将结果纳入提示来模拟“强制搜索”，或信任模型自决。  

- **Claude (Anthropic)：** Claude平台支持**服务端工具**，包括`web_search`。禁用搜索即不传`tools`；自动搜索模式下传入`tools:[{"type":"web_search_版本","name":"web_search"}]`，模型默认`tool_choice:{"type":"auto"}`；强制搜索可在请求中加`tool_choice:{"type":"required"}`来强制调用（Anthropic文档同样提及）或在系统提示中引导模型“Always call tool”。示例见。需要Anthropic API密钥和相应模型权限。工具调用在Claude托管运行，返回格式含`tool_use`块和带引用的答复段。若搜索失败，则直接返回已有知识答案。推荐通过`tool_choice`或提示词配合服务端搜索。  

- **Grok (xAI)：** 通过 xAI Agent Tools 接口支持实时搜索。禁用搜索即不传工具；自动搜索时使用`tools:[{"type":"web_search"}]`（示例见），默认由模型决定调用；强制搜索可用旧版参数`search_parameters.mode":"on"`或提示模型“先搜索”。API调用需要 xAI API Key。与其他模型类似，搜索有额外延迟和开销，并返回带来源的答案。若搜索失效，则仅基于模型自身信息回答。推荐在应用层强制调用搜索并将结果传入Prompt，以确保检索结果被使用。

各模型支持情况对比见下表，关键参数与模式配置详见正文。  

```mermaid
graph TD
    User[用户查询]
    Proxy[后端代理]
    Search[网络搜索引擎]
    LLM[LLM模型]
    Answer[最终答案]
    
    User --> Proxy
    Proxy --> Search
    Search --> Proxy
    Proxy --> LLM
    LLM --> Answer
```
*图：**强制搜索模式架构**——请求先通过后端代理调用 Web 搜索，再将结果传给模型。*  

```mermaid
graph TD
    User[用户查询]
    LLM[LLM模型<br/>（启用搜索工具）]
    Decision{是否需要搜索?}
    Search[网络搜索引擎]
    Answer[最终答案]
    
    User --> LLM
    LLM --> Decision
    Decision -->|是| Search
    Decision -->|否| Answer
    Search --> LLM
    LLM --> Answer
```
*图：**自动搜索模式决策流程**——模型根据需求自动决定是否调用搜索工具。*  

## OpenAI ChatGPT（GPT-4o/GPT-5.5）

**模式支持：** OpenAI 最新的高阶模型（如 GPT-4o/GPT-5.5）通过“Responses API”支持内置 Web 搜索工具。  
- **禁用搜索（Disable）：** 直接使用普通 Chat Completions/Responses API，不在请求中传入任何搜索工具。此时模型仅使用内部知识库回答。  
- **自动搜索（Auto）：** 在 `client.responses.create` 请求中加入 `tools: [{"type": "web_search"}]`，并保持默认的 `tool_choice:"auto"`。模型将根据提示内容判断是否需要搜索，并自动调用。例如：  

  ```json
  {
    "model": "gpt-5.5",
    "tools": [ {"type": "web_search"} ],
    "tool_choice": "auto",
    "input": "Explain recent developments in AI research."
  }
  ```  
  上例中，设置了 Web 搜索工具，模型可自行决定是否执行检索。

- **强制搜索（Forced）：** 将请求的 `tool_choice` 设置为 `"required"`，或者在系统提示中指示“先搜索再回答”。示例请求：  

  ```json
  {
    "model": "gpt-5.5",
    "tools": [ {"type": "web_search", "external_web_access": false} ],
    "tool_choice": "required",
    "input": "What were the first Summit talks in 1995?"
  }
  ```  
  这样模型**必定**执行搜索操作并返回带引用的答案（`external_web_access:false` 可控制是否使用外部网络）。  

**API 参数与示例：** 使用 OpenAI 的 Responses API 端点（`POST /v1/responses`）。关键参数包括：  
- `model`：例如 `"gpt-5.5"`（支持工具调用）或早期搜索模型 `"gpt-4o-search-preview"`（已弃用）。  
- `tools`：工具数组，可加入 `{"type":"web_search"}` 等。  
- `tool_choice`：选择模式，`"auto"`（默认）、`"required"`（强制使用工具）、或其它搜索具体选项。  
- `input`：用户提问内容。  

示例请求（OpenAI SDK调用）：  
```python
from openai import OpenAI
client = OpenAI(api_key="YOUR_API_KEY")
response = client.responses.create(
    model="gpt-5.5",
    tools=[{"type": "web_search"}],
    tool_choice="required",
    input="Who won the 2025 Nobel Prize in Physics?"
)
print(response.output_text)
```  
展示了类似的请求格式。响应会包含搜索调用和最终回答，例如：  
```json
{
  "output": [
    {"type":"web_search_call", "action":{"type":"search","query":"Who won the 2025 Nobel Prize in Physics?"}, ...},
    {"type":"message", "content":[{"type":"output_text","text":"The 2025 Nobel Prize in Physics was awarded to ...","annotations":[...] }]}
  ]
}
```  
说明了输出格式中包含`web_search_call`和带引文的`message`。

**权限与设置：** 需要拥有 OpenAI API Key，以及使用支持工具调用的模型权限（目前一般需 Plus/Team 付费账号）。无须额外插件，只需在 API 请求中开启工具。可选参数如 `external_web_access`（控制外部联网）、`filters`（URL 过滤器）等。

**限制与代价：** 搜索工具调用按次计费，约每次搜索需额外费用；响应包含正文和来源引用。搜索上下文窗仍限制在128K token。网络搜索引入额外延迟（取决于检索时间）。安全隐私方面，ChatGPT 的 Web 搜索遵循 OpenAI 的数据政策，可能记录查询内容但可选配合**零数据保留**（ZDR）设置。当搜索不可用时（网络错误或工具问题），模型将按常规返回基于训练数据的答案。

**降级行为：** 如果网络搜索失败，模型只基于已知内容回答，且通常不包含最新信息。因此在关键场景下建议后端自行抓取实时数据并加入上下文，以避免依赖模型自动行为。

**后端实现建议：**  
- *强制搜索*：最严格的做法是后端先行调用搜索引擎（如 Google/Bing），获取结果后将摘要传给模型。例如先用自己的搜索 API 检索，再将结果作为提示输入，再调用 ChatGPT 模型。这确保了搜索必做且可控。  
- *自动搜索*：可直接依赖模型的决策，但应在提示中明确说明搜索可用场景（如示例中`instructions`字段）。同时设置 `tool_choice:"auto"` 让模型自行触发。  
- *安全考虑*：建议限制每次会话的最大工具调用次数（OpenAI 尚未提供显式`max_uses`参数，但可通过业务逻辑控制），避免过度依赖搜索。  

**验证示例：** 上述 Python 代码示例可在环境中运行测试，检查`response.output_text`是否包含网页搜索结果及其引用，验证不同`tool_choice`和工具配置的效果。

## Google Gemini

**模式支持：** Google Gemini 模型支持通过“Grounding with Google Search”（Google 搜索接地）实现联网查询。Gemini API 提供`google_search`工具（Gemini 2.x 及以上）或`google_search_retrieval`工具（Gemini 1.5）来检索互联网内容。

- **禁用搜索（Disable）：** 不在请求中添加任何搜索工具，模型只使用已有知识回答。  
- **自动搜索（Auto）：** 在 `generate_content`（或新版`generateText`）请求中，传入包含 Google Search 工具的配置，例如（Python SDK 示例）：  
  ```python
  from google import genai
  from google.genai import types
  client = genai.Client()
  grounding_tool = types.Tool(google_search=types.GoogleSearch())
  config = types.GenerateContentConfig(tools=[grounding_tool])
  response = client.models.generate_content(
      model="gemini-2.5-flash",
      contents="Who won Wimbledon this year?",
      config=config
  )
  print(response.text)
  ```  
  示例说明了启用`google_search`工具。模型内部会根据问题内容决定是否进行网络检索，并返回答案。

- **强制搜索（Forced）：** 可通过配置强制检索，例如设置`dynamic_retrieval_config.mode = MODE_ALWAYS`（若支持）或将阈值设为0，使得任何查询都触发搜索。或者在提示中指示“必须先搜索再回答”。目前文档没有直接给出`tool_choice`参数，通常依赖`dynamic_retrieval_config`来控制。以下示例演示动态检索阈值配置：  
  ```python
  dynamic_config = types.DynamicRetrievalConfig(
      mode=types.DynamicRetrievalConfigMode.MODE_DYNAMIC,
      dynamic_threshold=0.0  # 阈值0表示始终检索
  )
  config = types.GenerateContentConfig(
      tools=[types.Tool(google_search_retrieval=types.GoogleSearchRetrieval())],
      dynamic_retrieval_config=dynamic_config
  )
  response = client.models.generate_content(
      model="gemini-1.5-flash",
      contents="Give me the latest stock price of XYZ.",
      config=config
  )
  ```  
  和展示了如何配置动态检索。参数`dynamic_threshold`可设为0（总是检索）或1（从不检索），`mode`可设为`MODE_ALWAYS`或`MODE_NONE`（需参考SDK文档具体取值）。

**API 参数与示例：**  
- 端点：Google GenAI API（如`POST v1beta/generativeModels:generateContent`）。  
- `model`：如`gemini-2.5-flash`（支持最新搜索功能）或`gemini-1.5-flash`（旧版接地工具）。  
- `tools`：数组，包含类型为 GoogleSearch 或 GoogleSearchRetrieval 的工具。  
- `dynamic_retrieval_config`：可选，用于设定自动检索阈值。  
示例请求（Python SDK）参见。

**权限与设置：** 需要 Google Cloud 项目与 Generative AI Studio 配置，启用相应 Gemini 模型和 Google Search 接地功能。调用时需要设置 Google API Key 或 OAuth 令牌，并可能需要付费订阅（目前按调用次数付费）。

**限制与成本：** 每次检索依赖 Google 搜索或合作伙伴数据源，通常延时几百毫秒到几秒不等；付费模式下按检索次数或返回结果计费（例如博客提到 $35/1000 queries）。隐私方面，请求内容会发送给 Google，需遵守其隐私政策。若搜索功能未启用或失败，Gemini 仅返回训练数据内的答案。Gemini 使用复杂检索决策，但具体模型输出流程（如是否有中间调用标记）可能不公开。

**降级行为：** 如果网络不可用（无 Internet），模型会无法执行工具调用，应由开发者捕获错误并降级处理（例如仅返回静态答案或提示“不使用搜索”）。

**后端实现建议：**  
- *强制搜索*：由于 Gemini 没有直接的 `tool_choice` 参数，后端可在模型调用前先行发起搜索（调用 Google Search API），然后将搜索摘要放入提示中再让模型回答。  
- *自动搜索*：使用 SDK 自带的动态检索机制。可先尝试默认运行，观察是否满足需求。建议在提示中适当引导模型“在回答之前考虑搜索”。  
- *安全控制*：可设置检索阈值避免不必要的调用，或者捕获 tool 调用结果进行过滤/审计，避免模型泄露敏感查询。

**验证示例：** 使用上述 Python 代码，检查返回结果中是否包含实时信息。可调整 `dynamic_threshold` 或提示词来测试不同策略下模型的行为和答案质量。

## Perplexity API

**模式支持：** Perplexity 提供统一的 **Agent API**（兼容 OpenAI Responses 格式）。该接口内置多个工具，包括 Web 搜索 `web_search`，方便跨模型调用并附带源引用。

- **禁用搜索（Disable）：** 在请求中不传 `tools` 字段或使用空数组。此时模型（可选 GPT-5.5 等）直接在知识库中回答，无外部检索。  
- **自动搜索（Auto）：** 在请求中传入 `"tools":[{"type":"web_search"}]`。Perplexity 模型默认 `tool_choice:"auto"`，会根据问题自行决定是否使用搜索工具。例如：  
  ```python
  from perplexity import Perplexity
  client = Perplexity()
  response = client.responses.create(
      model="openai/gpt-5.5",
      input="Summarize the current trends in AI.",
      tools=[{"type": "web_search"}],
      instructions="You may use the web_search tool for up-to-date information."
  )
  print(response.output_text)
  ```  
  展示了类似的用法。返回结果中会包含搜索调用列表和最终生成的回答片段。

- **强制搜索（Forced）：** Perplexity Agent API 与 OpenAI Responses 接口兼容，因此也支持 `tool_choice` 参数。将 `tool_choice:"required"`（或 `"search"`) 加入请求，强制模型执行至少一次工具调用。示例：  
  ```json
  {
    "model": "openai/gpt-5.5",
    "tools": [{"type": "web_search"}],
    "tool_choice": "required",
    "input": "Explain the latest NASA space mission developments."
  }
  ```  
  此外，Perplexity 提供预设（preset）如 `"pro-search"` 可自动启用搜索工具。  

**API 参数与示例：** 与 OpenAI 类似，使用 `POST /v1/agent` 或 `/v1/responses`（OpenAI SDK 兼容）端点。参数包括：  
- `model`：支持 GPT-5 系列、Perplexity 自有模型（如 `perplexity/gpt-3.5`）等。  
- `tools`：工具数组，如`[{"type":"web_search"}]`。。  
- `tool_choice`：可选 `"auto"`（默认）或 `"required"` 强制调用。  
- `instructions`：可选，用于提示模型如何使用工具。  

示例请求：  
```bash
curl https://api.perplexity.ai/v1/agent \
  -H "Authorization: Bearer $PERPLEXITY_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "openai/gpt-5.5",
    "input": "What are the major events in tech this week?",
    "tools": [{"type": "web_search"}],
    "tool_choice": "required"
  }'
```  
Perplexity 响应结构中，将在 `output` 字段列出多个对象：包括类型为 `"tool_use"` 或 `"search_results"` 的工具调用，以及最终 `"message"` 输出。

**权限与设置：** 需要 Perplexity API Key 和相应的访问权限（Agent API 是默认开放的）。可以使用 OpenAI SDK 兼容模式（仅需设置 Base URL 为 `https://api.perplexity.ai/v1`）。

**限制与成本：** Perplexity 按请求消耗的令牌和工具调用次数计费。搜索工具调用产生额外成本（如所示）。响应会包含详细的 token 计数和工具调用成本。隐私政策见其文档，不会存储未匿名的用户数据。若搜索不可用（例如网络问题），Perplexity 可能返回包含错误信息的响应或仅返回模型自有知识的回答。

**降级行为：** 如果无法使用 Web 搜索工具，可捕获错误并决定是否重试或返回普通答案。可以在提示中限制最大调用次数（`max_tool_calls` 参数）防止循环搜索。

**后端实现建议：**  
- *强制搜索*：后端可先使用 Perplexity 的 **Search API**（独立接口）自行检索，再将结果摘要与问题一起提供给 Agent 模型。例如：`client.search.create` 先获取结果，再将`results`文本拼入`input`。  
- *自动搜索*：直接依赖模型的决策即可，可在 `instructions` 中说明场景使用。如示例，将指南嵌入请求中。  
- *最佳实践*：可使用 Perplexity 提供的 `pro-search` 预设（不需显式指定工具）；定期监测模型输出是否包含搜索内容，以验证模式生效。  

**验证示例：** 调用示例代码，检查 `response.output` 中是否包含 `"type":"search_results"`，以及最终答案包含引用的事实来源（`"annotations"` 字段）。  

## Claude (Anthropic)

**模式支持：** Claude 平台通过“消息 API”支持**服务端工具**。Anthropic 提供 `web_search` 工具（多个版本，如`web_search_20260209`等）供模型调用。

- **禁用搜索（Disable）：** 不在请求中包含任何工具（即省略或空的 `tools` 列表），模型仅使用训练知识回答。  
- **自动搜索（Auto）：** 在发送给 Claude 的 JSON 中加入 `tools:[{"type":"web_search_xxxxxx","name":"web_search"}]`。例如（Python SDK 示例）：  
  ```python
  import anthropic
  client = anthropic.Anthropic(api_key="YOUR_API_KEY")
  response = client.messages.create(
      model="claude-opus-4-8",
      max_tokens=1024,
      tools=[{"type": "web_search_20260209", "name": "web_search"}],
      messages=[{"role": "user", "content": "What's the latest news about the Mars rover?"}]
  )
  print(response["content"])
  ```  
  上例中，Claude 会“自动”判断是否需要调用搜索，并返回包含引文的回答。

- **强制搜索（Forced）：** 设置 `tool_choice` 为 `"required"`（或通过提示词）强制调用工具。例如：  
  ```python
  response = client.messages.create(
      model="claude-opus-4-8",
      max_tokens=1024,
      tools=[{"type": "web_search_20260209", "name": "web_search"}],
      tool_choice={"type": "required"},
      messages=[{"role": "user", "content": "List recent breakthroughs in renewable energy."}]
  )
  ```  
  Claude 将在回答前必定执行搜索。提到默认的 `tool_choice:{"type":"auto"}`，通过改变为 `"required"` 即可强制调用。

**API 参数与示例：** 使用Anthropic提供的Messages API。关键字段：  
- `model`：如`"claude-opus-4-8"`等最新模型。  
- `messages`：对话内容（必须包含用户角色）。  
- `tools`：工具定义数组，例如 `[{"type":"web_search_20260209","name":"web_search","max_uses":5}]`。其中 `type` 指定工具版本，`name` 为工具调用标识（可任意），可选 `max_uses` 控制最多调用次数。  
- `tool_choice`：控制工具调用策略，默认 `{type:"auto"}`，可设置 `{type:"required"}`。  

示例请求已在上文给出。返回 JSON 会在 `content` 中包含网页内容以及引用。若模型调用了 `web_search`，则返回数据中会含有 `"tool_use"` 块，表示 Anthropic 已执行工具；最终的回答中带有来源引用。

**权限与设置：** 需要 Anthropic API Key。无需额外配置，只要模型版本支持工具（Claude Opus 4.7+即支持）。可选服务器设置如“Allowed Callers”配置以限制直接调用。文档中的工具版本`web_search_20260209`及以上版本支持动态过滤、分批调用等功能。

**限制与成本：** Claude 按 token 计费，无单独工具调用费。但启用搜索会增加上下文长度和模型推理时间。动态过滤工具版本可减少无关信息带来的 token 消耗。隐私方面，若启用零数据保留（ZDR），搜索结果不会存储。若搜索功能不可用或超出最大搜索次数，Claude 会直接返回已有知识回答。**注：**Claude 平台的工具功能目前在不同部署（AWS、Foundry、Google Cloud）上可能支持情况不同。

**降级行为：** 如果网络搜索调用失败，可检查 API 的 `stop_reason`（如 `"tool_error"`）并决定是否重试或忽略。可以在应用层捕获该情况并返回默认回答。

**后端实现建议：**  
- *强制搜索*：使用 `tool_choice:"required"` 强制模型触发工具。如需更高把控，也可预先使用搜索 API，自行获取结果，然后将结果以“系统消息”形式注入模型上下文。  
- *自动搜索*：只需按上述配置正常调用即可，让 Claude 自动判断。提示词可微调触发倾向，例如加入 `"Always use web_search when answering."` 等。  
- *测试建议*：在开发环境中尝试不同类型问题，验证 Claude 是否触发工具调用（可检查 API 返回中是否包含 `tool_use` 块）。  

**验证示例：** 运行上述 Python 代码，观察输出是否包含 `web_search` 调用结果与引用。通过修改 `tool_choice` 或移除工具参数验证模型行为差异。

## Grok (xAI)

**模式支持：** xAI 的 Grok 系列模型通过 Agent Tools API 支持实时网络搜索。支持两类方法：旧接口 `search_parameters` 控制（模式：`"off"/"auto"/"on"`），以及新版 `tools`（与 OpenAI Responses 兼容）模式。

- **禁用搜索（Disable）：** 请求中不包含任何搜索工具（`tools` 为空或不传）。模型仅基于自身知识回答。  
- **自动搜索（Auto）：** 使用 Agent Tools 接口时，在请求中加入工具：`"tools":[{"type":"web_search"}]`。模型默认按需使用搜索。示例（OpenAI SDK 兼容）：  
  ```python
  from openai import OpenAI
  client = OpenAI(api_key="XAI_API_KEY", base_url="https://api.x.ai/v1")
  response = client.responses.create(
      model="grok-4.5",
      input=[{"role":"user","content":"What is xAI?"}],
      tools=[{"type":"web_search"}]
  )
  print(response.output_text)
  ```  
  提供了类似结构。Grok 会执行一次或多次搜索（视问题而定）并返回综合答案。  

- **强制搜索（Forced）：** 可采用旧版参数`"search_parameters":{"mode":"on"}`来指定始终搜索。或者在 Agent Tools 中设置逻辑（例如在提示中指示“先搜索”）。当前主流做法是后端先行查询，并将结果附加给模型。  

**API 参数与示例：**  
新版 Agent Tools API（兼容 OpenAI Responses）要求：  
- `model`：如`"grok-4.5"`。可指定地区端点（如 `eu-west-1.api.x.ai`）。  
- `input`/`prompt`：用户提问。  
- `tools`：数组，此处可填`{"type":"web_search"}`。也可配合其他工具如`x_search`。  
- （旧版）`search_parameters`：如果使用Legacy接口，可设置 `{"mode":"off"|"auto"|"on"}`和其他选项。  
示例请求（XAI Responses API）：  
```bash
curl https://api.x.ai/v1/responses \
  -H "Authorization: Bearer $XAI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "grok-4.5",
    "input": [{"role":"user","content":"Tell me about breakthrough news in AI this week."}],
    "tools": [{"type": "web_search"}]
  }'
```  
如所示，请求结果包含带引用的回答。

**权限与设置：** 需要注册并获取 xAI API Key。默认使用“全球”端点，也可指定区域端点。无须额外配置即可使用 Web 搜索工具。  

**限制与成本：** 与其他大模型类似，根据模型版本及 token 用量计费。启用搜索会增加响应时间和上下文长度。私隐方面，xAI 文档宣称遵守零保留原则；请求内容短暂用于生成结果但不存档。若搜索失败（如网络或API错误），Grok 将只基于已有知识输出，或返回错误提示。  

**降级行为：** 如果调用搜索工具无果，开发者可捕获错误或超时并返回一个不包含最新信息的答案。也可提示用户无法实时检索。  

**后端实现建议：**  
- *强制搜索*：目前建议使用外部搜索后将结果传给模型：即先用自己的网络搜索接口检索，格式化结果，连同原问题一起输入模型。例如在 prompt 内附加“根据以下搜索结果回答：...”并给出文本块。  
- *自动搜索*：使用`tools:[{"type":"web_search"}]`即可，模型自行调用一次或多次（xAI 模型在 Agent Tools 中会自动循环检索直到构建答案）。提示词可鼓励或限制搜索频率。  
- *测试方法*：通过控制`tools`字段的有无，以及（如可能）设置`search_parameters.mode`来验证输出对比。  

**验证示例：** 运行上述 cURL 或 SDK 示例，确保响应中包含 `sources` 或 `citations` 字段（类似输出），并检查答案正确引用了搜索结果。

## 模型支持对比表

| 模型        | (A)禁用搜索 | (B)自动搜索 | (C)强制搜索 | 实现方式/备注                                       |
|-------------|------------|-------------|-------------|-------------------------------------------------|
| **ChatGPT (OpenAI)** | 支持（不传`tools`） | 支持（传`tools:[{"type":"web_search"}]`，`tool_choice:"auto"`） | 支持（`tool_choice:"required"`或提示驱动） | 使用Responses API；需OpenAI Key；额外搜索成本；按结果引用来源。|
| **Google Gemini** | 支持（不传工具） | 支持（`tools:[Tool(google_search)]`，默认动态决定） | 部分支持（无直参，可通过`dynamic_retrieval_config`阈值或提示） | 使用Google GenAI API；需Google Key；可设置动态阈值；无直参可用，推荐手动查询+传参。|
| **Perplexity** | 支持（不传`tools`） | 支持（`tools:[{"type":"web_search"}]`，默认`tool_choice:"auto"`） | 支持（`tool_choice:"required"`或使用`pro-search`预设） | Agent API兼容OpenAI；需Perplexity Key；额外搜索调用费；可用OpenAI SDK或Perplexity SDK。|
| **Claude (Anthropic)** | 支持（不传`tools`） | 支持（`tools:[{"type":"web_search_xxx"}]`，默认`tool_choice:auto`） | 支持（`tool_choice:{"type":"required"}`或提示） | Messages API；需Anthropic Key；无额外调用费；支持多版本工具；结果带引用。|
| **Grok (xAI)** | 支持（不传`tools`） | 支持（`tools:[{"type":"web_search"}]`） | 部分支持（旧版`search_parameters.mode:"on"`或提示） | Agent Tools API；需xAI Key；可设置地域；支持返回引用；推荐外部预查实现强制。|

**说明：** 表中“支持”表示模型及其 API 提供了相应能力。所有模型在禁用搜索模式下均可工作（仅限内部知识库）；自动搜索模式通常由传入搜索工具参数实现；强制搜索则依赖特定参数（如 `tool_choice`）或额外的提示/预检索逻辑实现。实现难度取决于模型开放的参数接口（ChatGPT 和 Claude 最为明确）。

**参考文献：** 上述内容主要来自各模型的官方文档和开发者指南等，以及权威博客和开发者论坛。各示例均使用真实文档示例格式注明，并附带源码片段以便读者验证。