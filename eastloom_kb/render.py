"""东织AI Eastloommind：以纯文本安全展示相关原文与人工复核状态。"""

import html
import re


STATUS_LABELS = {"evidence_found": "找到候选证据", "insufficient_evidence": "证据不足",
                 "needs_review": "存在阻断，需人工处理"}
REASON_LABELS = {"no_match": "没有关键词命中，请补充资料或调整问法",
                 "multiple_topics": "命中多个主题，不能自动综合",
                 "conflicting_active_claims": "同一主题存在多个当前有效依据",
                 "no_current_approved_claim": "没有当前有效且已批准的依据",
                 "draft": "资料仍为草稿", "future": "资料尚未生效", "expired": "资料已过期"}


def _blocks(result):
    """Fixed labels with untrusted values; renderers never interpret source Markdown."""
    yield "结果状态", STATUS_LABELS.get(result["status"], result["status"]) + "\n" + result["status"]
    yield "问题", result["question"]
    yield "核对日期", result["as_of"]
    yield "人工复核", result["review"]["status"] + "\n" + result["review"]["note"]
    yield "原文摘录", result["answer"] or "未输出有效摘录；请补充资料或人工处理匹配项。"
    if result["reasons"]:
        yield "处理原因", "\n".join(REASON_LABELS.get(code, code) + " [" + code + "]" for code in result["reasons"])
    for field, label in (("citations", "有效引用"), ("candidates", "待处理匹配项"), ("excluded", "排除项")):
        for index, citation in enumerate(result[field], 1):
            lines = ["文档：" + citation["document_id"], "标题：" + citation["title"],
                     "版本：" + citation["version"], "路径：" + citation["path"],
                     "文档 SHA256：" + citation["source_sha256"], "条目：" + citation["claim_id"],
                     "主题：" + citation["topic"],
                     "行号：" + str(citation["line_start"]) + "–" + str(citation["line_end"])]
            if "reasons" in citation:
                lines.append("排除原因：" + "、".join(REASON_LABELS.get(code, code) + " [" + code + "]" for code in citation["reasons"]))
            lines.extend(["逐字原文：", citation["quote"]])
            yield label + " " + str(index), "\n".join(lines)
    yield "资料快照 SHA256", result["kb_sha256"]
    yield "示例信息", "\n".join(str(result[key]) for key in (
        "brand", "company", "website", "example_version", "data_mode", "pipeline_mode", "schema_version"))


def _fenced(value):
    runs = re.findall(r"`+", value)
    fence = "`" * max(3, 1 + max((len(run) for run in runs), default=0))
    return fence + "text\n" + value + "\n" + fence


def render_markdown(result: dict) -> str:
    parts = ["# 东织AI · 知识资料证据摘录", "**待人工复核**",
             "Eastloommind · 合成资料示例。关键词相关性不能证明问题已被充分回答。"]
    for label, value in _blocks(result):
        parts.extend(["## " + label, _fenced(value)])
    return "\n\n".join(parts) + "\n"


def render_html(result: dict) -> str:
    sections = "\n".join("<section><h2>" + html.escape(label) + "</h2><pre>" +
                         html.escape(value, quote=True) + "</pre></section>" for label, value in _blocks(result))
    return """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>东织AI · 知识资料证据摘录</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#142238;font:16px/1.7 system-ui,sans-serif}
main{max-width:900px;margin:0 auto;padding:40px 24px}header{margin-bottom:28px}h1{font-size:30px;line-height:1.3;margin:0 0 14px}
h2{font-size:17px;margin:0 0 12px}p{margin:10px 0}.badge{display:inline-block;background:#fff0cf;color:#684600;border:1px solid #e4c67a;border-radius:6px;padding:3px 10px}
section{background:#fff;border:1px solid #d9e1ec;border-radius:10px;padding:20px;margin:14px 0}
pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal;margin:0}footer{color:#46556d;font-size:14px;margin-top:24px}
@media(max-width:480px){main{padding:24px 16px}h1{font-size:25px}section{padding:16px}}
</style></head><body><main><header><h1>东织AI · 知识资料证据摘录</h1>
<span class="badge">待人工复核</span><p>Eastloommind · 合成资料示例。关键词相关性不能证明问题已被充分回答。</p></header>
""" + sections + "\n<footer>仅检查本地一致性；原文相关性、适用范围与业务决策仍需人工确认。</footer></main></body></html>\n"
