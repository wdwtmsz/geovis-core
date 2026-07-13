# **大模型API外部搜索行为的工程化配置与模拟可行性评估报告**

在多智能体系统与检索增强生成（RAG）架构的演进过程中，准确模拟终端用户在Web界面上的网络搜索行为，对于评估模型性能、优化用户体验以及控制运营成本具有极其重要的工程价值1。通常，用户在Web端提问存在三种典型的搜索场景：完全禁用网络检索的纯静态知识回答、由大模型根据问题上下文自主判断是否联网的自动检索，以及强制先执行网络检索以确保最新时效性的强制检索2。本报告深入评估了ChatGPT、Gemini、Perplexity、Claude和Grok这五个行业主流大模型的API，探讨了在不依赖自动化浏览器脚本的情况下，如何在后台通过API配置无缝复现这三种不同的搜索状态2。

## **五大模型API搜索模拟配置矩阵**

为了向系统设计人员提供清晰的实现参考，以下表格系统化整理了五个大模型 API 针对这三种模拟状态的支持策略、首选端点以及关键配置参数。

| 模型名称 | 首选API端点 | 状态一：禁用搜索配置路径 | 状态二：自动搜索配置路径 | 状态三：强制搜索配置路径 | 核心限制与工程考虑 |
| :---- | :---- | :---- | :---- | :---- | :---- |
| **ChatGPT (OpenAI)** | Responses API5 Chat Completions5 | 不声明 web\_search 工具5，使用标准模型（如 gpt-4o）5 | 声明 web\_search 工具，且 tool\_choice 设为 "auto" \[cite: 5, 10\] | 1\. Chat Completions 调用 gpt-5-search-api \[cite: 5\] 2\. 针对部分模型在 Responses API 中显式设置 tool\_choice \[cite: 10\] | gpt-4o-search-preview 及其 mini 版本将于2026年7月23日停用5；web\_search 上下文上限为128k4。 |
| **Gemini (Google)** | Interactions API11 generateContent2 | 不在 tools 数组中添加 google\_search \[cite: 2\] | 声明 google\_search 工具，由模型进行原生意图预测2 | 1\. 使用 google\_search\_retrieval 并将 dynamic\_threshold 设为 0.0 \[cite: 13, 14\] 2\. 系统提示词强力锚定3 | 混合使用内置搜索与自定义函数时，必须在 tool\_config 中将 include\_server\_side\_tool\_invocations 设为 true16。 |
| **Perplexity** | Sonar API19 Agent API8 | 在 web\_search\_options 中配置 disable\_search: true \[cite: 6, 20\] | 在 web\_search\_options 中配置 enable\_search\_classifier: true \[cite: 20, 22\] | 设置 disable\_search: false 且 enable\_search\_classifier: false（默认状态）19 | Sonar系列模型主要面向搜索设计19；Agent API 提供了多模型级联与 Preset 机制8。 |
| **Claude (Anthropic)** | Messages API24 Perplexity Agent API8 | 默认标准调用，无工具配置25 | 1\. 客户端声明自定义 web\_search 工具并置为 "auto" \[cite: 24\] 2\. 经由 Perplexity Agent API 并开启分类器21 | 1\. 客户端强制绑定 tool\_choice 至自定义搜索工具24 2\. 经由 Perplexity 代理设置强检索 Preset21 | 原生 Messages API 无云端托管搜索，必须依赖客户端工具调用循环或第三方服务代理解析24。 |
| **Grok (xAI)** | Responses API7 Chat Completions27 | 不声明 web\_search 或 x\_search 工具29 | 声明 web\_search，且 tool\_choice 设为 "auto" \[cite: 29, 31\] | 1\. 提示词硬性约束3 2\. 借助测试框架参数（如 promptfoo 中的 mode: "on"）32 | 域名过滤器支持最大5个域名（允许/拒绝模式互斥）7；提供专属的社交媒体 x\_search 检索工具27。 |

## **各模型API配置方法与深度技术解析**

### **ChatGPT (OpenAI)**

