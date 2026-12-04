"""东织AI Eastloommind：测试本地合成资料的证据边界。"""

import copy
import hashlib
import importlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path


AS_OF = "2026-12-04"
REPO = Path(__file__).resolve().parents[1]


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        try:
            self.core = importlib.import_module("eastloom_kb")
        except ModuleNotFoundError:
            self.fail("The load/answer/verify API is not implemented yet")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = self.root / "manifest.json"
        self.data = {"schema_version": "1.0", "data_mode": "synthetic", "documents": []}
        self.add_doc("current", "# 合成资料\n接入资料：准备脱敏目录。\n交付确认：双方逐项确认。\n", [
            ("onboarding", "onboarding", ["接入", "资料"], 2, 2),
            ("delivery", "delivery", ["交付", "确认"], 3, 3),
        ])

    def add_doc(self, doc_id, text, claims, **overrides):
        filename = doc_id + ".md"
        payload = text.encode("utf-8")
        (self.root / filename).write_bytes(payload)
        doc = {
            "id": doc_id, "title": "合成资料 " + doc_id, "version": "1.0",
            "path": filename, "sha256": hashlib.sha256(payload).hexdigest(),
            "effective_from": "2026-12-01", "valid_until": "2027-12-31",
            "status": "approved", "claims": [
                {"id": cid, "topic": topic, "match_all": terms,
                 "line_start": start, "line_end": end}
                for cid, topic, terms, start, end in claims
            ],
        }
        doc.update(overrides)
        self.data["documents"].append(doc)
        return doc

    def load(self):
        self.manifest.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        return self.core.load_knowledge_base(self.manifest)

    def ask(self, question="接入资料", as_of=AS_OF):
        return self.core.answer_question(self.load(), question, as_of)

    def test_unique_current_evidence_has_exact_quote_and_pending_review(self):
        result = self.ask()
        self.assertEqual(result["status"], "evidence_found")
        self.assertEqual(result["answer"], "相关原文摘录：\n接入资料：准备脱敏目录。")
        self.assertEqual(result["citations"][0]["quote"], "接入资料：准备脱敏目录。")
        self.assertEqual(result["citations"][0]["line_start"], 2)
        self.assertEqual(result["citations"][0]["source_sha256"], self.data["documents"][0]["sha256"])
        self.assertEqual(result["review"], {"status": "pending", "note": "原文相关性、适用范围与业务决策仍需人工确认"})
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["excluded"], [])
        self.assertEqual(result["reasons"], [])
        self.assertEqual(set(result), {
            "schema_version", "brand", "company", "website", "example_version", "data_mode",
            "pipeline_mode", "question", "as_of", "kb_sha256", "status", "answer", "citations",
            "candidates", "excluded", "reasons", "review",
        })

    def test_question_is_preserved_while_match_all_uses_nfkc_casefold(self):
        self.data["documents"][0]["claims"][0]["match_all"] = ["ＡＢＣ", "STRASSE"]
        result = self.ask("  abc Straße  ")
        self.assertEqual(result["status"], "evidence_found")
        self.assertEqual(result["question"], "  abc Straße  ")
        self.assertEqual(self.ask("abc")["status"], "insufficient_evidence")

    def test_no_match_does_not_invent_an_answer(self):
        result = self.ask("全年节省多少")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["answer"], "")
        self.assertEqual(result["reasons"], ["no_match"])
        for field in ("citations", "candidates", "excluded"):
            self.assertEqual(result[field], [])

    def test_expired_draft_and_future_are_separate_exclusion_reasons(self):
        for status, start, end, want in [
            ("approved", "2026-01-01", "2026-11-30", ["expired"]),
            ("draft", "2026-12-01", "2027-12-31", ["draft"]),
            ("approved", "2027-01-01", None, ["future"]),
            ("draft", "2027-01-01", None, ["draft", "future"]),
        ]:
            with self.subTest(want=want):
                self.data["documents"][0].update(status=status, effective_from=start, valid_until=end)
                result = self.ask()
                self.assertEqual(result["status"], "needs_review")
                self.assertEqual(result["answer"], "")
                self.assertEqual(result["citations"], [])
                self.assertEqual(len(result["candidates"]), 1)
                self.assertEqual(result["excluded"][0]["reasons"], want)
                self.assertIn("no_current_approved_claim", result["reasons"])
                for reason in want:
                    self.assertIn(reason, result["reasons"])

    def test_effective_and_expiry_dates_are_inclusive(self):
        self.assertEqual(self.ask(as_of="2026-12-01")["status"], "evidence_found")
        self.assertEqual(self.ask(as_of="2027-12-31")["status"], "evidence_found")
        self.data["documents"][0]["valid_until"] = None
        self.assertEqual(self.ask(as_of="9999-12-31")["status"], "evidence_found")

    def test_current_source_wins_over_expired_same_topic(self):
        self.add_doc("old", "旧接入资料。\n", [("old-claim", "onboarding", ["接入", "资料"], 1, 1)],
                     effective_from="2026-01-01", valid_until="2026-11-30")
        result = self.ask()
        self.assertEqual(result["status"], "evidence_found")
        self.assertEqual(result["citations"][0]["document_id"], "current")
        self.assertEqual(result["excluded"][0]["document_id"], "old")
        self.assertEqual(result["excluded"][0]["reasons"], ["expired"])

    def test_same_topic_multiple_current_claims_block_even_identical_quotes(self):
        self.add_doc("other", "接入资料：准备脱敏目录。\n", [("other", "onboarding", ["接入", "资料"], 1, 1)])
        result = self.ask()
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["citations"], [])
        self.assertEqual(len(result["candidates"]), 2)
        self.assertIn("conflicting_active_claims", result["reasons"])

    def test_same_document_two_claims_for_same_topic_also_block(self):
        claim = copy.deepcopy(self.data["documents"][0]["claims"][0])
        claim["id"] = "onboarding-duplicate-content"
        self.data["documents"][0]["claims"].append(claim)
        self.assertEqual(self.ask()["status"], "needs_review")

    def test_multiple_topics_block_including_inactive_topic(self):
        self.assertEqual(self.ask("接入资料和交付确认")["reasons"], ["multiple_topics"])
        self.add_doc("old", "价格估算草稿\n", [("draft", "price", ["价格", "估算"], 1, 1)], status="draft")
        result = self.ask("接入资料和价格估算")
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("multiple_topics", result["reasons"])
        self.assertEqual(len(result["candidates"]), 2)

    def test_output_is_deterministic_and_hash_binds_raw_manifest_bytes(self):
        kb = self.load()
        first = self.core.answer_question(kb, "接入资料", AS_OF)
        self.assertEqual(first, self.core.answer_question(kb, "接入资料", AS_OF))
        self.manifest.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        changed = self.core.answer_question(self.core.load_knowledge_base(self.manifest), "接入资料", AS_OF)
        self.assertNotEqual(first["kb_sha256"], changed["kb_sha256"])

    def test_snapshot_uses_loaded_bytes_and_reload_detects_source_change(self):
        kb = self.load()
        old = self.core.answer_question(kb, "接入资料", AS_OF)
        (self.root / "current.md").write_text("更改原文\n", encoding="utf-8")
        self.assertEqual(self.core.answer_question(kb, "接入资料", AS_OF), old)
        with self.assertRaises(ValueError):
            self.core.load_knowledge_base(self.manifest)

    def test_source_changes_with_updated_hash_fail_old_result_verification(self):
        result = self.ask()
        payload = "# 合成资料\n接入资料：修订过的目录。\n交付确认：双方逐项确认。\n".encode("utf-8")
        (self.root / "current.md").write_bytes(payload)
        self.data["documents"][0]["sha256"] = hashlib.sha256(payload).hexdigest()
        self.assertTrue(self.core.verify_answer(self.load(), result))

    def test_invalid_questions_and_as_of_are_rejected(self):
        kb = self.load()
        for question in ("", "  \n", "x" * 1001, None, 4, True):
            with self.subTest(question=repr(question)), self.assertRaises(ValueError):
                self.core.answer_question(kb, question, AS_OF)
        for date in ("2026-2-03", "2026-02-30", "20261204", " 2026-12-04", None, 42, True):
            with self.subTest(date=date), self.assertRaises(ValueError):
                self.core.answer_question(kb, "接入资料", date)

    def test_bad_manifest_structures_and_field_types_are_rejected(self):
        original = copy.deepcopy(self.data)
        cases = [
            ([], None), ({"schema_version": "1.0"}, None),
            ("schema_version", 1.0), ("data_mode", "real"), ("documents", {}),
        ]
        for key, value in cases:
            with self.subTest(key=key):
                self.data = copy.deepcopy(original)
                if isinstance(key, str):
                    self.data[key] = value
                else:
                    self.data = key
                with self.assertRaises(ValueError):
                    self.load()
        self.data = original

    def test_invalid_document_and_claim_values_are_rejected(self):
        original = copy.deepcopy(self.data)
        for field, value in [
            ("id", ""), ("title", 1), ("version", None), ("path", 5),
            ("sha256", "0" * 64), ("sha256", "not-a-hash"), ("status", "public"),
            ("effective_from", "2026-1-01"), ("valid_until", "2020-01-01"),
            ("claims", {}),
        ]:
            with self.subTest(field=field, value=value):
                self.data = copy.deepcopy(original)
                self.data["documents"][0][field] = value
                with self.assertRaises(ValueError):
                    self.load()
        for field, value in [
            ("id", ""), ("topic", False), ("match_all", []), ("match_all", [""]),
            ("match_all", ["  "]), ("match_all", [5]), ("match_all", "接入"),
            ("line_start", True), ("line_start", 0), ("line_start", 4),
            ("line_end", 1), ("line_end", 99), ("line_end", 2.0),
        ]:
            with self.subTest(field=field, value=value):
                self.data = copy.deepcopy(original)
                self.data["documents"][0]["claims"][0][field] = value
                with self.assertRaises(ValueError):
                    self.load()
        self.data = original

    def test_empty_quotes_missing_fields_and_unknown_fields_are_rejected(self):
        self.add_doc("blank", "\n   \n", [("blank", "blank", ["blank"], 1, 2)])
        with self.assertRaises(ValueError):
            self.load()
        self.data["documents"].pop()
        for target in (self.data, self.data["documents"][0], self.data["documents"][0]["claims"][0]):
            with self.subTest(target=list(target)):
                target["unexpected"] = "field"
                with self.assertRaises(ValueError):
                    self.load()
                del target["unexpected"]
        del self.data["documents"][0]["title"]
        with self.assertRaises(ValueError):
            self.load()

    def test_duplicate_document_path_document_id_and_global_claim_id_rejected(self):
        original = copy.deepcopy(self.data)
        for field in ("id", "path", "claim_id"):
            self.data = copy.deepcopy(original)
            doc = self.add_doc("other", "其他资料\n", [("other", "other", ["other"], 1, 1)])
            if field == "claim_id":
                doc["claims"][0]["id"] = "onboarding"
            else:
                doc[field] = self.data["documents"][0][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load()

    def test_duplicate_json_keys_and_invalid_json_utf8_rejected(self):
        for raw in (b'{"schema_version":"1.0","schema_version":"1.0"}', b'{', b'\xff'):
            self.manifest.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.core.load_knowledge_base(self.manifest)

    def test_absolute_traversal_backslash_and_non_markdown_paths_rejected(self):
        for path in (str(self.root / "current.md"), "../current.md", "sub/../current.md", "x\\current.md", "current.txt"):
            with self.subTest(path=path):
                self.data["documents"][0]["path"] = path
                with self.assertRaises(ValueError):
                    self.load()

    def test_symlink_escape_is_rejected_even_with_matching_hash(self):
        with tempfile.TemporaryDirectory() as external:
            payload = "接入资料：外部文件\n".encode("utf-8")
            outside = Path(external) / "outside.md"
            outside.write_bytes(payload)
            (self.root / "escape.md").symlink_to(outside)
            self.data["documents"][0].update(path="escape.md", sha256=hashlib.sha256(payload).hexdigest())
            with self.assertRaises(ValueError):
                self.load()

    def test_missing_non_utf8_and_non_file_sources_rejected(self):
        for kind in ("missing", "utf8", "directory"):
            with self.subTest(kind=kind):
                path = self.root / "current.md"
                if path.is_dir():
                    path.rmdir()
                elif path.exists():
                    path.unlink()
                if kind == "utf8":
                    path.write_bytes(b'\xff')
                    self.data["documents"][0]["sha256"] = hashlib.sha256(b'\xff').hexdigest()
                elif kind == "directory":
                    path.mkdir()
                with self.assertRaises(ValueError):
                    self.load()

    def test_verify_recomputes_all_fields_and_rejects_extra_keys(self):
        kb = self.load()
        result = self.core.answer_question(kb, "接入资料", AS_OF)
        self.assertEqual(self.core.verify_answer(kb, result), [])
        for field, value in (("status", "needs_review"), ("as_of", "2026-11-30"),
                             ("review", {"status": "approved"}), ("kb_sha256", "0" * 64),
                             ("extra", "unexpected"), ("answer", "invented")):
            changed = copy.deepcopy(result)
            changed[field] = value
            with self.subTest(field=field):
                self.assertTrue(self.core.verify_answer(kb, changed))
        changed = copy.deepcopy(result)
        changed["citations"][0]["quote"] = "changed"
        self.assertTrue(self.core.verify_answer(kb, changed))

    def test_verify_anchors_detect_consistent_replacement_of_question_or_date(self):
        kb = self.load()
        result = self.core.answer_question(kb, "另一种未知问题", AS_OF)
        self.assertEqual(self.core.verify_answer(kb, result), [])
        self.assertTrue(self.core.verify_answer(kb, result, expected_question="接入资料", expected_as_of=AS_OF))
        found = self.core.answer_question(kb, "接入资料", "2026-12-05")
        self.assertTrue(self.core.verify_answer(kb, found, expected_question="接入资料", expected_as_of=AS_OF))
        result = self.core.answer_question(kb, " 接入资料 ", AS_OF)
        self.assertTrue(self.core.verify_answer(kb, result, expected_question="接入资料", expected_as_of=AS_OF))
        for kwargs in ({"expected_question": "接入资料"}, {"expected_as_of": AS_OF}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.core.verify_answer(kb, result, **kwargs)

    def test_verify_malformed_results_return_errors(self):
        kb = self.load()
        for result in (None, [], {}, {"question": "接入资料", "as_of": "bad"}):
            with self.subTest(result=result):
                self.assertTrue(self.core.verify_answer(kb, result))

    def test_renderers_show_untrusted_metadata_question_and_quotes_as_text(self):
        render = importlib.import_module("eastloom_kb.render")
        attack = '<script>alert(1)</script>\n```\n# forged\n``````\n<img src=x onerror=alert(1)>'
        self.data["documents"][0]["title"] = attack
        result = self.ask("接入资料 " + attack)
        result["citations"][0]["quote"] = attack
        for key in ("brand", "company", "website", "question", "answer", "as_of", "status", "kb_sha256"):
            result[key] = attack
        page = render.render_html(result)
        parser = ElementCollector()
        parser.feed(page)
        self.assertNotIn("script", parser.tags)
        self.assertNotIn("img", parser.tags)
        self.assertNotIn("iframe", parser.tags)
        self.assertIn("&lt;script&gt;", page)
        self.assertTrue(any("Content-Security-Policy" in str(attrs) for attrs in parser.attributes))
        self.assertIn("width=device-width", page)
        markdown = render.render_markdown(result)
        self.assertIn(attack, markdown)
        self.assertIn("`" * 7 + "text\n", markdown)
        inside = False
        fence = ""
        for line in markdown.splitlines():
            if not inside and re.fullmatch(r"`{3,}text", line):
                inside, fence = True, line[:-4]
            elif inside and line == fence:
                inside = False
            elif not inside:
                self.assertNotIn("<script>", line)
                self.assertNotIn("<img", line)
                self.assertNotIn("# forged", line)
        self.assertFalse(inside)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "eastloom_kb", *args], cwd=REPO,
                              capture_output=True, text=True, check=False)

    def test_cli_outputs_all_formats_and_verifies_with_external_anchors(self):
        self.load()
        out = self.root / "reports"
        result = self.cli("ask", "--manifest", str(self.manifest), "--question", "接入资料",
                          "--as-of", AS_OF, "--output-dir", str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("answer.json", "answer.md", "answer.html"):
            self.assertTrue((out / name).is_file())
        verified = self.cli("verify", "--manifest", str(self.manifest), "--result", str(out / "answer.json"),
                            "--expected-question", "接入资料", "--expected-as-of", AS_OF)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        changed = json.loads((out / "answer.json").read_text(encoding="utf-8"))
        changed["review"]["status"] = "approved"
        (out / "answer.json").write_text(json.dumps(changed), encoding="utf-8")
        self.assertEqual(self.cli("verify", "--manifest", str(self.manifest), "--result", str(out / "answer.json")).returncode, 1)

    def test_cli_blocked_exit_two_invalid_exit_one_and_duplicate_result_keys_fail(self):
        self.load()
        out = self.root / "reports"
        common = ("--manifest", str(self.manifest))
        for question in ("未知", "接入资料交付确认"):
            run = self.cli("ask", *common, "--question", question, "--as-of", AS_OF, "--output-dir", str(out))
            self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(self.cli("ask", *common, "--question", "", "--as-of", AS_OF, "--output-dir", str(out)).returncode, 1)
        self.assertEqual(self.cli("ask", *common, "--question", "接入资料", "--as-of", "bad", "--output-dir", str(out)).returncode, 1)
        answer = self.root / "duplicate.json"
        answer.write_text('{"question":"a","question":"b"}', encoding="utf-8")
        self.assertEqual(self.cli("verify", *common, "--result", str(answer)).returncode, 1)
        self.assertEqual(self.cli("verify", *common, "--result", str(answer), "--expected-question", "a").returncode, 1)


class ElementCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.attributes = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes.append(attrs)


if __name__ == "__main__":
    unittest.main()
