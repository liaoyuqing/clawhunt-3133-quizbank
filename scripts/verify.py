#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把本单验收标准逐条变成可执行断言。

用法：
    python scripts/verify.py

每条断言打印一行 ACn PASS/FAIL，末尾输出 SUMMARY passed=N failed=M；
只要有一条 FAIL，退出码即为 1。
"""

from __future__ import annotations

import csv
import json
import platform
import re
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

import generate as gen  # noqa: E402

EXPECTED_TOTAL = 35
EXPECTED_BY_TYPE = {"单选": 12, "多选": 8, "判断": 5, "情景": 10}
MIN_PER_POINT = 3
MIN_RATE_QUESTIONS = 3
MIN_EXPLANATION_CHARS = 20
RATE_RE = re.compile(gen.RATE_PATTERN)
COMPANY_RE = re.compile(
    r"[甲乙丙丁戊己庚辛][\u4e00-\u9fa5]{0,3}(?:制造|材料|贸易|装备|科技|物流|电子|机械)"
)
IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
SCAN_SUFFIXES = {".md", ".py", ".json", ".csv", ".txt"}
SCAN_EXCLUDE = {"sources/real_org_blacklist.txt", "sources/forbidden_tokens.txt"}
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv"}

RECORDS: list[dict[str, Any]] = []
BANK: dict[str, Any] = {}
QUESTIONS: list[dict[str, Any]] = []
SOURCE: dict[str, Any] = {}


class CheckError(AssertionError):
    """断言失败。"""


def ensure(condition: object, message: str) -> None:
    if not condition:
        raise CheckError(message)


def run(ac: str, label: str, func: Callable[[], str | None]) -> None:
    try:
        detail = func()
    except CheckError as exc:
        RECORDS.append({"ac": ac, "label": label, "ok": False, "detail": str(exc)})
    except Exception as exc:  # noqa: BLE001 - 未预期异常同样按失败记录
        RECORDS.append(
            {"ac": ac, "label": label, "ok": False, "detail": f"{type(exc).__name__}: {exc}"}
        )
    else:
        RECORDS.append({"ac": ac, "label": label, "ok": True, "detail": "" if detail is None else str(detail)})


def read_csv_artifact() -> tuple[list[str], list[dict[str, str]]]:
    with gen.CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), [dict(row) for row in reader]


def scan_files() -> list[tuple[Path, str]]:
    targets: list[tuple[Path, str]] = []
    for path in sorted(REPO_ROOT.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SCAN_SUFFIXES:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        if relative in SCAN_EXCLUDE:
            continue
        targets.append((path, relative))
    return targets


def load_word_list(name: str) -> list[str]:
    path = REPO_ROOT / "sources" / name
    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
        item = line.strip()
        if item and not item.startswith("#"):
            words.append(item)
    return words


def question_map() -> dict[str, dict[str, Any]]:
    return {question["question_id"]: question for question in QUESTIONS}


# ---------------------------------------------------------------- AC1

def check_total() -> str:
    ensure(len(QUESTIONS) == EXPECTED_TOTAL, f"实际 {len(QUESTIONS)} 题")
    ensure(BANK["meta"]["total"] == EXPECTED_TOTAL, f"meta.total={BANK['meta']['total']}")
    return f"实际 {len(QUESTIONS)} 题，meta.total={BANK['meta']['total']}"


def check_types() -> str:
    counter = Counter(question["type"] for question in QUESTIONS)
    ensure(dict(counter) == EXPECTED_BY_TYPE, f"实际分布 {dict(counter)}")
    ensure(BANK["meta"]["by_type"] == EXPECTED_BY_TYPE, f"meta.by_type={BANK['meta']['by_type']}")
    return " / ".join(f"{name} {counter[name]}" for name in gen.TYPE_ORDER)


def check_ids() -> str:
    ids = [question["question_id"] for question in QUESTIONS]
    expected = [f"Q{index:03d}" for index in range(1, EXPECTED_TOTAL + 1)]
    ensure(ids == expected, f"编号不连续或乱序：{ids[:4]}…")
    ensure(len(set(ids)) == EXPECTED_TOTAL, "存在重复编号")
    return f"Q001–Q{EXPECTED_TOTAL:03d} 连续且唯一"


def check_unique_stems() -> str:
    stems = [question["stem"] for question in QUESTIONS]
    ensure(len(set(stems)) == len(stems), "存在重复题干")
    return f"{len(stems)} 条题干互不重复"


# ---------------------------------------------------------------- AC2

def check_rate_count() -> str:
    audit = gen.attendance_audit(SOURCE)
    ensure(len(audit) >= MIN_RATE_QUESTIONS, f"只有 {len(audit)} 道")
    listed = BANK["meta"]["attendance_rate_questions"]
    ensure(sorted(listed) == sorted(item["question_id"] for item in audit), "meta 清单与实际不一致")
    return f"{len(audit)} 道：" + "、".join(item["question_id"] for item in audit)


def check_rate_math() -> str:
    parts = []
    for item in gen.attendance_audit(SOURCE):
        qid = item["question_id"]
        question = question_map()[qid]
        match = RATE_RE.search(question["explanation"])
        ensure(match is not None, f"{qid} 解析缺少标准计算式")
        attended = int(match.group(1))
        registered = int(match.group(2))
        ensure(attended == int(item["attended"]), f"{qid} 到场数不一致")
        ensure(registered == int(item["registered"]), f"{qid} 报名成功数不一致")
        ratio = Decimal(attended) / Decimal(registered)
        expected_ratio = ratio.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        ensure(
            Decimal(match.group(3)) == expected_ratio,
            f"{qid} 比例文本 {match.group(3)}，重算 {expected_ratio}",
        )
        expected_percent = (ratio * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        ensure(
            Decimal(match.group(4)) == expected_percent,
            f"{qid} 百分数文本 {match.group(4)}%，重算 {expected_percent}%",
        )
        parts.append(f"{qid} {attended}÷{registered}={expected_percent}%")
    return "；".join(parts)


def check_rate_answer() -> str:
    parts = []
    for item in gen.attendance_audit(SOURCE):
        qid = item["question_id"]
        question = question_map()[qid]
        ensure(question["answer"] == item["answer"], f"{qid} 答案与计算位不一致")
        index = gen.LETTERS.index(question["answer"])
        expected_text = f"{question['answer']}. {item['percent_text']}"
        ensure(
            question["options"][index] == expected_text,
            f"{qid} 正确选项为 {question['options'][index]}，应为 {expected_text}",
        )
        others = [option for position, option in enumerate(question["options"]) if position != index]
        ensure(
            all(item["percent_text"] not in option for option in others),
            f"{qid} 其余选项也包含 {item['percent_text']}",
        )
        parts.append(f"{qid}={question['answer']}:{item['percent_text']}")
    return "；".join(parts)


# ---------------------------------------------------------------- AC3

def check_points() -> str:
    meta_points = BANK["meta"]["by_knowledge_point"]
    ensure(len(meta_points) == 7, f"知识点数量为 {len(meta_points)}")
    for name, count in meta_points.items():
        ensure(count >= MIN_PER_POINT, f"{name} 仅 {count} 题")
    counter = Counter(question["knowledge_point"] for question in QUESTIONS)
    ensure(dict(counter) == meta_points, "meta 与题目实际分布不一致")
    counts = [meta_points[name] for name in meta_points]
    return f"7 个知识点，题数 {min(counts)}–{max(counts)}，均不低于 {MIN_PER_POINT}"


def check_coverage_rows() -> str:
    ensure(gen.COVERAGE_PATH.is_file(), "覆盖表文件缺失")
    text = gen.COVERAGE_PATH.read_text(encoding="utf-8")
    meta_points = BANK["meta"]["by_knowledge_point"]
    for name, count in meta_points.items():
        pattern = re.compile(r"^\|\s*\d+\s*\|\s*" + re.escape(name) + r"\s*\|\s*(\d+)\s*\|", re.M)
        match = pattern.search(text)
        ensure(match is not None, f"覆盖表缺少知识点行：{name}")
        ensure(int(match.group(1)) == count, f"{name} 覆盖表记 {match.group(1)} 题，题库实际 {count} 题")
        line = text[match.start(): text.find("\n", match.start())]
        row_ids = re.findall(r"Q\d{3}", line)
        expected_ids = sorted(
            question["question_id"]
            for question in QUESTIONS
            if question["knowledge_point"] == name
        )
        ensure(sorted(row_ids) == expected_ids, f"{name} 覆盖表题号与题库不一致")
    return f"7 行题数与题号逐点一致（合计 {EXPECTED_TOTAL} 题）"


def check_coverage_difficulty() -> str:
    text = gen.COVERAGE_PATH.read_text(encoding="utf-8")
    by_difficulty = BANK["meta"]["by_difficulty"]
    expected = " / ".join(f"{name} {by_difficulty[name]}" for name in gen.DIFFICULTY_ORDER)
    ensure(f"- 难度分布：{expected}" in text, f"覆盖表难度分布不是 {expected}")
    ensure(f"- 题目总数：{EXPECTED_TOTAL}" in text, "覆盖表总题数不符")
    total_row = (
        f"| 合计 | {by_difficulty['基础']} | {by_difficulty['进阶']} "
        f"| {by_difficulty['挑战']} | {EXPECTED_TOTAL} |"
    )
    ensure(total_row in text, "覆盖表题型×难度合计行不符")
    return f"{expected}，合计 {EXPECTED_TOTAL}"


def check_rule_anchors() -> str:
    hits = gen.rule_anchor_hits(QUESTIONS)
    missing = [item["rule"] for item in hits if not item["questions"]]
    ensure(not missing, "以下口径未落题：" + "、".join(missing))
    for label in (
        "报名满额后开启候补",
        "有人取消按候补顺序递补并通知",
        "活动开始前 24 小时停止递补",
    ):
        item = next(entry for entry in hits if entry["rule"] == label)
        ensure(item["questions"], f"{label} 未落题")
    detail = "；".join(f"{item['rule']}→{','.join(item['questions'])}" for item in hits[:3])
    return f"{len(hits)} 条口径全部落题（{detail}…）"


# ---------------------------------------------------------------- AC4

def check_json_parses() -> str:
    with gen.JSON_PATH.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    ensure(payload["meta"]["total"] == EXPECTED_TOTAL, "meta.total 不符")
    ensure(len(payload["questions"]) == EXPECTED_TOTAL, "questions 数量不符")
    ensure(payload["meta"]["code"] == "S4-TRAIN-008", "meta.code 不符")
    return "json.load 成功，meta 与 questions 结构完整"


def check_explanations() -> str:
    lengths = []
    for question in QUESTIONS:
        text = question.get("explanation", "")
        ensure(isinstance(text, str) and text.strip(), f"{question['question_id']} 解析为空")
        ensure(
            len(text.strip()) >= MIN_EXPLANATION_CHARS,
            f"{question['question_id']} 解析仅 {len(text.strip())} 字",
        )
        lengths.append(len(text.strip()))
    return f"{len(lengths)} 题解析非空，最短 {min(lengths)} 字，最长 {max(lengths)} 字"


def check_fields() -> str:
    allowed_difficulty = set(gen.DIFFICULTY_ORDER)
    for question in QUESTIONS:
        qid = question["question_id"]
        for key in gen.CSV_COLUMNS:
            ensure(key in question, f"{qid} 缺少字段 {key}")
        ensure(re.match(r"^Q\d{3}$", qid) is not None, f"{qid} 编号格式不符")
        ensure(question["type"] in gen.TYPE_ORDER, f"{qid} 题型非法")
        ensure(question["difficulty"] in allowed_difficulty, f"{qid} 难度非法")
        prefix = [option.split(".", 1)[0] for option in question["options"]]
        ensure(prefix == list(gen.LETTERS[: len(prefix)]), f"{qid} 选项字母前缀不连续")
        expected_count = {"判断": 2, "单选": 4, "情景": 4}.get(question["type"], 4)
        ensure(len(question["options"]) == expected_count, f"{qid} 选项数量不符")
        ensure(list(question["answer"]) == sorted(question["answer"]), f"{qid} 答案未按字母升序")
        for letter in question["answer"]:
            ensure(letter in prefix, f"{qid} 答案字母 {letter} 不在选项中")
        if question["type"] == "多选":
            ensure(len(question["answer"]) >= 2, f"{qid} 多选答案少于 2 项")
        else:
            ensure(len(question["answer"]) == 1, f"{qid} 答案应为单个字母")
    return f"{len(QUESTIONS)} 题 8 字段齐全，答案字母合法"


def check_csv_matches_json() -> str:
    fieldnames, rows = read_csv_artifact()
    ensure(fieldnames == list(gen.CSV_COLUMNS), f"CSV 列顺序不符：{fieldnames}")
    ensure(len(rows) == len(QUESTIONS), f"CSV {len(rows)} 行，JSON {len(QUESTIONS)} 题")
    for row, question in zip(rows, QUESTIONS):
        qid = question["question_id"]
        ensure(row["question_id"] == qid, f"第 {rows.index(row) + 1} 行题号不符")
        ensure(row["type"] == question["type"], f"{qid} 题型不一致")
        ensure(row["stem"] == question["stem"], f"{qid} 题干不一致")
        ensure(row["options"] == " | ".join(question["options"]), f"{qid} 选项不一致")
        ensure(row["answer"] == question["answer"], f"{qid} 答案不一致")
        ensure(row["explanation"] == question["explanation"], f"{qid} 解析不一致")
        ensure(row["knowledge_point"] == question["knowledge_point"], f"{qid} 知识点不一致")
        ensure(row["difficulty"] == question["difficulty"], f"{qid} 难度不一致")
    return f"{len(rows)} 行 × {len(fieldnames)} 列逐字段一致"


def check_reproducible() -> str:
    bank = gen.build_bank(gen.load_source())
    ensure(gen.render_json(bank) == gen.JSON_PATH.read_text(encoding="utf-8"), "JSON 与重新渲染结果不一致")
    ensure(gen.render_csv(bank) == gen.CSV_PATH.read_text(encoding="utf-8-sig"), "CSV 与重新渲染结果不一致")
    ensure(
        gen.render_coverage(bank, gen.load_source()) == gen.COVERAGE_PATH.read_text(encoding="utf-8"),
        "覆盖表与重新渲染结果不一致",
    )
    return "三份产物重新渲染后逐字一致"


def check_scenarios_fictional() -> str:
    scenarios = [question for question in QUESTIONS if question["type"] == "情景"]
    ensure(len(scenarios) == 10, f"情景题 {len(scenarios)} 道")
    for question in scenarios:
        ensure("（虚构）" in question["stem"], f"{question['question_id']} 情景题干缺少虚构标识")
    for question in QUESTIONS:
        blob = " ".join([question["stem"], *question["options"], question["explanation"]])
        for match in COMPANY_RE.finditer(blob):
            tail = blob[match.end(): match.end() + 4]
            ensure(
                tail.startswith("（虚构）"),
                f"{question['question_id']} 企业名 {match.group(0)} 未标注（虚构）",
            )
    return "10 道情景题均含虚构标识，出现的企业名均带（虚构）"


def check_blacklist() -> str:
    words = load_word_list("real_org_blacklist.txt")
    ensure(len(words) >= 20, f"黑名单仅 {len(words)} 条")
    hits = []
    for path, relative in scan_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        for word in words:
            if word in text:
                hits.append(f"{relative} → {word}")
    ensure(not hits, "命中真实企业名：" + "；".join(hits[:5]))
    return f"{len(words)} 个真实企业名，扫描 {len(scan_files())} 个文件，0 命中"


def check_forbidden_tokens() -> str:
    tokens = load_word_list("forbidden_tokens.txt")
    ensure(tokens, "禁词清单为空")
    hits = []
    for path, relative in scan_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        lowered = text.lower()
        for token in tokens:
            if token.lower() in lowered:
                hits.append(f"{relative} → {token}")
        for match in IP_RE.finditer(text):
            hits.append(f"{relative} → {match.group(0)}")
    ensure(not hits, "命中禁词或地址：" + "；".join(hits[:5]))
    return f"{len(tokens)} 个禁词 + IPv4 正则，扫描 {len(scan_files())} 个文件，0 命中"


# ---------------------------------------------------------------- main

def main() -> int:
    global BANK, QUESTIONS, SOURCE

    print("== 会员空间平台 · 运营专员练习题库 验收断言 ==")
    print(f"Python {platform.python_version()} · 产物 data/questions.json、data/questions.csv、data/knowledge_coverage.md")
    print("")

    try:
        SOURCE = gen.load_source()
        with gen.JSON_PATH.open("r", encoding="utf-8") as handle:
            BANK = json.load(handle)
        QUESTIONS = BANK["questions"]
    except Exception as exc:  # noqa: BLE001
        print(f"AC1 FAIL 读取题库产物 | {type(exc).__name__}: {exc}")
        print(f"AC4 FAIL JSON 可被标准解析器解析 | {type(exc).__name__}: {exc}")
        print("SUMMARY passed=0 failed=2")
        return 1

    run("AC1", "题目总数为 35", check_total)
    run("AC1", "四类题型数量为 单选 12 / 多选 8 / 判断 5 / 情景 10", check_types)
    run("AC1", "题目编号 Q001–Q035 连续且唯一", check_ids)
    run("AC1", "题干互不重复", check_unique_stems)

    run("AC2", "到场率题不少于 3 道", check_rate_count)
    run("AC2", "到场率逐题独立重算一致（Decimal）", check_rate_math)
    run("AC2", "到场率题正确选项与重算结果一致", check_rate_answer)

    run("AC3", "7 个知识点每个至少 3 题", check_points)
    run("AC3", "知识点覆盖表逐点题数与题号一致", check_coverage_rows)
    run("AC3", "覆盖表含题型与难度分布且合计 35", check_coverage_difficulty)
    run("AC3", "关键口径全部落题（含候补三要素）", check_rule_anchors)

    run("AC4", "JSON 可被标准解析器解析", check_json_parses)
    run("AC4", "每题 explanation 非空且不少于 20 字", check_explanations)
    run("AC4", "每题 8 字段齐全、答案字母合法", check_fields)
    run("AC4", "CSV 与 JSON 同源一致（逐题逐字段）", check_csv_matches_json)
    run("AC4", "产物可由生成脚本复现（逐字一致）", check_reproducible)
    run("AC4", "情景题均为虚构活动与虚构企业", check_scenarios_fictional)
    run("AC4", "无真实企业名命中", check_blacklist)
    run("AC4", "无空壳词、密钥前缀与本地地址残留", check_forbidden_tokens)

    print("")
    for record in RECORDS:
        status = "PASS" if record["ok"] else "FAIL"
        line = f"{record['ac']} {status} {record['label']}"
        if record["detail"]:
            line += f" | {record['detail']}"
        print(line)

    per_ac: dict[str, list[int]] = {}
    for record in RECORDS:
        stats = per_ac.setdefault(str(record["ac"]), [0, 0])
        stats[0 if record["ok"] else 1] += 1
    summary_line = " · ".join(
        f"{ac} {stats[0]}/{stats[0] + stats[1]}" for ac, stats in per_ac.items()
    )
    print(f"AC 汇总：{summary_line}")

    passed = sum(1 for record in RECORDS if record["ok"])
    failed = len(RECORDS) - passed
    print(f"SUMMARY passed={passed} failed={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
