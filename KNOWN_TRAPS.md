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

7. **任何声称"某段代码能不能跑、会不会报错"的文档，只要没有写明"已实际执行验证"，
   就当作未经证实的推断，不能直接采信。**

   这条比"SKILL.md 会过期"更进一步：连 Claude Code 自己刚生成的分析文档，只要涉及
   运行时事实（"这个参数能不能用""这个写法会不会报错"），也必须实际执行验证过，
   不能靠读代码推断。哪怕是看起来很详尽、很扎实的文档，也可能在关键结论上出错——
   WORKFLOW.md 就是最近一次实例。

   具体含义：
   - 读一份分析文档得出的结论 ≠ 真正跑过的结论
   - 两个来源的权重完全不同：文档里写的"经测试确认"如果没附实际输出截屏/日志，
     跟"据代码推断"等价
   - 本文件（KNOWN_TRAPS.md）里的每一条都标注了验证方式，正是为了跟这种文档区分开

8. **`verify_competitors()` 不能以"候选域名列表是否非空"作为触发核实的前提条件。**

   `verify_competitors()` 最初的设计是从 `sources`/`mentioned` 里提取候选域名列表，
   再以"列表非空"作为触发后续核实步骤的前提条件。这个设计的致命缺陷在于：如果 AI
   回答只提到竞品品牌名、没写域名（这种情况在实际测试中非常常见），候选域名列表
   就是空的，核实压根不会被触发，真实存在的竞品会被完全漏掉。

   这是跟 PetSmart 域名匹配 bug（Gemini 部分已验证过的那次）**同类型的问题**，
   只是发生在竞品核实这一侧——都是"上游提取环节产出了空结果 → 下游静默跳过"的
   模式，直到很晚才被发现。

   修复后触发条件改成"**只要有回答原文就核实**"，不再依赖候选域名列表是否非空。
   品牌名本身就可以作为核实入口（搜索引擎搜品牌名一样能找到官网），不需要先有
   一个域名才能开始核实。

   具体含义：
   - 任何以"如果 X 为空就跳过"为前置条件的核实步骤，都必须问一句：**X 为空是因为
     真的没有可核实的东西，还是因为上游提取漏了？**
   - 对 `verify_competitors()` 而言，唯一的跳过条件应该是"没有回答原文"（即原文
     本身就是空的），而不是"候选域名列表为空"
   - 这条跟原则 #5（必须逐条读原文判断，不能看汇总表）是同一根源：提取/汇总环节
     会丢信息，核实逻辑不能把提取结果当作完整、准确的输入

   **补充（Perplexity 空数组陷阱）：** 同一个函数还踩过另一个坑——`verify_competitors()`
   偶发返回空数组 `[]`，最初被误判为"prompt 太长触发了 token 上限"。实际上 8000
   字符远够不到任何现代模型的上下文上限，真实原因是 **Perplexity 官方论坛确认过
   的已知问题**：搜索/索引层间歇性退化，模型本身健康但拿不到搜索结果，返回一个
   "合法但空"的输出，不是报错。修复方式是对空数组结果**重试一次**（同一个 prompt
   重跑通常就能拿到正常结果），而不是拆分 prompt 或截断内容。

   具体含义：
   - 空数组 ≠ 真的没有竞品，也可能是搜索层暂时退化。先重试，再判断
   - 不要把一切"结果为空"归因到输入太大——先排除服务端已知问题
   - Perplexity 的这个退化模式跟 Gemini 的间歇性 503/连接断开是同一类问题
     （服务端不稳定），但表现不同：Perplexity 是静默返回空结果，Gemini 是
     直接报错，前者更容易被误读为"一切正常、只是没搜到东西"

9. **`verify_competitors()` 会把拼错一个字母的域名当成独立条目核实通过——
   CHECK 0 拦不住这类拼写错误，人工确认必须真正逐条核对。**

   实测发现（2026-07-17，人工逐条复核时抓到）：同一家公司的域名被拼错一个
   字母后，当成了独立竞品条目并通过核实——例如 `drelseys.com` → `drelsenys.com`、
   `okocat.com` → `okokat.com`。CHECK 0（域名是否真实存在）在这类场景下**没能
   可靠拦住拼写错误**：拼错的域名可能恰好也"存在"（抢注、停放页、typosquatting
   域名都会解析成功），"域名存在"不等于"域名正确"。

   具体含义：
   - 人工确认这一步必须**真正逐条核对**每一个域名的拼写，不能扫一眼列表就
     笼统输入 ok——这跟原则 #5（必须逐条读原文，不能看汇总表）是同一根源
   - "CHECK 0 通过"只证明域名能解析/有响应，不证明它就是那家公司的域名
   - 同一批结果里出现两个高度相似的域名（编辑距离 1-2）时，优先怀疑是同一家
     公司被拼错拆成了两条，而不是真有两家名字相近的竞品

   **补充（母公司/子品牌域名，已知设计局限，不算错误）：** 母公司或产品线
   域名会被当成独立竞品处理——例如 `okocat.com` 实际跳转到母公司
   `healthy-pet.com`，但当前逻辑把它算作一个独立条目。CHECK 0.5 目前只识别
   "是不是客户自己的资产"，**没有识别"是不是第三方母公司的子品牌"**。这是
   当前设计的已知局限，不是 bug；如果未来要处理，需要给 CHECK 0.5 增加
   "跟随跳转/归属母公司"的判断，属于新功能而非修复。

