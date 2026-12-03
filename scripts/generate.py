#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「会员空间平台 · 运营专员练习题」的题库产物。

输入：sources/questions_source.json
输出：data/questions.json、data/questions.csv、data/knowledge_coverage.md

设计要点：
1. 全程不使用随机数，同一输入必得同一输出（可文本级复现）；
2. 到场率题的选项与解析由同一个 Decimal 计算函数生成，避免手算误差；
3. 题型、难度、知识点统计只从题目本身计算，不读取外部汇总数据。
"""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = REPO_ROOT / "sources" / "questions_source.json"
DATA_DIR = REPO_ROOT / "data"
JSON_PATH = DATA_DIR / "questions.json"
CSV_PATH = DATA_DIR / "questions.csv"
COVERAGE_PATH = DATA_DIR / "knowledge_coverage.md"

TYPE_ORDER = ("单选", "多选", "判断", "情景")
DIFFICULTY_ORDER = ("基础", "进阶", "挑战")
LETTERS = "ABCDEF"
CSV_COLUMNS = (
    "question_id",
    "type",
    "stem",
    "options",
    "answer",
    "explanation",
    "knowledge_point",
    "difficulty",
)
FIXED_OPTION_COUNT = {"单选": 4, "情景": 4, "判断": 2}

# 到场率题解析中的固定句式，供 verify.py 反向重算：
#   到场率 = 到场 138 ÷ 报名成功 160 = 0.8625 → 86.3%
RATE_PATTERN = r"到场\s*(\d+)\s*÷\s*报名成功\s*(\d+)\s*=\s*([0-9.]+)\s*→\s*([0-9.]+)%"

# 规则锚点：每条口径至少要有落题，覆盖表第四节按此生成。
RULE_ANCHORS = (
    ("报名满额后开启候补", ("满额", "候补")),
    ("有人取消按候补顺序递补并通知", ("候补顺序", "递补", "通知")),
    ("活动开始前 24 小时停止递补", ("24 小时",)),
    ("到场率 = 到场数 ÷ 报名成功数", ("到场率", "报名成功")),
    ("满意度取 5 分制均值", ("5 分制", "均值")),
    ("只提取参会者主动表达的需求", ("主动表达",)),
    ("敏感需求走仅员工撮合", ("仅员工",)),
    ("Agent 输出进复核队列", ("复核队列",)),
    ("AI 不计算金额", ("不计算金额",)),
    ("AI 不得直接对外发送", ("对外发送",)),
)


class BankError(ValueError):
    """源数据不符合题库口径时抛出。"""


def load_source(path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path else SOURCE_PATH
    with target.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def attendance_rate(registered: int, attended: int) -> dict[str, str]:
    """按「到场率 = 到场数 ÷ 报名成功数」计算比例与百分数文本。"""
    if registered <= 0:
        raise BankError("报名成功数必须为正整数")
    if attended < 0 or attended > registered:
        raise BankError("到场数必须落在 0 与报名成功数之间")
    ratio = Decimal(attended) / Decimal(registered)
    ratio_text = format(
        ratio.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP).normalize(), "f"
    )
    percent = (ratio * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    percent_text = format(percent, "f") + "%"
    return {"ratio": ratio_text, "percent": format(percent, "f"), "percent_text": percent_text}


def _calc_question(calc: dict[str, Any], prompt_id: str) -> tuple[list[str], list[int], str]:
    registered = int(calc["registered"])
    attended = int(calc["attended"])
    rate = attendance_rate(registered, attended)
    distractors = [str(item).strip() for item in calc["distractors"]]
    correct_index = int(calc["correct_index"])
    options = list(distractors)
    options.insert(correct_index, rate["percent_text"])
    if len(options) != 4:
        raise BankError(f"{prompt_id} 的到场率题应有 4 个选项，实际 {len(options)}")
    if len(set(options)) != len(options):
        raise BankError(f"{prompt_id} 的选项文本重复：{options}")
    explanation = (
        f"到场率 = 到场 {attended} ÷ 报名成功 {registered}"
        f" = {rate['ratio']} → {rate['percent_text']}。"
        + str(calc["note"]).strip()
    )
    return options, [correct_index], explanation


def build_question(raw: dict[str, Any]) -> dict[str, Any]:
    qid = str(raw.get("question_id", "")).strip()
    if not qid:
        raise BankError("存在缺少 question_id 的题目")
    qtype = str(raw.get("type", "")).strip()
    if qtype not in TYPE_ORDER:
        raise BankError(f"{qid} 的题型非法：{qtype}")
    difficulty = str(raw.get("difficulty", "")).strip()
    if difficulty not in DIFFICULTY_ORDER:
        raise BankError(f"{qid} 的难度非法：{difficulty}")
    knowledge_point = str(raw.get("knowledge_point", "")).strip()
    if not knowledge_point:
        raise BankError(f"{qid} 缺少 knowledge_point")
    stem = str(raw.get("stem", "")).strip()
    if not stem:
        raise BankError(f"{qid} 缺少题干")

    if "calc" in raw:
        options, answer_indices, explanation = _calc_question(raw["calc"], qid)
    else:
        options = [str(item).strip() for item in raw["options"]]
        answer_indices = [int(index) for index in raw["answer_indices"]]
        explanation = str(raw.get("explanation", "")).strip()

    if not explanation:
        raise BankError(f"{qid} 缺少解析")
    expected = FIXED_OPTION_COUNT.get(qtype)
    if expected is not None and len(options) != expected:
        raise BankError(f"{qid}（{qtype}）应有 {expected} 个选项，实际 {len(options)}")
    if qtype == "多选":
        if not 4 <= len(options) <= 5:
            raise BankError(f"{qid}（多选）应有 4-5 个选项，实际 {len(options)}")
        if len(answer_indices) < 2:
            raise BankError(f"{qid}（多选）答案至少 2 项")
    elif len(answer_indices) != 1:
        raise BankError(f"{qid}（{qtype}）答案必须且只能 1 项")
    if len(set(answer_indices)) != len(answer_indices):
        raise BankError(f"{qid} 答案下标重复")
    if any(index < 0 or index >= len(options) for index in answer_indices):
        raise BankError(f"{qid} 答案下标越界")
    if len(set(options)) != len(options):
        raise BankError(f"{qid} 选项文本重复")
    if qtype == "判断" and options != ["正确", "错误"]:
        raise BankError(f"{qid}（判断）选项必须为「正确 / 错误」")

    return {
        "question_id": qid,
        "type": qtype,
        "stem": stem,
        "options": [f"{LETTERS[i]}. {text}" for i, text in enumerate(options)],
        "answer": "".join(LETTERS[i] for i in sorted(answer_indices)),
        "explanation": explanation,
        "knowledge_point": knowledge_point,
        "difficulty": difficulty,
    }


def build_bank(source: dict[str, Any] | None = None) -> dict[str, Any]:
    data = source if source is not None else load_source()
    bank_meta = data["bank"]
    knowledge_points = [str(item["name"]).strip() for item in data["knowledge_points"]]
    if len(knowledge_points) != len(set(knowledge_points)):
        raise BankError("知识点名称重复")

    questions = [build_question(raw) for raw in data["questions"]]
    seen_ids: set[str] = set()
    seen_stems: set[str] = set()
    for question in questions:
        qid = question["question_id"]
        if qid in seen_ids:
            raise BankError(f"question_id 重复：{qid}")
        if question["stem"] in seen_stems:
            raise BankError(f"题干重复：{qid}")
        if question["knowledge_point"] not in knowledge_points:
            raise BankError(f"{qid} 的知识点不在清单内：{question['knowledge_point']}")
        seen_ids.add(qid)
        seen_stems.add(question["stem"])

    type_counter = Counter(question["type"] for question in questions)
    difficulty_counter = Counter(question["difficulty"] for question in questions)
    point_counter = Counter(question["knowledge_point"] for question in questions)

    meta = {
        "code": str(bank_meta["code"]),
        "title": str(bank_meta["title"]),
        "audience": str(bank_meta["audience"]),
        "version": str(bank_meta["version"]),
        "total": len(questions),
        "by_type": {name: type_counter.get(name, 0) for name in TYPE_ORDER},
        "by_difficulty": {name: difficulty_counter.get(name, 0) for name in DIFFICULTY_ORDER},
        "by_knowledge_point": {name: point_counter.get(name, 0) for name in knowledge_points},
        "knowledge_points": [
            {"seq": index, "name": name, "count": point_counter.get(name, 0)}
            for index, name in enumerate(knowledge_points, 1)
        ],
        "attendance_rate_questions": [
            question["question_id"] for question in questions if "到场率 = 到场" in question["explanation"]
        ],
        "fields": list(CSV_COLUMNS),
        "generated_by": "scripts/generate.py",
    }
    return {"meta": meta, "questions": questions}


def attendance_audit(source: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """列出场率题的原始数字与计算结果，供覆盖表与校验脚本使用。"""
    data = source if source is not None else load_source()
    audit: list[dict[str, str]] = []
    for raw in data["questions"]:
        calc = raw.get("calc")
        if not calc:
            continue
        registered = int(calc["registered"])
        attended = int(calc["attended"])
        rate = attendance_rate(registered, attended)
        audit.append(
            {
                "question_id": str(raw["question_id"]),
                "type": str(raw["type"]),
                "registered": str(registered),
                "attended": str(attended),
                "ratio": rate["ratio"],
                "percent": rate["percent"],
                "percent_text": rate["percent_text"],
                "answer": LETTERS[int(calc["correct_index"])],
            }
        )
    return audit


def rule_anchor_hits(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按关键词找出每条口径的落题位置。"""
    hits: list[dict[str, Any]] = []
    for label, keywords in RULE_ANCHORS:
        matched = []
        for question in questions:
            haystack = question["stem"] + question["explanation"] + " ".join(question["options"])
            if all(keyword in haystack for keyword in keywords):
                matched.append(question["question_id"])
        hits.append({"rule": label, "questions": matched})
    return hits


