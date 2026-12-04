"""东织AI Eastloommind：本地 ask / verify 命令。https://eastloommind.com/"""

import argparse
import json
import sys
from pathlib import Path

from .core import answer_question, load_knowledge_base, read_json_bytes, verify_answer
from .render import render_html, render_markdown


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    parser = Parser(description="东织AI · 离线合成资料原文摘录，所有结果待人工复核")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    ask = commands.add_parser("ask", help="按关键词查找相关原文")
    ask.add_argument("--manifest", type=Path, required=True)
    ask.add_argument("--question", required=True)
    ask.add_argument("--as-of", required=True)
    ask.add_argument("--output-dir", type=Path, required=True)
    verify = commands.add_parser("verify", help="重新计算完整结果，检查本地一致性")
    verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--result", type=Path, required=True)
    verify.add_argument("--expected-question")
    verify.add_argument("--expected-as-of")
    try:
        args = parser.parse_args(argv)
        kb = load_knowledge_base(args.manifest)
        if args.command == "ask":
            result = answer_question(kb, args.question, args.as_of)
            payloads = {"answer.json": json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                        "answer.md": render_markdown(result), "answer.html": render_html(result)}
            args.output_dir.mkdir(parents=True, exist_ok=True)
            for filename, text in payloads.items():
                (args.output_dir / filename).write_text(text, encoding="utf-8")
            print(result["status"] + " · 待人工复核 · " + str(args.output_dir))
            return 0 if result["status"] == "evidence_found" else 2
        result = read_json_bytes(args.result.read_bytes())
        issues = verify_answer(kb, result, expected_question=args.expected_question,
                               expected_as_of=args.expected_as_of)
        if issues:
            print("一致性校验失败：\n" + "\n".join(issues), file=sys.stderr)
            return 1
        print("本地一致性校验通过；待人工复核。")
        return 0
    except (ValueError, OSError) as exc:
        print("输入或校验错误：" + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
