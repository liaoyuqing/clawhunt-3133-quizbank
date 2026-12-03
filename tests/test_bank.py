# -*- coding: utf-8 -*-
"""题库结构与口径的单元测试。

运行：
    python -m pytest -q
"""

from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import generate as gen  # noqa: E402

EXPECTED_TYPES = {"单选": 12, "多选": 8, "判断": 5, "情景": 10}
RATE_RE = re.compile(gen.RATE_PATTERN)


@pytest.fixture(scope="module")
def source() -> dict:
    return gen.load_source()


@pytest.fixture(scope="module")
def bank(source: dict) -> dict:
    return gen.build_bank(source)


@pytest.fixture(scope="module")
def questions(bank: dict) -> list[dict]:
    return bank["questions"]


def test_total_and_type_distribution(bank: dict) -> None:
    assert bank["meta"]["total"] == 35
    assert len(bank["questions"]) == 35
    counter = Counter(question["type"] for question in bank["questions"])
    assert dict(counter) == EXPECTED_TYPES
    assert bank["meta"]["by_type"] == EXPECTED_TYPES


def test_every_knowledge_point_has_at_least_three(questions: list[dict]) -> None:
    counter = Counter(question["knowledge_point"] for question in questions)
    assert len(counter) == 7
    for name, count in counter.items():
        assert count >= 3, f"{name} 只有 {count} 题"


def test_attendance_rate_questions_recompute(source: dict) -> None:
    audit = gen.attendance_audit(source)
    assert len(audit) >= 3
    for item in audit:
        attended = int(item["attended"])
        registered = int(item["registered"])
        ratio = Decimal(attended) / Decimal(registered)
        percent = (ratio * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        assert item["percent_text"] == f"{percent}%"


def test_attendance_rate_rounding_helper() -> None:
    assert gen.attendance_rate(160, 138)["percent_text"] == "86.3%"
    assert gen.attendance_rate(90, 63)["percent_text"] == "70.0%"
    assert gen.attendance_rate(75, 61)["percent_text"] == "81.3%"
    assert gen.attendance_rate(16, 1)["percent_text"] == "6.3%"
    with pytest.raises(gen.BankError):
        gen.attendance_rate(10, 11)


def test_rate_question_explanation_matches_option(questions: list[dict]) -> None:
    for question in questions:
        match = RATE_RE.search(question["explanation"])
        if not match:
            continue
        percent_text = f"{match.group(4)}%"
        index = gen.LETTERS.index(question["answer"])
        assert question["options"][index].endswith(percent_text)


def test_csv_and_json_share_same_source() -> None:
    payload = json.loads(gen.JSON_PATH.read_text(encoding="utf-8"))
    with gen.CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len(payload["questions"]) == 35
    for row, question in zip(rows, payload["questions"]):
        assert row["question_id"] == question["question_id"]
        assert row["answer"] == question["answer"]
        assert row["stem"] == question["stem"]
        assert row["options"] == " | ".join(question["options"])
        assert row["explanation"] == question["explanation"]
        assert row["knowledge_point"] == question["knowledge_point"]
        assert row["difficulty"] == question["difficulty"]
        assert row["type"] == question["type"]


def test_every_explanation_is_written(questions: list[dict]) -> None:
    for question in questions:
        assert question["explanation"].strip()
        assert len(question["explanation"].strip()) >= 20


def test_answers_stay_inside_options(questions: list[dict]) -> None:
    for question in questions:
        letters = [option.split(".", 1)[0] for option in question["options"]]
        assert list(question["answer"]) == sorted(question["answer"])
        for letter in question["answer"]:
            assert letter in letters


def test_artifacts_equal_fresh_render(source: dict) -> None:
    bank = gen.build_bank(source)
    assert gen.render_json(bank) == gen.JSON_PATH.read_text(encoding="utf-8")
    assert gen.render_csv(bank) == gen.CSV_PATH.read_text(encoding="utf-8-sig")
    assert gen.render_coverage(bank, source) == gen.COVERAGE_PATH.read_text(encoding="utf-8")


def test_scenario_stems_marked_fictional(questions: list[dict]) -> None:
    scenarios = [question for question in questions if question["type"] == "情景"]
    assert len(scenarios) == 10
    for question in scenarios:
        assert "（虚构）" in question["stem"]


def test_no_real_company_name(questions: list[dict]) -> None:
    words = [
        line.strip()
        for line in (REPO_ROOT / "sources" / "real_org_blacklist.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert len(words) >= 20
    blob = json.dumps(questions, ensure_ascii=False)
    hits = [word for word in words if word in blob]
    assert not hits, f"题库命中真实企业名：{hits}"


def test_verify_script_exits_zero() -> None:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "verify.py")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=180,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "SUMMARY passed=" in completed.stdout
    assert "failed=0" in completed.stdout
