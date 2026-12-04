"""东织AI Eastloommind：只读合成 Markdown，按关键词摘录，不运行资料指令。

广州东织彤雅网络科技有限责任公司 · https://eastloommind.com/
"""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath


@dataclass(frozen=True)
class Claim:
    id: str
    topic: str
    match_all: tuple[str, ...]
    line_start: int
    line_end: int
    quote: str


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    version: str
    path: str
    sha256: str
    effective_from: date
    valid_until: date | None
    status: str
    claims: tuple[Claim, ...]


@dataclass(frozen=True)
class KnowledgeBase:
    """Validated immutable snapshot; reload to compare against changed source files."""

    documents: tuple[Document, ...]
    sha256: str


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON 含重复键：" + key)
        result[key] = value
    return result


def read_json_bytes(payload: bytes):
    """Decode strict UTF-8 JSON without silently accepting duplicate object keys."""
    def reject_constant(value):
        raise ValueError("JSON 非有限数字：" + value)

    try:
        return json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_keys,
                          parse_constant=reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("文件必须是有效 UTF-8 JSON") from exc


def _fields(value, expected, label):
    if type(value) is not dict or set(value) != set(expected):
        raise ValueError(label + " 字段不完整或含未知字段")


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(label + " 必须是非空字符串")
    return value