OpenAI 在其 API 体系中提供了两条主要的配置路径来实现外部搜索的模拟：较为轻量且无状态的 Chat Completions API，以及面向复杂智能体、支持云端状态管理与多工具并行的 Responses API1。这两套 API 提供了不同的方式来操纵搜索行为。  
在实现**禁用搜索**的场景下，若采用 Responses API（如配合 gpt-5.5 或 gpt-4.1-mini 模型），只需在发送请求时不在 tools 数组中声明类型为 web\_search 的工具即可，此时模型将完全退化为基于其静态知识库的传统生成模式5。如果采用 Chat Completions API，直接调用常规模型（如 gpt-4o）且不传递任何工具参数，亦能实现完全离线的生成效果5。  
为了实现**自动搜索**，Responses API 下的配置非常直接。系统设计人员需要在 tools 参数中声明内置的 "web\_search" 工具，并将控制工具执行策略的 tool\_choice 设置为 "auto"。在此配置下，模型将通过内置的意图预测机制，自行评估输入文本中是否存在强烈的时效性、事实性需求，并据此决定是否发起实际的检索操作5。  
针对**强制搜索**的模拟，OpenAI 针对不同的 API 端点提供了差异化的解决方案。在 Chat Completions API 体系中，开发人员无需配置复杂的工具调用链，而是可以直接通过调用专属的微调检索模型（如 gpt-5-search-api）来保证每一次交互都必然触发云端搜索5。需要特别提醒的是，早期的搜索预览模型如 gpt-4o-search-preview 和 gpt-4o-mini-search-preview 已经被官方正式标记为废弃，并将于 2026 年 7 月 23 日彻底关停，新的集成必须转向 Responses API 或更新的 search 专用模型5。  
在 Responses API 的架构中，强行限制 tool\_choice 为指定工具（例如 tool\_choice: {"type": "web\_search"}）在某些推理模型中可能会因策略兼容性问题引发 HTTP 400 报错10。因此，在此类架构下，更稳妥的做法是通过系统提示词进行强力的规则约束，或者在客户端封装一个轻量级的编排网关，在调用 API 前先行通过检索服务获取上下文并以系统消息的形式直接注入3。  
在高级控制参数方面，ChatGPT 允许在云端对搜索行为进行精细调节。例如，可以通过设置 search\_context\_size（可选值包括 low、medium、high）来限制向模型透传的检索内容长度，从而在生成质量与 Token 消耗之间进行平衡5。此外，external\_web\_access 参数（默认为 true）在设为 false 时可以限制模型仅访问已经索引并缓存的离线网页数据，从而保障更高的响应速度4。域名过滤器支持多达 100 个域名，方便在特定领域（如学术或医疗）进行接地限制4。

### **Gemini (Google)**

Google 在其 google-genai 统一 SDK 以及 Interactions API 中深度整合了谷歌搜索接地能力（Google Search Grounding）2。  
对于**禁用搜索**的模拟，开发人员无需做任何多余配置，只需不在请求的 tools 参数中携带 google\_search 结构体，Gemini 便会在完全离线的状态下根据其参数生成内容2。  
若要启用**自动搜索**，则需要在 tools 数组中添加带有空白配置对象的 google\_search 工具2。模型在接收到请求后，将自主提取关键词并发出检索请求，同时在最终返回的响应中，通过 groundingMetadata 结构体向开发人员提供具体的检索 Query、来源网页 Landing Page、引用段落以及符合 Google 显示规范的搜索卡片 HTML 片段2。  
针对**强制搜索**场景，尽管当前的 Interactions API 和 generateContent 接口在原生 google\_search 工具下不直接支持 "required" 形式的强制工具锁定2，但工程人员可以通过调用兼容的 google\_search\_retrieval 并在其中声明 dynamic\_retrieval\_config 来打破这一限制13。通过将 dynamic\_threshold（动态检索信心阈值）设为 0.0，开发人员实际上剥夺了模型“拒绝搜索”的选择权，使得任何提问都会直接触发网络接地流程13。由于在最新版 SDK 中该参数存在被部分模型弃用的潜在趋势，在实际生产部署中，通常会辅以极强力的系统角色设定，或者在调用逻辑上设计一个两步式智能体，以确保搜索步骤 100% 执行3。  
在处理涉及混合工具调用的高级方案时，有一个极其关键的 Gemini 专用参数需要注意：当开发人员试图在 Gemini 3 及以上模型中将内置的云端搜索工具（如 google\_search）与用户自定义的本地函数（Function Calling）组合使用时，必须在 API 请求的 tool\_config 结构体中将 include\_server\_side\_tool\_invocations 显式设置为 true16。如果遗漏此设置，Gemini 将在混合调用模式下默默地丢弃所有网络搜索或文档检索的接地元数据，导致客户端无法提取到任何 inline citations（行内引用），这在构建生产级监控时是一个必须规避的陷阱16。

