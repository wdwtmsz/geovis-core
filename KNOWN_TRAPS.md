# KNOWN_TRAPS.md

本文件是 `geovis-core` 唯一可信的验证结论来源。
SKILL.md 描述的是流程编排，不是引擎行为——引擎行为以本文件和实际代码为准。
每条结论都标注了验证方式；未来改动如果推翻了某条结论，请更新对应条目并注明日期，不要直接删除。

---

## 跨引擎通用原则

1. **先查真实消费端界面，再决定要不要在适配器里做出某个状态。**
   不要为一个真实用户永远触发不到的场景写代码——Gemini 的"强制搜索"、Perplexity 的
   "禁用搜索"都是这么被排除掉的。反过来，如果界面上确实有对应开关（比如 ChatGPT 的
   搜索按钮），就必须做，不能因为"跟别家不一致"就简化掉。

2. **测的是检索层，不是生成层。**
   `geovis-core` 每个适配器要强制输出的核心字段是 `search_verified`（这次到底搜没搜）
   和检索到的域名/来源列表。回答文字本身、语气、是哪个模型写的，都不是要测量的对象。

3. **不覆盖 temperature，用各家 API 默认值。**
   真实消费端产品用的是各家自己调过的默认 temperature，人为覆盖成某个"标准值"反而
   降低了跟真实用户体验的一致性。稳定性问题不靠固定 temperature 解决，靠重复抽样
   解决（同一客户同一问题一周内测 3-5 次，取分布不取单次结果）。即使 temperature=0
   也不保证完全确定性输出，不要指望靠它消灭波动。

4. **模型版本必须对照当前实际的免费/主流消费端产品，不能用旧版本占位符。**
   API 里能调用的模型清单和消费端产品实际提供的模型，经常不是同一批（Gemini 2.5
   系列已经被 3.x 取代就是一次实例）。每次验证前先去对应产品官网确认当前界面上
   显示的是哪个模型。

5. **验证适配器代码对不对，不能靠汇总表格，必须亲自读完整的 `raw_answer` 原文。**
   测试脚本必须显式写 `from geovis_core import scan_one`，逐条把 `result.raw_answer`
   完整打出来，**independent** 逐题判断 `client_mentioned` 对不对——不能只看汇总表格里
   的 True/False，也不能拿别的引擎或别的脚本的历史数据做参照。

   这条教训是 Perplexity 验证反复踩出来的，中间至少两次因为脚本走岔（env var 名字不对、
   工作目录不对导致文件写到错的位置）、数据被截断（只打印了 raw_answer 前 300 字符）
   而产生了"看起来全对"的假验证。等你逐条读原文的时候才发现：之前截断的答案里根本没
   看到品牌名，但汇总表上已经打了勾。

   具体做法：
   - 测试脚本第一行一定是 `from geovis_core import scan_one`，不绕路调 adapter 内部函数
   - 每个 query 的 `raw_answer` **完整打印**，不截断、不省略
   - 验证者必须**逐条独立阅读原文**做出判断，再把判断跟 `client_mentioned` 字段对照
   - 不同引擎分开验证，不要拿 Gemini 的结论去推断 Perplexity 对不对
6. **单次快照不能代表真实提及情况——这是本项目最重要的方法论约束。**
   
   ChatGPT 对同一个探针问题（Q1、Q6），间隔数小时的两次调用，`client_mentioned`
   从 `True` 变成了 `False`，原文内容确实发生了实质性变化，不是判断逻辑的问题。

   这是本项目**第一次用真实数据实测到的采样波动**，也是截至目前分量最重的一条
   验证结论。它直接证明了 Module 4 不能靠单次扫描得出"提及/不提及"的结论——
   必须按最开始定的方法论（原则 #3），同一周期内多次抽样，报**"提及率"**
   而不是某一次的 True/False。

   具体含义：
   - 报告里不能写"Gemini 提到 PetSmart"，只能写"Gemini 在 N 次抽样中提及率 X/X"
   - 四引擎之间的"不一致"有三种可能来源：① 搜到不同网页（Q6 已验证）、
     ② 同一引擎时间维度上的波动（本条）、③ 模型本身的生成随机性
   - 即使某个引擎单次跑出了全 True，也只说明它抽样友好，不代表它是唯一可靠的数据源
   - 即使 temperature=0 也不保证确定性输出（原则 #3 已预见到这一点）

   后续每轮验证脚本都应重复跑 3-5 次，把 `client_mentioned` 字段扩展为
   `mentioned_count / total_runs` 的形式，而不是输出单个布尔值。

## Gemini

