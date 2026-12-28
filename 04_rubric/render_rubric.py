#!/usr/bin/env python3
"""把 04_rubric/rubric.json 渲染成 04_rubric/RUBRIC.md；--check 只校验不写盘。

用法:
  python3 04_rubric/render_rubric.py           # 生成 RUBRIC.md
  python3 04_rubric/render_rubric.py --check   # 校验 RUBRIC.md 与 json 一致（不一致退出码 2）
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
J = HERE / "rubric.json"
MD = HERE / "RUBRIC.md"


def render(rub: dict) -> str:
    L = []
    L.append(f"# RUBRIC · {rub['task_id']} {rub['title']}")
    L.append("")
    L.append(f"总分 **{rub['total_points']}**；参考解 {rub['reference_score']}、"
             f"初始 workspace {rub['starter_score']}、空提交 {rub['empty_score']}。")
    L.append("")
    L.append(f"> 初始分拆解：{rub['starter_breakdown']}")
    L.append("")
    L.append("## 1. 维度")
    L.append("")
    L.append("| 维度 | 分值 | 判法 |")
    L.append("|---|---:|---|")
    for d in rub["dimensions"]:
        L.append(f"| {d['name']}（`{d['id']}`） | {d['points']} | {d['rule']} |")
    L.append("")
    L.append("## 2. 分组")
    L.append("")
    L.append("| 组 | 说明 | 用例 |")
    L.append("|---|---|---|")
    by_group = {}
    for c in rub["cases"]:
        by_group.setdefault(c["group"], []).append(c["id"])
    for g, desc in rub["groups"].items():
        L.append(f"| {g} | {desc} | {', '.join(by_group.get(g, []))} |")
    L.append("")
    L.append("## 3. 逐条判据")
    L.append("")
    L.append("| 用例 | 测试方法 | 组 | 分 | 初始态 |")
    L.append("|---|---|---|---:|---|")
    for c in rub["cases"]:
        g = "绿" if c.get("baseline_green_on_starter") else "红"
        L.append(f"| {c['id']} | `{c['method']}` | {c['group']} | {c['points']} | {g} |")
    L.append("")
    L.append("## 4. 分档")
    L.append("")
    L.append("| 总分 ≥ | 档位 |")
    L.append("|---|---|")
    for b in rub["bands"]:
        L.append(f"| {b['min']} | {b['label']} |")
    L.append("")
    L.append("## 5. 计分方式")
    L.append("")
    L.append("- 30 条断言（`verifier/oracle_cases.py`）逐条独立 PASS/FAIL，无部分分：过则得该条满分，挂则 0 分。")
    L.append("- 合计 30 × 3 = 90 分与上表四个维度口径一致（契约 69 / 性能 21 = 90；")
    L.append("  回归 5 分与变更说明 5 分由 `verifier/test_package.py` 的冒烟与 `CHANGES.md` 检查给出）。")
    L.append("- 判分入口：`python3 verifier/run_verify.py --target <工程目录>`，末行 `RESULT: PASS|FAIL n/30`。")
    L.append("")
    return "\n".join(L)


def main() -> int:
    rub = json.loads(J.read_text(encoding="utf-8"))
    text = render(rub)
    if "--check" in sys.argv:
        if not MD.exists():
            print("RUBRIC: MISSING")
            return 2
        if MD.read_text(encoding="utf-8") != text:
            print("RUBRIC: STALE（RUBRIC.md 与 rubric.json 不一致，请重跑 render_rubric.py）")
            return 2
        print("RUBRIC: OK")
        return 0
    MD.write_text(text, encoding="utf-8")
    print(f"wrote {MD} ({len(text)} chars, {len(rub['cases'])} cases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