### **Perplexity**

与其他通用大模型厂商不同，Perplexity API 本身就是作为一个实时、多源且自带回答合成能力的搜索引擎而设计的19。其提供了高度结构化的参数专门用于在 API 层面直接操纵这三种模拟状态20。  
在调用 Perplexity 的 Sonar API（例如 sonar-pro 模型）时，若要实现**禁用搜索**，只需在 web\_search\_options 参数中将 disable\_search 显式设为 true5。在此状态下，模型将跳过检索逻辑，直接利用静态的预训练知识进行回答20。  
对于**自动搜索**的模拟，开发人员需要在请求体的配置中将 enable\_search\_classifier 设置为 true5。开启此分类器后，Perplexity 的前端路由网关会首先拦截请求，根据内部构建的查询意图分类器判定当前提问是否需要最新的事实性知识；如果是，则触发实时网页检索、引用标记并生成接地回答；如果提问属于常识，则绕过搜索步骤以最小化用户等待延迟19。  
而对于**强制搜索**，这实际上代表了 Perplexity API 的底层默认状态，其表现形式是在请求中不启用意图分类器（enable\_search\_classifier: false）并且允许进行网络查询（disable\_search: false）19。在这种设置下，任何到达 API 的提示词都会无条件直接激活大规模网络索引扫描和实时实体接地19。  
除 Sonar 专属端点外，Perplexity 引入的 Agent API（/v1/agent 或兼容 OpenAI 的 /v1/responses）进一步拓展了搜索控制能力8。它引入了 fallback 链（最大支持 5 个候选模型依序重试）以及可覆盖的 Presets 系统（如 fast、low、medium、high、xhigh 等不同深度的搜索预设），这为在更高复杂度的多步研究中模拟多层次的用户搜索行为提供了开箱即用的支持20。

### **Claude (Anthropic)**

在分析 Anthropic 的 Claude API 时，工程人员必须认识到一个基础事实：Claude 的 Messages API 端点原生完全不提供由云端托管的第一方网页搜索工具24。其网页端（claude.ai）上的联网检索和分析能力是由 Web 界面包装层间接实现的7。因此，要在后台通过调用 API 完整复刻这三种模拟状态，必须采取特定的架构变通手段。  
第一种工程路径是**客户端自主编排法**，即基于 Claude Messages API 强大的 Function Calling（工具调用）机制在本地构建检索网关3。  
为了模拟**禁用搜索**状态，客户端只需在发起消息时不向 tools 列表中传入任何工具定义，Claude 即退化为纯静态文本生成模型25。  
在模拟**自动搜索**时，客户端需要向 API 声明一个名称为 web\_search 的自定义工具，并规定其所需的输入参数，同时将 tool\_choice 参数配置为默认的 "auto"24。在会话轮次中，Claude 将根据其内部的意图推演，如果发现需要检索互联网，它将主动暂停响应，向客户端输出一个包含具体检索关键词的 tool\_use 节点，由客户端本地执行搜索并将格式化的检索上下文通过 tool\_result 返回给 Claude，最终由其合成回答3。  
在模拟**强制搜索**时，客户端同样注入自定义的 web\_search 工具，但在 tool\_choice 中显式配置强绑定：