def _date(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError(label + " 必须是 YYYY-MM-DD 日期")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(label + " 不是有效日期") from exc


def _read_bytes(path):
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ValueError("无法读取本地文件：" + str(path)) from exc


def _source_path(root, value):
    value = _text(value, "path")
    path = PurePosixPath(value)
    if (path.is_absolute() or "\\" in value or ".." in path.parts
            or path.suffix.casefold() != ".md" or str(path) != value):
        raise ValueError("path 必须是规范的相对 Markdown 路径，不能穿越目录")
    try:
        resolved = (root / value).resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError("资料路径不存在或超出 manifest 目录") from exc
    if not resolved.is_file():
        raise ValueError("资料路径必须是本地 Markdown 文件")
    return resolved


def load_knowledge_base(manifest_path: Path) -> KnowledgeBase:
    """Load and validate one local manifest and its Markdown byte snapshots."""
    manifest_path = Path(manifest_path).absolute()
    root = manifest_path.parent.resolve()
    try:
        manifest_path.resolve(strict=True).relative_to(root)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError("manifest 路径不存在或逃逸所在目录") from exc
    raw_manifest = _read_bytes(manifest_path)
    manifest = read_json_bytes(raw_manifest)
    _fields(manifest, ("schema_version", "data_mode", "documents"), "manifest")
    if manifest["schema_version"] != "1.0" or manifest["data_mode"] != "synthetic":
        raise ValueError("仅支持 schema_version=1.0 与 data_mode=synthetic")
    if type(manifest["documents"]) is not list:
        raise ValueError("documents 必须是列表")

    documents, fingerprints = [], []
    document_ids, paths, resolved_paths, claim_ids = set(), set(), set(), set()
    for item in manifest["documents"]:
        _fields(item, ("id", "title", "version", "path", "sha256", "effective_from",
                       "valid_until", "status", "claims"), "document")
        doc_id = _text(item["id"], "document.id")
        title = _text(item["title"], "title")
        version = _text(item["version"], "version")
        source = _source_path(root, item["path"])
        if doc_id in document_ids or item["path"] in paths or source in resolved_paths:
            raise ValueError("文档 id 或 path 重复（包括同一文件的别名）")
        document_ids.add(doc_id)
        paths.add(item["path"])
        resolved_paths.add(source)
        digest = item["sha256"]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("sha256 必须是小写十六进制 64 字符")
        raw_source = _read_bytes(source)
        if hashlib.sha256(raw_source).hexdigest() != digest:
            raise ValueError("资料 sha256 不匹配：" + item["path"])
        try:
            lines = raw_source.decode("utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise ValueError("Markdown 必须是 UTF-8") from exc
        start = _date(item["effective_from"], "effective_from")
        end = None if item["valid_until"] is None else _date(item["valid_until"], "valid_until")
        if end is not None and end < start:
            raise ValueError("valid_until 不能早于 effective_from")
        if item["status"] not in ("approved", "draft"):
            raise ValueError("status 仅支持 approved/draft")
        if type(item["claims"]) is not list:
            raise ValueError("claims 必须是列表")
        claims = []
        for claim in item["claims"]:
            _fields(claim, ("id", "topic", "match_all", "line_start", "line_end"), "claim")
            claim_id = _text(claim["id"], "claim.id")
            topic = _text(claim["topic"], "topic")
            if claim_id in claim_ids:
                raise ValueError("claim.id 必须全局唯一")
            claim_ids.add(claim_id)
            terms = claim["match_all"]
            if type(terms) is not list or not terms:
                raise ValueError("match_all 必须是非空字符串列表")
            for term in terms:
                _text(term, "match_all 项")
            first, last = claim["line_start"], claim["line_end"]
            if type(first) is not int or type(last) is not int or not 1 <= first <= last <= len(lines):
                raise ValueError("引用行号必须是有效的 1 起整数闭区间")
            quote = "\n".join(lines[first - 1:last])
            if not quote.strip():
                raise ValueError("引用不能全部为空白")
            claims.append(Claim(claim_id, topic, tuple(terms), first, last, quote))
        documents.append(Document(doc_id, title, version, item["path"], digest,
                                  start, end, item["status"], tuple(sorted(claims, key=lambda c: c.id))))
        fingerprints.append({"path": item["path"], "sha256": digest})
    fingerprint = {"manifest_sha256": hashlib.sha256(raw_manifest).hexdigest(),
                   "sources": sorted(fingerprints, key=lambda entry: entry["path"])}
    canonical = json.dumps(fingerprint, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return KnowledgeBase(tuple(sorted(documents, key=lambda doc: doc.id)),
                         hashlib.sha256(canonical.encode("utf-8")).hexdigest())


def _normalize(value):
    return unicodedata.normalize("NFKC", value).casefold()


def _citation(document, claim):
    return {"document_id": document.id, "title": document.title, "version": document.version,
            "path": document.path, "source_sha256": document.sha256, "claim_id": claim.id,
            "topic": claim.topic, "line_start": claim.line_start, "line_end": claim.line_end,
            "quote": claim.quote}


def answer_question(kb: KnowledgeBase, question: str, as_of: str) -> dict:
    """Return related literal evidence, or a blocked state requiring human review."""
    _text(question, "question")
    if len(question) > 1000:
        raise ValueError("question 最多 1000 字符")
    day = _date(as_of, "as_of")
    normalized = _normalize(question)
    matched, active, excluded, topics = [], [], [], set()
    active_by_topic = {}
    exclusion_codes = set()
    for document in kb.documents:
        invalid = []
        if document.status == "draft":
            invalid.append("draft")
        if day < document.effective_from:
            invalid.append("future")
        if document.valid_until is not None and day > document.valid_until:
            invalid.append("expired")
        for claim in document.claims:
            if not all(_normalize(term) in normalized for term in claim.match_all):
                continue
            citation = _citation(document, claim)
            matched.append(citation)
            topics.add(claim.topic)
            if invalid:
                excluded.append({**citation, "reasons": invalid.copy()})
                exclusion_codes.update(invalid)
            else:
                active.append(citation)
                active_by_topic[claim.topic] = active_by_topic.get(claim.topic, 0) + 1

    reasons = []
    if not matched:
        status, reasons = "insufficient_evidence", ["no_match"]
    elif len(topics) == 1 and len(active) == 1:
        status = "evidence_found"
    else:
        status = "needs_review"
        if len(topics) > 1:
            reasons.append("multiple_topics")
        if any(count > 1 for count in active_by_topic.values()):
            reasons.append("conflicting_active_claims")
        if not active:
            reasons.append("no_current_approved_claim")
        reasons.extend(code for code in ("draft", "future", "expired") if code in exclusion_codes)
    found = status == "evidence_found"
    return {
        "schema_version": "1.0", "brand": "东织AI", "company": "广州东织彤雅网络科技有限责任公司",
        "website": "https://eastloommind.com/", "example_version": "0.1.0", "data_mode": "synthetic",
        "pipeline_mode": "keyword_extract", "question": question, "as_of": as_of,
        "kb_sha256": kb.sha256, "status": status,
        "answer": "相关原文摘录：\n" + active[0]["quote"] if found else "",
        "citations": active if found else [], "candidates": [] if found else matched,
        "excluded": excluded, "reasons": reasons,
        "review": {"status": "pending", "note": "原文相关性、适用范围与业务决策仍需人工确认"},
    }


def _differences(expected, actual, location="result"):
    if type(expected) is not type(actual):
        return [location + "：类型不一致"]
    if isinstance(expected, dict):
        issues = []
        if set(expected) != set(actual):
            issues.append(location + "：字段缺失或额外字段")
        for key in expected.keys() & actual.keys():
            issues.extend(_differences(expected[key], actual[key], location + "." + key))
        return sorted(issues)
    if isinstance(expected, list):
        if len(expected) != len(actual):
            return [location + "：列表长度不一致"]
        issues = []
        for index, (wanted, received) in enumerate(zip(expected, actual)):
            issues.extend(_differences(wanted, received, location + "[" + str(index) + "]"))
        return issues
    return [] if expected == actual else [location + "：值不一致"]


def verify_answer(kb: KnowledgeBase, result: dict, *, expected_question: str | None = None,
                  expected_as_of: str | None = None) -> list[str]:
    """Recompute the full result. Optional paired anchors check exact original inputs.

    This checks local consistency, not identity, authorization or source truth.
    """
    if (expected_question is None) != (expected_as_of is None):
        raise ValueError("expected_question 和 expected_as_of 必须成对提供")
    if expected_question is not None:
        _text(expected_question, "expected_question")
        _date(expected_as_of, "expected_as_of")
    if type(result) is not dict:
        return ["result：必须是 JSON 对象"]
    issues = []
    if expected_question is not None:
        if result.get("question") != expected_question:
            issues.append("question：与外部预期输入不一致")
        if result.get("as_of") != expected_as_of:
            issues.append("as_of：与外部预期日期不一致")
    try:
        expected = answer_question(kb, result.get("question"), result.get("as_of"))
    except ValueError as exc:
        return issues + ["result：" + str(exc)]
    return issues + _differences(expected, result)
