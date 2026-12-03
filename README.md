# 会员空间平台 · 运营专员练习题库（S4-TRAIN-008）

35 道运营专员练习题 + 知识点覆盖表。题库由 Python 脚本从单一源文件生成 CSV 与 JSON 两种格式，
并附逐条验收断言与 pytest 用例，重新生成可得到逐字一致的产物。

题库覆盖七个知识点：三类活动与审批、名额与候补、闭门会报名审核、签到异常、复盘口径、会后商机、活动运营 Agent 边界。
所有活动与企业均为虚构（名称后带「（虚构）」标识），不含真实企业、人员、主机或客户信息。

## 交付物

| 文件 | 说明 |
| --- | --- |
| `data/questions.json` | 题库主文件：`meta` + `questions`，每题 8 个字段 |
| `data/questions.csv` | 同源生成的表格版（8 列，UTF-8 带 BOM，Excel / WPS 可直接打开） |
| `data/knowledge_coverage.md` | 知识点覆盖表：每点题数、题型与难度分布、题号、到场率重算清单、关键口径落题位置 |
| `sources/questions_source.json` | 唯一源数据：题干、选项、答案下标、解析；到场率题只写原始人数 |
| `scripts/generate.py` | 生成脚本（确定性，无随机数） |
| `scripts/verify.py` | 把 4 条验收标准落成 19 条断言，打印 `ACn PASS/FAIL` 与 `SUMMARY` |
| `tests/test_bank.py` | pytest 用例 12 项 |
| `docs/sop_baseline.md` | 虚构平台 SOP 口径，题库的判分依据 |
| `docs/checks/verify.log`、`docs/checks/pytest.log` | 最近一次真实运行输出 |

## 环境

- Python 3.11+，生成与校验只使用标准库，无第三方依赖。
- 单元测试需要 pytest 8+：`python -m pip install -r requirements-dev.txt`。

## 一条命令跑通

```powershell
python -m pytest -q
```

12 项用例全绿；其中 `test_verify_script_exits_zero` 会调用 `scripts/verify.py` 并要求退出码为 0。

也可以分开执行：

```powershell
python scripts/generate.py   # 重新生成三份产物（确定性输出）
python scripts/verify.py     # 逐条 AC 断言；有任何 FAIL 时退出码为 1
```

`verify.py` 会把三份产物重新渲染一遍并与磁盘文件比对，因此产物被手改过会立刻失败。

## 验收标准对照

| AC | 验收要求 | 判据命令 | 实测输出摘要 |
| --- | --- | --- | --- |
| AC1 | 总数 35，题型数量与本单一致 | `python scripts/verify.py` 的 AC1 行 | 实际 35 题；单选 12 / 多选 8 / 判断 5 / 情景 10；编号 Q001–Q035 连续唯一 |
| AC2 | 到场率题至少 3 道且口径正确 | 同上，AC2 行 | 3 道（Q009、Q031、Q032），独立重算 138÷160=86.3%、63÷90=70.0%、61÷75=81.3% |
| AC3 | 7 个知识点每点至少 3 题，覆盖表核对 | 同上，AC3 行 | 7 点各 4–6 题；覆盖表逐点题数与题号一致；候补三要素均已落题 |
| AC4 | JSON 可被标准解析器解析，每题 explanation 非空 | 同上，AC4 行 | `json.load` 成功；35 题解析 58–145 字；CSV 与 JSON 逐字段一致；真实企业名 0 命中 |

`verify.py` 的实际输出（19 条断言全 PASS）：

```text
AC 汇总：AC1 4/4 · AC2 3/3 · AC3 4/4 · AC4 8/8
SUMMARY passed=19 failed=0
```

## 数据格式

JSON 顶层为 `meta` + `questions`：

```json
{
  "meta": {
    "code": "S4-TRAIN-008",
    "total": 35,
    "by_type": {"单选": 12, "多选": 8, "判断": 5, "情景": 10},
    "by_difficulty": {"基础": 8, "进阶": 15, "挑战": 12},
    "by_knowledge_point": {"三类活动的区别与审批": 6},
    "attendance_rate_questions": ["Q009", "Q031", "Q032"]
  },
  "questions": [
    {
      "question_id": "Q001",
      "type": "单选",
      "stem": "题干",
      "options": ["A. 选项一", "B. 选项二", "C. 选项三", "D. 选项四"],
      "answer": "A",
      "explanation": "解析",
      "knowledge_point": "三类活动的区别与审批",
      "difficulty": "基础",
    }
  ]
}
```

- `answer` 为选项字母：单选、判断、情景题是一个字母；多选按字母升序拼接（如 `ABD`）。
- 判断题选项固定为 `A. 正确`、`B. 错误`。
- `difficulty` 取值为 `基础` / `进阶` / `挑战`。
- CSV 列顺序与 JSON 字段一致，`options` 用竖线连接；CSV 为 UTF-8 带 BOM。

## 目录结构

```text
.
├── README.md
├── requirements-dev.txt
├── .gitignore
├── data
│   ├── knowledge_coverage.md
│   ├── questions.csv
│   └── questions.json
├── docs
│   ├── checks
│   │   ├── pytest.log
│   │   └── verify.log
│   └── sop_baseline.md
├── scripts
│   ├── generate.py
│   └── verify.py
├── sources
│   ├── forbidden_tokens.txt
│   ├── questions_source.json
│   └── real_org_blacklist.txt
└── tests
    └── test_bank.py
```

## 口径与规则

- 到场率 = 到场数 ÷ 报名成功数，百分数保留一位小数（四舍五入，Decimal ROUND_HALF_UP）；分母不含候补未递补者，分子不含代签与重复签到。
- 满意度 = 5 分制问卷均值，保留一位小数，并注明有效样本数。
- 候补：报名满额后开启候补；有人取消时按候补顺序递补并通知；活动开始前 24 小时停止递补。
- 商机：只提取参会者主动表达的需求并记录来源；敏感需求走仅员工撮合。
- Agent：输出进复核队列，不得直接对外发送，不计算金额。
- 完整口径见 `docs/sop_baseline.md`。

## 已知限制

1. 题库依据 `docs/sop_baseline.md` 的虚构 SOP 编写；若平台调整审批层级或指标定义，需修改 `sources/questions_source.json` 后重跑生成脚本。
2. 不包含学员作答、判分与错题统计功能；交付范围是题库与覆盖表，不含练习系统。
3. 难度由出题人标注（基础 / 进阶 / 挑战），没有基于真实作答数据的校准。
4. 只校验收录口径（题量、知识点覆盖、到场率算术、CSV 与 JSON 一致），不评估题目的教学法效果。
5. 判断题与选择题的答案以选项字母表达；接入外部判分系统时需要按其约定转换。

## 虚构数据声明

活动名（秋季产业对接沙龙（虚构）、会员专享研学日（虚构）、智能制造闭门会（虚构）、会员专享开放日（虚构））
与参会企业（甲制造（虚构）、乙材料（虚构）、丙贸易（虚构）、丁装备（虚构））均为编写用例而虚构，与任何真实企业无关。