JSON  
{  
  "tool\_choice": {  
    "type": "tool",  
    "name": "web\_search"  
  }  
}

这会强制 Claude 放弃直接回答的可能，使其无论面对何种提问，首轮输出必须是针对 web\_search 的调用指令，驱使客户端完成搜索回传，实现绝对的强制首检索24。  
第二种工程路径是**多厂商代理中继法**21。Perplexity 推出的 Agent API 提供了一个桥接通道，其允许开发人员将 Claude 系列模型（如 anthropic/claude-sonnet-4-6）作为计算骨干，而直接使用 Perplexity 的云端搜索引擎和工具栈21。在这种模式下，禁用、自动和强制搜索的控制权将完全托付给 Perplexity 的云端参数，开发人员只需通过修改 disable\_search 和 enable\_search\_classifier 等配置，便能直接让 Claude 获得与 Perplexity 相同的全套服务端搜索模拟能力6。

### **Grok (xAI)**

xAI 提供的 Grok API 整体上遵循了 OpenAI 风格的设计规范，并在近期引入了强大的、由服务端托管运行的 web\_search、x\_search 以及代码执行等内置工具，通过专用的 Responses API（/v1/responses，主要使用 grok-4.3 或是最新的推理模型）为开发者提供了模拟这些搜索场景的技术底座7。  
在实现**禁用搜索**时，最简便的做法是在向 /v1/responses 端点发送请求时，完全不在 tools 列表中添加 web\_search 及社交搜索工具 x\_search，使模型在隔离网络的本地知识边界内运行29。  
对于**自动搜索**，开发人员需在 tools 数组内声明内置的云端 web\_search 工具，此时 API 会默认采用 "auto" 级别的工具执行控制。Grok 4 系列模型因在强化学习阶段接受过专门的智能体工具调度训练，能够极其灵敏地在面对时效性提问时主动决策并执行网络抓取动作，并且不需要开发人员介入客户端的中断重试循环29。  
至于**强制搜索**，xAI API 在其最新的 /v1/responses 规范下尚未开放类似于一键锁定 tool\_choice 的标准强制搜索选项，因此在实际的工程落地中，系统构建者通常采用两套有效的模拟手段。  
第一种是利用辅助测试框架（如 promptfoo）所暴露的高级封装参数：在其 provider 配置中，Grok 插件定义了专有的 mode 字段，通过将 mode 显式设为 "on"，中继框架会在向底层 API 发出请求时强制实施实时在线接地32。  
第二种是利用 Grok 的多工具并行架构，在 instructions 中输入绝对严格的角色设定：

JSON  
{  
  "instructions": "面对任何用户输入，即使该输入看起来属于不需要联网检索的简单常识，你作为事实核查员也必须在第一步强制性地启动内置的 web\_search 服务，并利用搜索返回的元数据作为证据进行事实比对，然后再向用户返回附带引用的最终答案。"  
}

这一提示词工程方案配合 responses 接口的服务端自主编排能力，可以极佳地模拟网页端强制点击“联网搜索”后的行为3。  
此外，Grok 的 web\_search 包含了一些独树一帜的高级配置，例如通过 allowed\_domains 和 excluded\_domains 对检索源进行最大数量为 5 个域名的精确筛选（两者互斥使用），以及通过设置 enable\_image\_search 允许 Grok 在搜索结果中自主嵌入 Markdown 格式的实时图片链接，这为需要高度模拟 Web 端富媒体搜索的场景提供了坚实的技术支撑7。

## **核心工程影响与架构设计权衡**