**当前使用模型**：`gemini-3.5-flash`（消费端标签"3.5 Flash"，2026-05-19 起 GA 稳定版）。
**不要用** `gemini-2.5-flash`——已过时，不是当前免费版实际使用的模型。
2026 年 4 月起，Gemini 免费版只能用 Flash / Flash-Lite，Pro 系列完全付费——这意味着
真实客户的终端消费者大概率碰不到 Pro 系列，测试和生产都应以 Flash 为准。

**三态验证结论（在 gemini-2.5-flash 和 gemini-3.5-flash 上均复现一致）**：

| 状态 | 结论 | 验证方式 |
|---|---|---|
| 禁用搜索 | 不传 `google_search` 工具即可，无单独关闭开关 | 回答给出陈旧/训练数据里的答案，无 grounding_metadata |
| 自动搜索 | 加 `google_search` 工具，默认行为即为自动判断 | 回答给出实时数据，`grounding_metadata` 存在，`web_search_queries` 非空 |
| 强制搜索 | **不支持。** `google_search_retrieval` + `dynamic_threshold` 在现役模型上直接报 400：`google_search_retrieval is not supported. Please use google_search tool instead.` | 两个模型版本均复现同一报错 |

**产品设计结论：Gemini 消费端界面（gemini.google.com）没有手动"强制联网搜索"开关**
（已通过实际查看界面确认）。真实用户从头到尾都在"自动"状态。因此 `gemini.py` 适配器
**只需要一种模式**，不做三态分支：

- 固定使用 `google_search` 工具，不设置任何"强制/禁用"逻辑
- `search_verified` 判断依据：`grounding_metadata` 是否存在 且 `web_search_queries` 非空
- "禁用搜索"的测试结果仅作为历史对照（证明搜索确实是让答案变准的原因），不需要成为适配器的可配置状态

### ⚠️ 核心陷阱：Gemini 批量调用必须加间隔，不能无间隔连续或并发发送

观察到三种不同的失败信号，在逐条加间隔重跑后能稳定通过，确认至少部分失败与请求
过于密集有关，不完全是随机的服务端波动：

| 失败信号 | 出现场景 |
|---|---|
| `503` — 高负载 | 连续发送若干条后 |
| `Server disconnected` — 连接断开 | 同上，复用 HTTP 连接时更频繁 |
| `SSL UNEXPECTED_EOF_WHILE_READING` — SSL 层读中断 | 同上 |

**Module 4 设计约束（硬性要求）**：

Module 4 的批量调度逻辑，凡是涉及连续调用 Gemini 的地方，必须在请求之间留出间隔
（参考值：**3 秒**），不能无间隔连续发送或并发发送。

这条不是防御性的过度设计，是三次真实故障确认出来的必要条件。Module 4 那部分调度
代码还没写——这条规矩在动工之前就定下来，不能等写完了再想起来补。

同时，因为 Gemini 已经必须顺序执行 + 间隔，Module 4 的调度器设计自然以 Gemini
为瓶颈：Grok 和 Perplexity 可以搭 Gemini 的便车顺序执行，也可以跟 Gemini 的间隔
重叠并发（取决于各自 API 的容忍度，待验证），但 Gemini 自己是不可并发的。

---

## Perplexity

**当前使用模型**：`sonar`。
消费端界面的"Model"下拉菜单（Sonar 2 / GPT-5.6 / Gemini 3.1 Pro / Claude Sonnet 5 等）
全部锁着，**不包含免费默认模型的信息**——Perplexity 官方明确说明界面不会告知用户
具体使用了哪个 Sonar 变体，这是产品故意设计成不透明的，不是我们没查到。`sonar` 是
官方文档列出的最基础模型，是目前能拿到的最接近的近似，**不是确认的对应关系**，
需要定期用真实网页端结果抽查对照。

**产品设计结论：Perplexity 消费端界面没有"禁用搜索"选项**（已通过实际查看界面确认，
Search 模式下拉菜单只有 Search / Deep research / Model council / Learn step by step，
无关闭项）。这跟 Gemini 的"无强制搜索"是同一类情况——真实免费用户没有这个状态可选。

**五条参数验证结论**：

| 测试 | 结果 |
|---|---|
| `disable_search: true`（**顶层参数**） | ✅ 真正禁用，回答为陈旧数据，无 `search_results` 字段 |
| `web_search_options.disable_search: true`（**嵌套写法**） | ❌ **无效，被静默忽略，继续搜索**——不报错，看起来像配置生效了，实际没有 |
| `enable_search_classifier`（顶层） | 搜索照常进行，但因为 Perplexity 默认就搜索，无法确认此参数是否真的被识别 |
| `enable_search_classifier`（嵌套） | 同上，无法区分 |
| 不传任何参数（默认） | ✅ 默认即搜索 |

> ⚠️ **本轮最危险的坑**：`disable_search` 必须写在请求体**顶层**，绝不能嵌套在
> `web_search_options` 里。嵌套写法不会报错，只会静默失效并继续搜索——如果照抄某份
> 研究报告里的嵌套写法，会在毫无察觉的情况下把"已禁用"的请求发出去，实际却在搜索。

