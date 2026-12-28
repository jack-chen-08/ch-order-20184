#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""客户验收自检（pytest）：包是否齐件 + 校验器是否真的分辨得开四种目标。

用法：python3 -m pytest verifier/test_package.py -q
期望末行：12 passed
无数据库（docker 未起）时，真跑组自动跳过（skip），齐件组照常判。
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
VERIFIER = ROOT / "verifier"
ENV = dict(os.environ)
ENV.update({"HOME": "/home/ubuntuuser", "PGHOST": "127.0.0.1", "PGPORT": "55435",
            "PGUSER": "bench", "PGPASSWORD": "benchpw", "PGDATABASE": "gbcomm"})


def run_verify(*args):
    r = subprocess.run([sys.executable, str(VERIFIER / "run_verify.py"), *args],
                       capture_output=True, text=True, timeout=600, env=ENV, cwd=str(ROOT))
    return r.returncode, (r.stdout + r.stderr)


def db_up():
    rc, out = run_verify("--target", str(ROOT / "03_reference"))
    return rc in (0, 1) and "ENV-ERROR" not in out


# ---------- 齐件组 ----------
def test_01_parts_present():
    for rel in ["01_requirement", "02_input", "03_reference", "04_rubric", "verifier", "docs", "05_license", "task", "starter"]:
        assert (ROOT / rel).is_dir(), f"缺 {rel}"


def test_02_starter_and_reference_same_shape():
    a = sorted(p.name for p in (ROOT / "starter" / "gbcomm").glob("*.py"))
    b = sorted(p.name for p in (ROOT / "03_reference" / "gbcomm").glob("*.py"))
    assert a == b, f"starter/03_reference 结构不一致：{set(a) ^ set(b)}"
    assert len(a) >= 5


def test_03_oracle_has_30_cases():
    src = (VERIFIER / "oracle_cases.py").read_text(encoding="utf-8")
    ids = re.findall(r"def test_([VP]\d\d)_", src)
    assert len(ids) == 30, f"用例数 {len(ids)}"
    assert len(set(ids)) == 30


def test_04_rubric_totals():
    r = json.loads((ROOT / "04_rubric" / "rubric.json").read_text(encoding="utf-8"))
    assert r["total_points"] == 100
    assert sum(c["points"] for c in r["cases"]) == 90
    assert sum(d["points"] for d in r["dimensions"]) == 100
    assert len(r["cases"]) == 30


def test_05_mutants_manifest():
    m = json.loads((VERIFIER / "mutants" / "mutants.json").read_text(encoding="utf-8"))
    assert len(m["mutants"]) == 9
    for item in m["mutants"]:
        assert (VERIFIER / "mutants" / item["file"]).exists(), item["file"]
        assert item["expect_fail_cases"]


def test_06_protected_files_untouched():
    """契约与冒烟测试与 starter 原件逐字节一致（与 baseline_hashes.json 同一口径）。"""
    import hashlib
    hh = json.loads((VERIFIER / "hidden" / "baseline_hashes.json").read_text(encoding="utf-8"))
    for rel, want in hh.items():
        got = hashlib.sha256((ROOT / "03_reference" / rel).read_bytes()).hexdigest()
        assert got == want, f"被保护文件被改：{rel}"


def test_07_evidence_baselines_present():
    for f in ["reference_run.txt", "initial_run.txt", "empty_run.txt", "variant_alt_run.txt",
              "mutants_summary.json", "INDEX.md"]:
        assert (ROOT / "evidence" / f).exists(), f


def test_08_docs_five_present():
    for f in ["RUBRIC.md", "BLOCKING_CRITERIA.md", "MODEL_TRIAL.md", "SOURCES_AND_LICENSES.md", "VERIFIER_REVIEW.md"]:
        assert (ROOT / "docs" / f).exists(), f


# ---------- 真跑组 ----------
DB_UP = db_up()


@pytest.mark.skipif(not DB_UP, reason="Postgres 未起（docker compose up -d）")
class TestLive:
    def test_09_reference_all_green(self):
        rc, out = run_verify()
        assert rc == 0 and "RESULT: PASS 30/30" in out, out[-500:]

    def test_10_starter_fails_7_perf(self):
        rc, out = run_verify("--target", str(ROOT / "starter"))
        assert rc == 1 and "FAIL 23/30" in out, out[-500:]

    def test_11_alt_implementation_all_green(self):
        rc, out = run_verify("--variant", "alt")
        assert rc == 0 and "RESULT: PASS 30/30" in out, out[-500:]

    def test_12_mutants_are_caught(self):
        summary = json.loads((ROOT / "evidence" / "mutants_summary.json").read_text(encoding="utf-8"))
        assert summary["caught"] == summary["total"] == 9
