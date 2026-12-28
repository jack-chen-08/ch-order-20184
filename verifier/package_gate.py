#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""20184 包闸自检：四件套 / 契约冻结 / rubric 闭包 / 文档 / 证据一致。

    python3 verifier/package_gate.py

末行固定: PACKAGE-SELFCHECK n/n PASS|FAIL
"""
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
ORDER = os.path.basename(PKG)
OTHER_ORDERS = ["12284", "12285", "12287", "12289", "12298", "20183", "20185", "20714"]


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main():
    res = []

    def add(name, ok, note=""):
        res.append((name, bool(ok), note))

    # P1 四件套目录
    need = ["01_requirement", "02_input", "03_reference", "starter", "verifier",
            "04_rubric", "05_license", "docs", "evidence"]
    add("P1_four_parts", all(os.path.isdir(os.path.join(PKG, d)) for d in need),
        ",".join(d for d in need if not os.path.isdir(os.path.join(PKG, d))) or "齐")

    # P2 任务书三件
    req = sorted(os.listdir(os.path.join(PKG, "01_requirement")))
    add("P2_requirement_docs",
        any("需求" in f for f in req) and any("AC" in f for f in req)
        and any("题目详情" in f for f in req), str(req))

    # P3 契约三处逐字节一致
    a = sha(os.path.join(PKG, "02_input", "docs", "接口契约.md"))
    b = sha(os.path.join(PKG, "03_reference", "docs", "接口契约.md"))
    c = sha(os.path.join(PKG, "starter", "docs", "接口契约.md"))
    add("P3_contract_identical", a == b == c, "sha=%s" % a[:12])

    # P4 基线哈希（契约 + 冒烟）与 oracle 冻结表一致
    base = json.loads(read(os.path.join(PKG, "verifier", "hidden", "baseline_hashes.json")))
    ok = True
    for rel, want in base.items():
        if rel.startswith("docs/"):
            got = sha(os.path.join(PKG, "starter", rel))
        else:
            got = sha(os.path.join(PKG, "starter", rel))
        ok = ok and got == want
    add("P4_baseline_hashes", ok, "%d 项" % len(base))

    # P5 依赖卫生：只允许 Django + psycopg
    reqs = [ln.strip() for ln in read(os.path.join(PKG, "03_reference", "requirements.txt")).splitlines() if ln.strip()]
    allowed = all(re.match(r"^(Django|psycopg)[=<>]=?[\d.]", r) for r in reqs)
    add("P5_deps_minimal", allowed and len(reqs) == 2, str(reqs))

    # P6 rubric ↔ oracle 闭包
    rub = json.loads(read(os.path.join(PKG, "04_rubric", "rubric.json")))
    oracle = read(os.path.join(PKG, "verifier", "oracle_cases.py"))
    missing = [c["method"] for c in rub["cases"] if ("def %s(" % c["method"]) not in oracle]
    ids = [c["id"] for c in rub["cases"]]
    add("P6_rubric_closure", not missing and len(ids) == 30, "缺 %s" % (missing or "无"))

    # P7 rubric 渲染一致
    r = subprocess.run([sys.executable, os.path.join(PKG, "04_rubric", "render_rubric.py"), "--check"],
                       capture_output=True, text=True)
    add("P7_rubric_rendered", r.returncode == 0, (r.stdout or "").strip()[:60])

    # P8 授权件
    lic = sorted(os.listdir(os.path.join(PKG, "05_license")))
    licdir = os.listdir(os.path.join(PKG, "05_license", "licenses"))
    add("P8_license", "LICENSE" in lic and "授权说明.md" in lic and len(licdir) >= 3,
        "%s + licenses/%d" % (lic, len(licdir)))

    # P9 文档齐
    docs_need = ["README.md", "ENVIRONMENT.md", "docs/RUN.md", "docs/SOURCES_AND_LICENSES.md",
                 "docs/BLOCKING_CRITERIA.md", "docs/MODEL_TRIAL.md", "docs/VERIFIER_REVIEW.md",
                 "docs/orders/20184.md", "task/TASK.md", "verifier/DESIGN.md",
                 "starter/README.md", "03_reference/README.md", "03_reference/CHANGES.md",
                 "evidence/INDEX.md", "04_rubric/RUBRIC.md"]
    miss = [p for p in docs_need if not os.path.exists(os.path.join(PKG, p))]
    add("P9_docs", not miss, "缺 %s" % (miss or "无"))

    # P10 参考解全绿
    ref = json.loads(read(os.path.join(PKG, "evidence", "reference.json")))
    add("P10_reference_green", ref.get("verdict") == "PASS" and ref.get("passed") == 30 and ref.get("failed") == 0,
        "n=%s passed=%s" % (ref.get("total"), ref.get("passed")))

    # P11 starter 只挂性能 7 条
    ini = json.loads(read(os.path.join(PKG, "evidence", "initial.json")))
    add("P11_starter_perf_only", ini.get("failed_ids") == ["P01", "P02", "P03", "P04", "P05", "P06", "P07"],
        "failed=%s" % ini.get("failed_ids"))

    # P12 等价实现全绿
    alt = json.loads(read(os.path.join(PKG, "evidence", "variant_alt.json")))
    add("P12_alt_green", alt.get("verdict") == "PASS" and alt.get("passed") == 30, "passed=%s" % alt.get("passed"))

    # P13 变异体 9/9 且失败集逐字相等
    ms = json.loads(read(os.path.join(PKG, "evidence", "mutants_summary.json")))
    bad = [m["name"] for m in ms.get("mutants", []) if sorted(m["failed_ids"]) != sorted(m["expect_fail_cases"])]
    add("P13_mutants_caught", ms.get("caught") == ms.get("total") == 9 and not bad, "caught=%s/%s bad=%s"
        % (ms.get("caught"), ms.get("total"), bad or "无"))

    # P14 无 TODO/FIXME 残留（参考解 + starter 代码）
    blob = ""
    for base_dir in ("03_reference", "starter"):
        for root, _, files in os.walk(os.path.join(PKG, base_dir)):
            for f in files:
                if f.endswith((".py", ".json", ".md", ".sh", ".txt")):
                    blob += read(os.path.join(root, f))
    add("P14_no_todo", not re.search(r"TODO|FIXME|XXX", blob), "")

    # P15 不夹带他单号
    hits = [o for o in OTHER_ORDERS if re.search(r"\b%s\b" % o, blob)]
    add("P15_no_other_orders", not hits, "命中 %s" % (hits or "无"))

    # P16 包内无 __pycache__ / .pyc / .bak
    junk = []
    for root, dirs, files in os.walk(PKG):
        if "__pycache__" in root:
            junk.append(root)
        for f in files:
            if f.endswith((".pyc", ".pyo", ".bak", ".orig")):
                junk.append(os.path.join(root, f))
    add("P16_no_junk", not junk, "命中 %d 项" % len(junk))

    # P17 证据文件齐
    ev_need = ["reference_run.txt", "reference.json", "initial_run.txt", "initial.json",
               "empty_run.txt", "variant_alt_run.txt", "variant_alt.json", "mutants_summary.json"]
    ev_need += ["mutant_%s.txt" % n for n in
                ["m01_n_plus_one_commission_list", "m02_n_plus_one_detail", "m03_summary_per_leader_loop",
                 "m04_leader_list_per_leader_count", "m05_stale_response_cache", "m06_negative_payable_clamped",
                 "m07_pagination_before_dates", "m08_refunded_not_filtered", "m09_negative_counted_as_payable"]]
    miss = [f for f in ev_need if not os.path.exists(os.path.join(PKG, "evidence", f))]
    add("P17_evidence_complete", not miss, "缺 %s" % (miss or "无"))

    # P18 证据末尾必须带固定结论串
    tails = {}
    for f in ("reference_run.txt", "initial_run.txt", "empty_run.txt", "variant_alt_run.txt"):
        txt = read(os.path.join(PKG, "evidence", f)).strip().splitlines()
        tails[f] = txt[-1] if txt else ""
    ok = all(v.startswith("RESULT: ") for v in tails.values())
    add("P18_evidence_result_line", ok, str(sorted(set(v.split()[1] for v in tails.values()))))

    npass = sum(1 for _, ok, _ in res if ok)
    for i, (name, ok, note) in enumerate(res, 1):
        print("%2d %-28s %s %s" % (i, name, "PASS" if ok else "FAIL", note))
    out = {"order": ORDER, "passed": npass, "total": len(res),
           "results": [{"name": n, "ok": ok, "note": note} for n, ok, note in res]}
    os.makedirs(os.path.join(PKG, "evidence"), exist_ok=True)
    with open(os.path.join(PKG, "evidence", "package_selfcheck.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("PACKAGE-SELFCHECK %d/%d %s" % (npass, len(res), "PASS" if npass == len(res) else "FAIL"))
    return 0 if npass == len(res) else 1


if __name__ == "__main__":
    sys.exit(main())