**`perplexity.py` 适配器设计**：

- 正常调用，不传 `disable_search`，`enable_search_classifier` 可加可不加（无法证明其效果，加不加不影响结果）
- `search_verified` 判断依据：`search_results` 字段是否存在且非空——目前四个引擎里最干净、
  歧义最小的信号
- 不做"禁用/自动/强制"三态分支，Perplexity 本质上只有"搜索"一种生产状态

---

## ChatGPT（经 OpenRouter）

**当前使用模型**：`openai/gpt-5.5`（ChatGPT 免费版当前实际默认模型）。

**两条路径验证结论（2026-07-12 实测）**：

| 路径 | 方式 | 结果 |
|---|---|---|
| 路径二：不传 tools | 纯模型知识 | ❌ 无搜索，拒绝回答实时汇率 |
| 路径二：`tools: [web_search]` + `tool_choice: auto` | 自动搜索 | ✅ 搜索成功，返回实时汇率 + URL citation |
| 路径二：`tools: [web_search]` + `tool_choice: {type: web_search}` | 强制搜索 | ✅ 搜索成功，返回实时汇率 + URL citation |
| 路径一：`plugins: [{id: "web", engine: "native"}]` | OR 插件机制 | ✅ 搜索成功，返回实时汇率 + 多源 URL citation |

> 两条路径都通，`chatgpt.py` 可以通过标准 OpenAI `tools`/`tool_choice` 字段控制搜索，
> 不需要依赖 OpenRouter 的 `plugins` 机制。

**产品设计结论：ChatGPT 消费端联网开关默认关闭。**

### ⚠️ 核心陷阱：ChatGPT 与 Claude 消费端默认状态正好相反

| | ChatGPT | Claude |
|---|---|---|
| **多数用户的默认状态** | 搜索**关闭**（模型仍会自主判断是否搜索） | 搜索**打开**（等同于始终允许搜索） |
| **少数手动触发状态** | 强制搜索（用户主动点搜索按钮） | 彻底禁用（用户主动关掉联网） |

这意味着 `force_search` 参数的语义对两家**不同**：

- **ChatGPT**：`force_search=False`（或不传）→ 对应多数用户的默认体验（模型自主判断）
- **Claude**：反过来——Claude 的默认是搜索开启，所以 `force_search=False` 在 `claude.py` 里应该映射到 Claude 的**默认开启**状态，而不是关闭。如果参数名叫 `force_search` 容易造成误解，可以考虑在 `claude.py` 里换个更贴切的参数名（比如 `web_search_disabled` 或直接用三态枚举 `auto`/`on`/`off`）。

> 这条是 2026-07-13 从 ChatGPT 验证 + 已知 Claude 消费端行为对比得出的规律，
> 写 `claude.py` 时必须对照检查，不能照搬 `chatgpt.py` 的参数语义。

### ChatGPT 适配器端到端验收（2026-07-13）

PetSmart 6 道题，**6/6 判断正确**。

**Q6（水族用品）出现了三引擎里第一次真实分歧**：

| 引擎 | Q6 是否提及 PetSmart |
|---|---|
| ChatGPT | ✅ 提到了 |
| Gemini | ❌ 没提 |
| Perplexity | ❌ 没提 |

三份 `raw_answer` 原文均已逐份核对，分歧真实存在，不是 `client_mentioned` 判断逻辑的
误判。这是"四引擎测的是不同的网页世界"目前为止**最直接的一次实证**——同一道题、
同一个品牌、同一天跑，三个引擎搜到/引用的网页不同，导致结论不同。报告披露时可以用
这个具体案例来说明为什么需要多引擎交叉验证。

---

## Claude（经 OpenRouter）

**当前使用模型**：`anthropic/claude-sonnet-4-6`。

**两条验证结论（2026-07-13 实测，v1 + v2 两轮）**：

| 路径 | 方式 | 结果 |
|---|---|---|
| 路径一：plugins native | `plugins: [{id: "web", engine: "native"}]` | ✅ HTTP 200，搜索成功，返回 TradingEconomics 数据 + URL citation annotations |
| 路径二：tools + tool_choice=none | 标准 Anthropic 协议，禁用搜索 | ❌ HTTP 400 |
| 路径二：tools + tool_choice=auto | 标准 Anthropic 协议，自动搜索 | ❌ HTTP 400 |
| 路径二：tools + tool_choice=tool | 标准 Anthropic 协议，强制搜索 | ❌ HTTP 400 |
| 路径二：换新版工具号 | `web_search_20260209` | ❌ HTTP 400 |