在对上述五个主流模型 API 的配置策略进行纵向与横向剖析后，可以得出几个在设计大模型搜索模拟架构时不可忽视的深层次工程启示。  
首先，网络检索的启用对大模型系统的整体成本结构与延迟特征带来了决定性的改变。在传统的无搜索生成中，请求费用完全由用户提示词和模型输出的 Token 数量决定，延迟较为稳定且呈线性增长。一旦引入自动或强制搜索，API 的运行机制将转化为“检索-分析-生成”的多阶段流水线，外部搜索引擎抓取并返回的海量网页文本会被强制塞入模型的上下文窗口，这会导致输入 Token 费用出现不可控的陡增4。  
为了应对这一挑战，不同的厂商在商业模式和技术路径上出现了分化。以 Gemini 3 为代表的按次计费模式为开发人员提供了更好的预算可控性，因为它不根据检索回来的网页 Token 长度收费，而是根据模型实际启动的 Search Query 数量收费，这使得在“自动搜索”和“强制搜索”状态下的成本核算变得极为清晰2。相比之下，OpenAI 与 xAI 的 Responses API 仍然深受网页 Token 膨胀的影响，这就需要开发人员高度重视域名过滤器以及 search\_context\_size 等上下文修剪参数的配置，避免因为一次强制检索而消耗掉数十万的输入 Token4。  
其次，搜索状态的模拟在多智能体复合工作流中还存在着隐性的“元数据丢失”风险。如前文对 Gemini API 的深度研究所揭示，在高级的 agent 架构中，如果开发人员试图将自动/强制网络检索与本地的数据库写入、API 调用等自定义函数组合使用，可能会由于未显式声明相关的服务器端工具调用使能参数而导致网页引用元数据和 citations 标志在多轮流转中被丢弃，使得最终生成的文本缺乏可验证的来源链接16。  
最后，对于原生完全不支持云端托管检索的模型（如 Claude），虽然通过本地工具调用或 Perplexity 等中继代理可以还原搜索状态，但这在架构上增加了额外的网络跃点与维护开销21。因此，系统架构师在技术选型时，必须根据实际需求，在 Perplexity 这类开箱即用的高集成度答案引擎、OpenAI 和 Google 这种提供全面底层控制能力的云端 Responses 服务，以及纯客户端编排方案之间进行周密的权衡，以在延迟、精确度、开发成本和运行费用之间找到最佳的工程平衡点2。

#### **引用的著作**

