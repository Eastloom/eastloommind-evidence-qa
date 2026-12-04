# 数据契约与判定规则

版本：`1.0`；示例版本：`0.1.0`。所有JSON使用UTF-8；拒绝所有层级的重复键、`NaN`、`Infinity`，各schema对象拒绝缺失或未知字段。日期严格使用真实日历日期 `YYYY-MM-DD`。

## 输入清单

`manifest.json` 顶层为对象，字段为 `schema_version: "1.0"`、`data_mode: "synthetic"`、`documents` 列表。单份文档字段如下：

`documents` 和文档的 `claims` 允许空列表；空项不会产生候选证据。整个知识库没有可命中的claim时返回 `insufficient_evidence`，原因是 `no_match`。

| 字段 | 类型与约束 |
|---|---|
| `id` | 非空字符串，文档间唯一 |
| `title`、`version` | 非空字符串 |
| `path` | 相对 manifest 所在目录的本地 Markdown 路径；文件路径唯一 |
| `sha256` | 原始文件字节的 SHA-256，64位小写十六进制值，须与实际文件相同 |
| `effective_from` | 生效日期 |
| `valid_until` | 到期日期或 `null`；含到期当日，非空时不得早于生效日 |
| `status` | `approved` 或 `draft` |
| `claims` | claim 对象列表 |

每条 claim 的字段如下：

| 字段 | 类型与约束 |
|---|---|
| `id` | 非空字符串，在整个知识库中唯一 |
| `topic` | 非空字符串，确定性判定使用的主题 |
| `match_all` | 非空字符串列表；规范化后每个词都须在问题中出现 |
| `line_start`、`line_end` | 正整数，从1起且包含两端；不得越界或倒置，引用内容不得全为空白 |

文档只能读取 manifest 目录内的本地 Markdown，后缀 `.md` 不区分大小写。拒绝绝对路径、任何 `..` 段、反斜杠以及 `./`、重复斜杠等非规范路径。目录内的符号链接可以读取，逃逸链接被拒绝；多个路径解析为同一文件也视为重复。manifest自身不能通过符号链接逃逸所在目录。不执行文档中的任何内容。

文件按 UTF-8 读取，哈希与引用均来自同次读取的原始字节；quote 用 `splitlines()` 后选定行以 `\n` 拼接，不进行摘要或改写。

## 问题与判断

问题须为字符串，去除首尾空白后须非空；原始字符串不超过1000字符，结果保留原值。匹配规范化仅用 Unicode NFKC 和 `casefold`，不分词、不扩同义词。每个 `match_all` 词都出现在规范化问题中，才命中该 claim；这不是语义检索或置信度评分。

`as_of` 显式输入，程序不读取系统当天日期。当前有效项须满足：`status=approved`、`effective_from <= as_of`，且 `valid_until` 为空或 `as_of <= valid_until`。

| 条件 | `status` | 输出方式 |
|---|---|---|
| 没有任何关键词命中 | `insufficient_evidence` | 空答案、空引用，提示补资料或换问法 |
| 所有命中涉及多个 topic | `needs_review` | 不自动综合，候选项供人工查看 |
| 单 topic，但没有当前有效项 | `needs_review` | 分别记录草稿、尚未生效、过期原因 |
| 单 topic，当前有效 claim 超过1条 | `needs_review` | 即使同文档或原文相同，也不自动选权威 |
| 单 topic，恰有1条当前有效 claim | `evidence_found` | 仅输出“相关原文摘录”与逐字quote |

同主题中仅有1条当前有效项时，可排除旧版、未来或草稿项；`excluded` 保留这些项及排除原因。有效项与过期项并存，不会仅因旧版存在而阻断。跨主题判定基于所有命中项，不能通过排除过期项绕过。

## 结果JSON

固定字段：`schema_version`、`brand`、`company`、`website`、`example_version`、`data_mode`、`pipeline_mode`、`question`、`as_of`、`kb_sha256`、`status`、`answer`、`citations`、`candidates`、`excluded`、`reasons`、`review`。

品牌为东织AI，主体为广州东织彤雅网络科技有限责任公司，官网为 `https://eastloommind.com/`。`data_mode="synthetic"`，`pipeline_mode="keyword_extract"`。`kb_sha256` 由原 manifest 字节哈希与按确定次序排列的源文件字节哈希组合生成，关联本次资料版本；不证明资料本身真实。

具体配方：先构造 `{"manifest_sha256": "…", "sources": [{"path": "…", "sha256": "…"}]}`，其中 `sources` 按 `path` 排序。使用 `json.dumps(..., ensure_ascii=False, sort_keys=True, separators=(",", ":"))` 序列化，再取其UTF-8字节的SHA-256。每个源路径取自manifest的 `path`，哈希取其原始文件字节。

每个引用对象包含 `document_id`、`title`、`version`、`path`、`source_sha256`、`claim_id`、`topic`、`line_start`、`line_end`、`quote`。`citations` 仅在唯一有效来源时包含该项；此时 `answer` 为 `相关原文摘录：\n` 加 quote，`candidates=[]`。阻断时 `answer=""`、`citations=[]`，`candidates` 列出全部命中项。`excluded` 中每项保留引用字段和 `reasons` 列表；顶层 `reasons` 记录判定原因。

未命中时原因仅为 `no_match`；找到唯一有效原文时顶层 `reasons=[]`。`needs_review` 按固定顺序收集适用的原因：`multiple_topics`、`conflicting_active_claims`、`no_current_approved_claim`、`draft`、`future`、`expired`，可并列。`excluded` 每项按 `draft`、`future`、`expired` 顺序保留自身排除原因，同一项可以有多个原因。引用数组按 `(document_id, claim_id)` 稳定排序。

每个结果都包含：

```json
{"review":{"status":"pending","note":"原文相关性、适用范围与业务决策仍需人工确认"}}
```

JSON是机器核对入口，Markdown和HTML是阅读入口。HTML对不可信内容转义，不含网络脚本；Markdown对问题、引用及其他不可信字段安全展示，并为原文使用足够长的围栏。

## 一致性校验与退出码

`verify` 使用当前知识库、结果记录的问题和日期重新运行判定，比较完整JSON结构；不只检查引用字符串。来源变化、引用、状态、日期或复核字段被不一致地修改，均应失败。

默认校验只能证明**内部一致性**。若要核对调用方原本的问题和日期，应成对提供 `--expected-question`、`--expected-as-of`；只提供一项属于输入错误。外部预期锚逐字核对结果的两个字段，但不提供身份认证、授权证明或防伪审计。

`ask`：找到候选证据退出 `0`，证据不足或需复核退出 `2`，输入或校验失败退出 `1`。`verify`：完全一致退出 `0`，输入错误或不一致退出 `1`。所有状态均需人工复核。