### ⚠️ 核心陷阱：Claude 经 OpenRouter 只能走 plugins 机制

原生 `tools`/`tool_choice` 协议在这个账号的**全部后端路由**上都失败：

| 后端 | 失败原因 |
|---|---|
| **Anthropic 直连** | 工具名被解析成空字符串 `''`，报 `Tool '' not found in provided tools`——疑似 OpenRouter 转发层 bug |
| **Amazon Bedrock** | 结构性不支持 `web_search` 工具类型，Bedrock 只认 `bash_*/custom/memory_*/text_editor_*/tool_search_tool_*` |
| **Google Vertex AI** | OpenRouter 自己的组织策略（`constraints/vertexai.allowedPartnerModelFeatures`）显式禁止 `claude-sonnet-4-6:web_search` |
| **Azure** | 同样报 `Tool '' not found in provided tools`，与 Anthropic 直连同款错误 |

`web_search_20250305` 已确认是当前有效版本，不是版本过期问题——试过 `web_search_20260209`
反而被**所有后端**拒绝，Google 端的报错里明确列出了合法标签列表，web_search 只有
`20250305` 一个版本。

### 适配器设计结论

因为 plugins 是**二元开关**（有或没有），不像 ChatGPT 的 `tool_choice` 能在 auto/force 之间
切两态，所以 `claude.py` **只做一种生产状态**：

- 固定使用 `plugins: [{id: "web", engine: "native"}]`
- `search_verified` 判断依据：annotations 中是否存在 `url_citation` 类型条目
- 不做 `force_search` 参数、不做三态分支——跟 Gemini/Perplexity 同级，不像 `chatgpt.py`
  那样需要切两态

> 这条是 2026-07-13 两轮验证（v1 路径二全挂 + v2 确认 plugins 唯一通路）的结论，
> 写 `claude.py` 时对照检查，不要照搬 `chatgpt.py` 的 tools/tool_choice 模式。

---

## Grok（xAI，直连）

**当前使用模型**：`grok-4.3`。

**四段验证结论（2026-07-13 实测）**：

| 段落 | 方式 | 结果 |
|---|---|---|
| 禁用搜索 | 不传 `tools` | ✅ HTTP 200，报训练数据旧值 ~151.80，`num_sources_used: 0` |
| 默认联网 | `tools: [{type: "web_search"}]` | ✅ HTTP 200，搜索成功，两轮搜索共 10+ 个源，返回实时汇率 161.73 |
| 旧版 `search_parameters` | `{search_parameters: {mode: "on"}}` | ❌ HTTP 422，`missing field 'input'`——确认弃用，不能走 `/v1/responses` 的旧格式 |
| `tool_choice` 精细控制 | `tool_choice: {type: "web_search"}` | ❌ HTTP 422，`data did not match any variant of untagged enum ModelToolChoice`——**不支持** |

**产品设计结论：Grok 免费版模型版本不透明，网页界面不显示具体版本号**（已通过实际查看
界面确认）。API 里用 `grok-4.3` 是出于成本考虑的选择（当前在售最便宜），**不是确认的
免费版对应关系**，跟 Perplexity 的 `sonar` 是同一类已知不确定性，需要定期用真实网页端
结果抽查对照。

### 适配器设计结论

`tool_choice` 不支持 → 无法切两态，`grok.py` **只做一种生产状态**，跟 Gemini/Perplexity
同级：

- 固定使用 `tools: [{type: "web_search"}]`
- `search_verified` 判断依据：`output` 数组中是否存在 `web_search_call` 类型条目，且 `action.sources` 非空——这是目前五个引擎里**最干净、最高信号量**的搜索确认方式（Grok 直接把搜索调用、查询词、来源 URL 全部暴露在 `output` 数组里，不需要从 annotations 或 metadata 里间接推断）
- `sources` 字段直接读取 `web_search_call.action.sources[].url`，结构明确、解析简单
- 不做 `force_search` 参数、不做三态分支

### ⚠️ 核心陷阱：cost 单位是 cost_in_usd_ticks，不是美元

xAI API 返回的 `usage` 里没有直接的美元金额，只有 `cost_in_usd_ticks` 字段。
**1 美元 = 100 亿 ticks（1e10）**，使用时必须先除以 1e10 才能得到实际美元成本。

这个值**已经包含 token 费用和工具调用费用**（比如 web search 的 $5/1000 次），
不需要自己按官方费率表分开算再相加——但如果直接把 ticks 当美元用，会把成本
高估**十亿倍以上**，是一类典型的"看起来有数字、其实读错单位"的坑。

---

- Perplexity 的搜索后端是自建爬虫（PerplexityBot）+ 自有排序算法 + Google/Bing API 补充
  的混合体，与 Google 结果重合度仅 25%-35%，与直接测 Gemini/ChatGPT 不冗余。