def render_json(bank: dict[str, Any]) -> str:
    return json.dumps(bank, ensure_ascii=False, indent=2) + "\n"


def render_csv(bank: dict[str, Any]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(CSV_COLUMNS), lineterminator="\n")
    writer.writeheader()
    for question in bank["questions"]:
        row = dict(question)
        row["options"] = " | ".join(question["options"])
        writer.writerow(row)
    return buffer.getvalue()


def _counts(questions: list[dict[str, Any]], field: str, order: tuple[str, ...]) -> dict[str, int]:
    counter = Counter(question[field] for question in questions)
    return {name: counter.get(name, 0) for name in order}


def render_coverage(bank: dict[str, Any], source: dict[str, Any] | None = None) -> str:
    data = source if source is not None else load_source()
    meta = bank["meta"]
    questions = bank["questions"]
    names = [str(item["name"]).strip() for item in data["knowledge_points"]]
    audit = attendance_audit(data)
    anchors = rule_anchor_hits(questions)

    lines: list[str] = []
    lines.append("# 知识点覆盖表 · 运营专员练习题（S4-TRAIN-008）")
    lines.append("")
    lines.append(
        "> 本文件由 scripts/generate.py 依据 sources/questions_source.json 生成，"
        "请勿手工编辑；重新生成命令见 README。"
    )
    lines.append("")
    lines.append(f"- 题目总数：{meta['total']}")
    lines.append(
        "- 题型分布：" + " / ".join(f"{name} {meta['by_type'][name]}" for name in TYPE_ORDER)
    )
    lines.append(
        "- 难度分布：" + " / ".join(f"{name} {meta['by_difficulty'][name]}" for name in DIFFICULTY_ORDER)
    )
    lines.append(f"- 知识点数量：{len(names)}（每点题数下限 3）")
    lines.append("")

    lines.append("## 一、知识点覆盖（含题型与难度分布）")
    lines.append("")
    header = (
        "| # | 知识点 | 题数 | 单选 | 多选 | 判断 | 情景 "
        "| 基础 | 进阶 | 挑战 | 题目编号 |"
    )
    lines.append(header)
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for index, name in enumerate(names, 1):
        subset = [question for question in questions if question["knowledge_point"] == name]
        types = _counts(subset, "type", TYPE_ORDER)
        difficulties = _counts(subset, "difficulty", DIFFICULTY_ORDER)
        ids = ", ".join(question["question_id"] for question in subset)
        lines.append(
            f"| {index} | {name} | {len(subset)} "
            f"| {types['单选']} | {types['多选']} | {types['判断']} | {types['情景']} "
            f"| {difficulties['基础']} | {difficulties['进阶']} | {difficulties['挑战']} "
            f"| {ids} |"
        )
    lines.append("")

    lines.append("## 二、题型 × 难度")
    lines.append("")
    lines.append("| 题型 | 基础 | 进阶 | 挑战 | 合计 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for type_name in TYPE_ORDER:
        subset = [question for question in questions if question["type"] == type_name]
        difficulties = _counts(subset, "difficulty", DIFFICULTY_ORDER)
        lines.append(
            f"| {type_name} | {difficulties['基础']} | {difficulties['进阶']} "
            f"| {difficulties['挑战']} | {len(subset)} |"
        )
    lines.append(
        f"| 合计 | {meta['by_difficulty']['基础']} | {meta['by_difficulty']['进阶']} "
        f"| {meta['by_difficulty']['挑战']} | {meta['total']} |"
    )
    lines.append("")

    lines.append("## 三、到场率计算题（按「到场数 ÷ 报名成功数」重算）")
    lines.append("")
    lines.append("| 题目 | 题型 | 报名成功 | 到场 | 计算式 | 结果 | 正确答案 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for item in audit:
        lines.append(
            f"| {item['question_id']} | {item['type']} | {item['registered']} "
            f"| {item['attended']} | {item['attended']} ÷ {item['registered']} = {item['ratio']} "
            f"| {item['percent_text']} | {item['answer']} |"
        )
    lines.append("")

    lines.append("## 四、关键口径落题位置")
    lines.append("")
    lines.append("| 关键口径 | 命中题目 |")
    lines.append("| --- | --- |")
    for item in anchors:
        hit = ", ".join(item["questions"]) if item["questions"] else "未命中"
        lines.append(f"| {item['rule']} | {hit} |")
    lines.append("")
    return "\n".join(lines)


def write_artifacts(source: dict[str, Any] | None = None) -> list[Path]:
    data = source if source is not None else load_source()
    bank = build_bank(data)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(render_json(bank), encoding="utf-8", newline="\n")
    CSV_PATH.write_text(render_csv(bank), encoding="utf-8-sig", newline="")
    COVERAGE_PATH.write_text(render_coverage(bank, data), encoding="utf-8", newline="\n")
    return [JSON_PATH, CSV_PATH, COVERAGE_PATH]


def main() -> int:
    paths = write_artifacts()
    bank = build_bank()
    print("已生成题库产物：")
    for path in paths:
        print(f"  {path.relative_to(REPO_ROOT)}  {path.stat().st_size} 字节")
    by_type = " / ".join(f"{name} {bank['meta']['by_type'][name]}" for name in TYPE_ORDER)
    print(f"  题目总数 {bank['meta']['total']}：{by_type}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
