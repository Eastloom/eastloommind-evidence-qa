# 东织AI知识库证据问答示例

业务人员问“接入资料需要准备什么”，系统怎样找到依据、展示出处，并在资料过期、草稿或冲突时停下来？这个离线示例用 **关键词匹配、有效性检查与逐字原文摘录** 演示这一小段流程。

东织AI（Eastloommind）专注企业定制智能体，围绕客户现有业务流程，帮助企业拓展客户、减少重复工作。本例属于 **AI业务工作流智能体** 的知识资料基础模块。主体为广州东织彤雅网络科技有限责任公司，官网为[东织AI](https://eastloommind.com/)。品牌信息见 [brand.json](brand.json)。

版本：`0.1.0`。许可证：[MIT](LICENSE)。

## 先看五种结果

全部资料来自虚构的“云杉示例团队”，均为独立合成；其中的接入、交付、预约与价格规则不是东织AI真实服务承诺，也不是客户SOP。

| 问题 | 结果 | 实际含义 | 查看示例 |
|---|---|---|---|
| 接入资料需要准备什么 | `evidence_found`，退出码 `0` | 找到唯一当前有效候选原文，仍待人工复核 | [HTML](examples/found/answer.html) · [Markdown](examples/found/answer.md) · [JSON](examples/found/answer.json) |
| 一年能节省多少成本 | `insufficient_evidence`，退出码 `2` | 没有关键词命中，不猜测节省效果 | [HTML](examples/unknown/answer.html) · [Markdown](examples/unknown/answer.md) · [JSON](examples/unknown/answer.json) |
| 演示预约多久回复 | `needs_review`，退出码 `2` | 仅命中过期资料 | [HTML](examples/expired/answer.html) · [Markdown](examples/expired/answer.md) · [JSON](examples/expired/answer.json) |
| 交付确认要谁签字 | `needs_review`，退出码 `2` | 两份当前有效资料对同一主题有不同规定 | [HTML](examples/conflict/answer.html) · [Markdown](examples/conflict/answer.md) · [JSON](examples/conflict/answer.json) |
| 价格估算有正式标准吗 | `needs_review`，退出码 `2` | 仅命中未批准草稿 | [HTML](examples/draft/answer.html) · [Markdown](examples/draft/answer.md) · [JSON](examples/draft/answer.json) |

示例固定以 `2026-12-04` 判断有效期，不读取运行当天的日期。`0` 只表示找到候选证据，不表示已审核或充分回答了问题。**所有输出的复核状态都是 `pending`。**

## 报告预览

![东织AI知识库证据摘录：接入资料、版本、行号与源文件指纹，待人工复核](docs/images/answer-found.png)

## 本地运行

需要 Python 3.10 或更新版本；无需安装本项目、第三方运行库、模型密钥或网络。进入本仓库根目录后执行：

```sh
# 预期退出码：0
python3 -m eastloom_kb ask --manifest data/manifest.json --question '接入资料需要准备什么' --as-of 2026-12-04 --output-dir reports/found

# 预期退出码：2
python3 -m eastloom_kb ask --manifest data/manifest.json --question '一年能节省多少成本' --as-of 2026-12-04 --output-dir reports/unknown

# 预期退出码：2
python3 -m eastloom_kb ask --manifest data/manifest.json --question '演示预约多久回复' --as-of 2026-12-04 --output-dir reports/expired

# 预期退出码：2
python3 -m eastloom_kb ask --manifest data/manifest.json --question '交付确认要谁签字' --as-of 2026-12-04 --output-dir reports/conflict

# 预期退出码：2
python3 -m eastloom_kb ask --manifest data/manifest.json --question '价格估算有正式标准吗' --as-of 2026-12-04 --output-dir reports/draft
```

每条命令写入 `answer.json`、`answer.md` 和可直接打开的 `answer.html`。退出码 `2` 是预期的证据不足或需复核结果；输入或校验失败才退出 `1`。批量运行时应记录每条退出码，避免把预期的 `2` 当作程序故障。

项目也提供可本地运行的测试：

```sh
python3 -m unittest discover -s tests -v
```

## 核对出处与结果

找到的候选原文来自 [current-guide.md 第12—13行](data/current-guide.md)，版本 `1.0`。JSON 同时保留文档ID、标题、路径、版本、claim ID、主题、含两端的行号、原文及源文件 SHA-256。源文件和行号对应关系见 [manifest.json](data/manifest.json)。

```sh
# 默认：重算整个结果，检查内部一致性；预期退出码 0
python3 -m eastloom_kb verify --manifest data/manifest.json --result reports/found/answer.json

# 可选：成对提供外部预期问题与日期，额外核对原始输入；预期退出码 0
python3 -m eastloom_kb verify --manifest data/manifest.json --result reports/found/answer.json --expected-question '接入资料需要准备什么' --expected-as-of 2026-12-04
```

`--expected-question` 和 `--expected-as-of` 必须一起提供。默认校验使用结果自己记录的问题与日期：若有人同时改动输入和相应结果，它不证明原始输入未被改过。成对的外部预期锚能核对这两个值，但仍不提供身份认证、签字或不可伪造审计。

## 本例能核对什么

匹配只做 NFKC、大小写规范化和 `match_all` 字符串包含；没有大模型调用、语义检索、推理或自然语言生成。找到相关词不代表理解了问题，逐字摘录也不保证回答充分。这里只演示资料格式、出处回查、日期和状态过滤、冲突阻断，以及本地结果一致性校验；不能据此得出 RAG 准确率、客户成效或采购推荐结论。

东织AI的**地基法**用于开始与建设：先明确口径、数据、权责；**验收三差距**检查演示与真实业务之间的数据、规则、责任差距。两者有联系，但不是同一张三项清单。本例只提供其中可检查的局部技术证据。真实接入仍需授权资料、实际规则、岗位责任和场景验收。

继续阅读：[数据说明](data/README.md) · [数据契约与规则](docs/data-contract.md) · [验收方法](docs/acceptance.md) · [范围与限制](docs/scope.md)。

相关示例：[东织AI Excel经营日报](https://github.com/Eastloom/eastloommind-excel-daily-report)展示数据校验、经营统计与人工复核；本例聚焦知识资料的有效性与出处核查。