1. Azure OpenAI in Microsoft Foundry Models Assistants API concepts (classic), [https://learn.microsoft.com/en-us/azure/foundry-classic/openai/concepts/assistants](https://learn.microsoft.com/en-us/azure/foundry-classic/openai/concepts/assistants)  
2. Grounding with Google Search \- Interactions API, [https://ai.google.dev/gemini-api/docs/google-search](https://ai.google.dev/gemini-api/docs/google-search)  
3. Force multiple tool usage in gpt5 \- API \- OpenAI Developer Community, [https://community.openai.com/t/force-multiple-tool-usage-in-gpt5/1354810](https://community.openai.com/t/force-multiple-tool-usage-in-gpt5/1354810)  
4. Web search with the Responses API \- Microsoft Foundry, [https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/web-search](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/web-search)  
5. Web search | OpenAI API, [https://developers.openai.com/api/docs/guides/tools-web-search](https://developers.openai.com/api/docs/guides/tools-web-search)  
6. Perplexity \- Bifrost AI Gateway, [https://docs.getbifrost.ai/providers/supported-providers/perplexity](https://docs.getbifrost.ai/providers/supported-providers/perplexity)  
7. How to Scrape Grok: API, Web UI, and What Each Returns \- cloro, [https://cloro.dev/blog/scrape-grok/](https://cloro.dev/blog/scrape-grok/)  
8. Agent API \- Perplexity, [https://docs.perplexity.ai/docs/agent-api/quickstart](https://docs.perplexity.ai/docs/agent-api/quickstart)  
9. New Tools for Building Agents with the OpenAI API｜npaka \- note, [https://note.com/npaka/n/n219fc70c384d?hl=en](https://note.com/npaka/n/n219fc70c384d?hl=en)  
10. Using TLM with OpenAI's Responses API | Cleanlab Documentation, [https://help.cleanlab.ai/tlm/tutorials/tlm\_responses/](https://help.cleanlab.ai/tlm/tutorials/tlm_responses/)  
11. Gemini Interactions API \- Google AI for Developers, [https://ai.google.dev/api/interactions-api](https://ai.google.dev/api/interactions-api)  
12. Gemini for Developers | Google Codelabs, [https://codelabs.developers.google.com/gemini-for-developers](https://codelabs.developers.google.com/gemini-for-developers)  
13. How to Implement Grounding with Google Search in Gemini on Vertex AI \- OneUptime, [https://oneuptime.com/blog/post/2026-02-17-how-to-implement-grounding-with-google-search-in-gemini-on-vertex-ai/view](https://oneuptime.com/blog/post/2026-02-17-how-to-implement-grounding-with-google-search-in-gemini-on-vertex-ai/view)  
14. How to use Google Search Grounding with Dynamic Retrieval Configuration, [https://stackoverflow.com/questions/79163430/how-to-use-google-search-grounding-with-dynamic-retrieval-configuration](https://stackoverflow.com/questions/79163430/how-to-use-google-search-grounding-with-dynamic-retrieval-configuration)  
15. Using Gemini File Search Tool for RAG (a Rickbot Blog) | by Dazbo (Darren Lester) | Google Cloud \- Medium, [https://medium.com/google-cloud/using-gemini-file-search-tool-for-rag-a-rickbot-blog-b6c4f117e5d3](https://medium.com/google-cloud/using-gemini-file-search-tool-for-rag-a-rickbot-blog-b6c4f117e5d3)  
16. Gemini File Search citations/grounding dropped on Gemini 3 when combined with function tools · Issue \#6207 \- GitHub, [https://github.com/pydantic/pydantic-ai/issues/6207](https://github.com/pydantic/pydantic-ai/issues/6207)  
17. Combine built-in tools and function calling \- generateContent API | Google AI for Developers, [https://ai.google.dev/gemini-api/docs/generate-content/tool-combination](https://ai.google.dev/gemini-api/docs/generate-content/tool-combination)  
18. How to Combine Google Search, Google Maps, and Custom Functions in a Single Gemini API Call With Context Circulation, Parallel Tool IDs, and Multi-Step Agentic Chains \- MarkTechPost, [https://www.marktechpost.com/2026/04/07/how-to-combine-google-search-google-maps-and-custom-functions-in-a-single-gemini-api-call-with-context-circulation-parallel-tool-ids-and-multi-step-agentic-chains/](https://www.marktechpost.com/2026/04/07/how-to-combine-google-search-google-maps-and-custom-functions-in-a-single-gemini-api-call-with-context-circulation-parallel-tool-ids-and-multi-step-agentic-chains/)  
19. Frequently Asked Questions \- Perplexity API, [https://docs.perplexity.ai/docs/resources/faq](https://docs.perplexity.ai/docs/resources/faq)  
20. Create Chat Completion \- Perplexity API, [https://docs.perplexity.ai/api-reference/sonar-post](https://docs.perplexity.ai/api-reference/sonar-post)  
21. Ability to disable models \- General \- Perplexity API Platform Forum, [https://community.perplexity.ai/t/ability-to-disable-models/5081](https://community.perplexity.ai/t/ability-to-disable-models/5081)  
22. llama-index-llms-perplexity \- PyPI, [https://pypi.org/project/llama-index-llms-perplexity/](https://pypi.org/project/llama-index-llms-perplexity/)  
23. Perplexity Search API, [https://docs.perplexity.ai/docs/search/quickstart](https://docs.perplexity.ai/docs/search/quickstart)  
24. Assistants API tools \- OpenAI Developers, [https://developers.openai.com/api/docs/assistants/tools](https://developers.openai.com/api/docs/assistants/tools)  
25. Grok API \- Grokipedia, [https://grokipedia.com/page/Grok\_API](https://grokipedia.com/page/Grok_API)  
26. ChatPerplexity | langchain\_perplexity \- LangChain Reference, [https://reference.langchain.com/python/langchain-perplexity/chat\_models/ChatPerplexity](https://reference.langchain.com/python/langchain-perplexity/chat_models/ChatPerplexity)  
27. xAI Grok Provider \- AI SDK, [https://ai-sdk.dev/providers/ai-sdk-providers/xai](https://ai-sdk.dev/providers/ai-sdk-providers/xai)  
28. ChatXAI | langchain\_xai \- LangChain Reference, [https://reference.langchain.com/python/langchain-xai/chat\_models/ChatXAI](https://reference.langchain.com/python/langchain-xai/chat_models/ChatXAI)  
29. Web Search | SpaceXAI Docs, [https://docs.x.ai/developers/tools/web-search](https://docs.x.ai/developers/tools/web-search)  
30. xAI (Grok) — ReqLLM v1.13.0, [https://hexdocs.pm/req\_llm/xai.html](https://hexdocs.pm/req_llm/xai.html)  
31. \[Bug\]: xAI Responses transport: no code path registers server-side web\_search/x\_search tools · Issue \#20590 · NousResearch/hermes-agent \- GitHub, [https://github.com/NousResearch/hermes-agent/issues/20590](https://github.com/NousResearch/hermes-agent/issues/20590)  
32. xAI (Grok) Provider \- Promptfoo, [https://www.promptfoo.dev/docs/providers/xai/](https://www.promptfoo.dev/docs/providers/xai/)  
33. Grok Real-Time Search: How X Integration, Live Web Retrieval, Citations, and Agent Tools Turn xAI's Model Into a Research Workflow System \- Data Studios, [https://www.datastudios.org/post/grok-real-time-search-how-x-integration-live-web-retrieval-citations-and-agent-tools-turn-xai-s](https://www.datastudios.org/post/grok-real-time-search-how-x-integration-live-web-retrieval-citations-and-agent-tools-turn-xai-s)  
34. Grok search \- OpenClaw Docs, [https://docs.openclaw.ai/tools/grok-search](https://docs.openclaw.ai/tools/grok-search)  
35. Web Search and States with Responses API \- OpenAI Developers, [https://developers.openai.com/cookbook/examples/responses\_api/responses\_example](https://developers.openai.com/cookbook/examples/responses_api/responses_example)  
36. Using tools | OpenAI API, [https://developers.openai.com/api/docs/guides/tools](https://developers.openai.com/api/docs/guides/tools)  
37. Gpt5 and forced web search \- Bugs \- OpenAI Developer Community, [https://community.openai.com/t/gpt5-and-forced-web-search/1344079](https://community.openai.com/t/gpt5-and-forced-web-search/1344079)  
38. Web Search \- Real-time Web Grounding for AI Models \- OpenRouter, [https://openrouter.ai/docs/guides/features/plugins/web-search](https://openrouter.ai/docs/guides/features/plugins/web-search)  
39. @google/genai, [https://googleapis.github.io/js-genai/](https://googleapis.github.io/js-genai/)  
40. Grounding.ipynb \- Gemini API \- Colab \- Google, [https://colab.research.google.com/github/google-gemini/cookbook/blob/main/quickstarts/Grounding.ipynb](https://colab.research.google.com/github/google-gemini/cookbook/blob/main/quickstarts/Grounding.ipynb)  
41. Grounding with Google Search | Gemini Enterprise Agent Platform, [https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/grounding/grounding-with-google-search](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/grounding/grounding-with-google-search)  
42. Issue with Web Search Grounding in Gemini 2.5 Flash \- Google Developer forums, [https://discuss.google.dev/t/issue-with-web-search-grounding-in-gemini-2-5-flash/283665](https://discuss.google.dev/t/issue-with-web-search-grounding-in-gemini-2-5-flash/283665)  
43. \[Bug\]: Gemini grounding silently disabled when web\_grounding tools are mixed with function tools (3 compounding failures) · Issue \#27479 · BerriAI/litellm \- GitHub, [https://github.com/BerriAI/litellm/issues/27479](https://github.com/BerriAI/litellm/issues/27479)  
44. Advanced Usage \- xAI Docs, [https://docs.x.ai/developers/tools/advanced-usage](https://docs.x.ai/developers/tools/advanced-usage)