### ⚠️ Step 2 业务研究：字段名三方不一致（已知既有 bug，待修）

Step 2（业务研究）的 `business_summary` 在三个位置使用了不同的字段名，
三者对不上：

| 位置 | 使用的字段名 |
|---|---|
| prompt（要求输出） | `business_summary.core_business_en` |
| 代码（读取） | `business_profile` |
| Gemini 实际返回 | `profile.one_liner`（外加 `products`、`target_customers`、`competitive_advantage` 等字段） |

Gemini 实际输出的 schema 跟 prompt 里定义的 schema 完全不匹配——prompt 要
一个扁平的 `core_business_en` 字符串，模型返回的是一个嵌套的 `profile` 对象
下面挂了一堆子字段。这是独立于本次 Step 4/5 迁移的既有问题，需要单独找时间
排查 prompt/代码/模型输出三者具体是怎么走岔的，不在这次改动范围内。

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

### ⚠️ 核心陷阱：Gemini 间歇性失败更可能是代理链路问题，不是 Google 服务器容量问题

**之前的结论下得太早。** 最初将 `gemini-3.5-flash` 的间歇性 503 归因为"模型容量问题"，
但后续排查发现了矛盾：

- 报错时间点跟 Google 官方论坛报告的"北美高峰时段"规律**对不上**
- 本项目访问 Google API 经过代理/VPN
- `Server disconnected`、`SSL UNEXPECTED_EOF_WHILE_READING` 这两类失败是**连接级**报错，
  不是应用层 503，更符合代理链路对耗时较长请求（如挂了搜索的 3.5-flash）不稳定的特征

当前结论（修正后）：这些间歇性失败**更可能是代理链路不稳定**，而不是 Google 服务器
本身的问题。但这个结论同样不是最终的——如果后续排除了代理因素（比如换到直连环境
测试）仍然复现，才可以把矛头重新指向 Google 服务端。

**实际影响**：`_RETRYABLE_SIGNALS` 已经扩充，涵盖了 `Server disconnected` 和
`SSL UNEXPECTED_EOF_WHILE_READING` 这类连接级报错。之前这类失败**大概率完全没有
进入过重试流程**，被当作不可重试的致命错误直接抛出了。扩充后重试机制能正确捕获
这些信号并自动重试，这比纠结"根因到底是代理还是 Google"更重要。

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

- 固定使用 `plugins: [{id: "web", engine: "native"}]`，默认 `max_uses=4`（防跑飞；典型题 0–2 碰不到）
- `search_verified` 判断依据：annotations 中是否存在 `url_citation` 类型条目
- 不做 `force_search` 三态。不要把默认 max_uses 设成 1（会砍对比题）

> 这条是 2026-07-13 两轮验证（v1 路径二全挂 + v2 确认 plugins 唯一通路）的结论，
> 写 `claude.py` 时对照检查，不要照搬 `chatgpt.py` 的 tools/tool_choice 模式。

---

## Grok（xAI，直连）

**当前使用模型**：`grok-4.6` + `reasoning.effort`（Fast=`low`，Expert=`high`）。不传 effort 时官方默认 `high`，模拟免费 Fast 必须显式传 `low`。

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

---

## Gemini 已从直连 Google SDK 迁移到经 OpenRouter 调用

**迁移日期**：2026-07-15。当前模型 `google/gemini-3.5-flash`，适配器从
`google.genai` SDK 直连改为 OpenRouter REST API（路径一 plugins native 机制，
与 Claude、ChatGPT 一致）。

**迁移原因**：

1. **直连走个人 key 公共低优先级资源池，高峰时段频繁 503。** 旧 key 和新 key
   在同一个 `gemini-3.5-flash` 模型上，5 次连续测试旧 key 2/5 成功 + 1 次超时，
   新 key 5/5 全过但后续时段 0/5 全 503。波动幅度远大于 OpenRouter 企业级通道。

2. **OpenRouter 走企业级优先级通道，稳定性明显更高。** 迁移后同一测试 5 次跑
   `google/gemini-3.5-flash`，4/5 成功（1 次 504 网关超时），cost 在
   $0.05–$0.09/次。

3. **重试乘法效应解除。** 直连时 Google SDK 内部自带 tenacity 重试层，与
   `scan.py` 外层重试叠加，形成"SDK 重试 × scan.py 重试"的乘法效应，实际请求
   次数远超预期，加重 Google 端压力。OpenRouter 路径没有 SDK 内置重试，只剩
   `scan.py` 一层重试，请求数可控。

**同步改动**：`scan.py` 的 `_RETRYABLE_SIGNALS` 已补充 `"504"`，OpenRouter 网关
超时可被重试接住（本次测试中已实际触发过一次 504）。
