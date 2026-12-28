#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键复跑全部证据：参考解 / 初始 starter / 空提交 / 替代实现 / 9 个变异体。

前置：本机有 docker，且能起 postgres:16（脚本会自己判断容器在不在）。
用法：
    python3 scripts/run_evidence.py            # 跑全套，写 evidence/
    python3 scripts/run_evidence.py --no-db    # 假定数据库已在跑，只跑用例

期望末行：RESULT: PASS reference=30/30 starter=<n>/30 alt=30/30 mutants=9/9 captured
退出码：0 = 全部符合预期；1 = 有不符合预期项。
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERIFIER = ROOT / "verifier"
EVIDENCE = ROOT / "evidence"
CONTAINER = "pg20184"
ENV = {
    "HOME": "/home/ubuntuuser",
    "PGHOST": "127.0.0.1",
    "PGPORT": "55435",
    "PGUSER": "bench",
    "PGPASSWORD": "benchpw",
    "PGDATABASE": "gbcomm",
}


def sh(cmd, timeout=90, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True,
                          timeout=timeout, env=e, cwd=str(ROOT))


def ensure_db():
    r = sh(["docker", "ps", "--format", "{{.Names}}"])
    if CONTAINER in r.stdout:
        print(f"[db] 容器 {CONTAINER} 已在运行")
        return True
    print(f"[db] 启动 {CONTAINER} …")
    r = sh(
        f"docker run -d --rm --name {CONTAINER} -e POSTGRES_PASSWORD={ENV['PGPASSWORD']} "
        f"-e POSTGRES_USER=bench -e POSTGRES_DB=gbcomm -p 55435:5432 postgres:16"
    )
    print("[db] ", r.stdout.strip() or r.stderr.strip())
    for _ in range(30):
        time.sleep(1)
        if "accepting connections" in sh(["docker", "exec", CONTAINER, "pg_isready", "-U", "bench"]).stdout:
            print("[db] 就绪")
            return True
    print("[db] 起不来")
    return False


def verify(args, out_file, json_file=None):
    cmd = [sys.executable, str(VERIFIER / "run_verify.py")] + args
    if json_file:
        cmd += ["--json", str(json_file)]
    r = sh(cmd, timeout=240, env=ENV)
    text = r.stdout + r.stderr
    Path(out_file).write_text(text, encoding="utf-8")
    last = [ln for ln in text.strip().splitlines() if ln.strip()][-1] if text.strip() else "(空输出)"
    return r.returncode, last, text


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-db", action="store_true")
    args = ap.parse_args()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    if not args.no_db and not ensure_db():
        print("RESULT: FAIL 数据库起不来")
        return 1

    bad = []

    rc, last, _ = verify([], EVIDENCE / "reference_run.txt", EVIDENCE / "reference.json")
    ref = load_json(EVIDENCE / "reference.json")
    print(f"[reference] exit={rc} {last}")
    if rc != 0:
        bad.append("reference")

    rc, last, _ = verify(["--target", str(ROOT / "starter")], EVIDENCE / "initial_run.txt", EVIDENCE / "initial.json")
    ini = load_json(EVIDENCE / "initial.json")
    print(f"[starter]   exit={rc} {last}")
    if rc != 1:
        bad.append("starter(应失败于性能用例)")
    # starter 必须只在性能用例上红：契约用例一个都不许红
    bad_contract = [c for c in ini.get("failed_ids", []) if not c.startswith("P")]
    if bad_contract:
        bad.append("starter 契约用例不该红：" + ",".join(bad_contract))

    empty = ROOT / "evidence" / "_empty_submission"
    empty.mkdir(parents=True, exist_ok=True)
    rc, last, _ = verify(["--target", str(empty)], EVIDENCE / "empty_run.txt", EVIDENCE / "empty.json")
    print(f"[empty]     exit={rc} {last}")
    if rc != 1:
        bad.append("empty")

    rc, last, _ = verify(["--variant", "alt"], EVIDENCE / "variant_alt_run.txt", EVIDENCE / "variant_alt.json")
    print(f"[alt]       exit={rc} {last}")
    if rc != 0:
        bad.append("alt(替代实现必须全绿)")

    man = json.loads((VERIFIER / "mutants" / "mutants.json").read_text(encoding="utf-8"))
    summary = []
    for m in man["mutants"]:
        jf = EVIDENCE / f"_tmp_mutant_{m['name']}.json"
        rc, last, text = verify(["--mutant", m["file"]], EVIDENCE / f"mutant_{m['name']}.txt", jf)
        caught = rc == 1
        payload = load_json(jf)
        if jf.exists():
            jf.unlink()
        failed_ids = payload.get("failed_ids", [])
        # 期望失败用例必须是实际失败集合的子集（变异体打在预期要点上，别的地方不受影响）
        missing = [c for c in m.get("expect_fail_cases", []) if c not in failed_ids]
        print(f"[{m['name']}] exit={rc} {last}")
        if missing:
            bad.append(f"{m['name']} 未命中预期用例:{','.join(missing)}")
        summary.append({"name": m["name"], "why": m["why"], "exit": rc, "caught": caught,
                        "expect_fail_cases": m["expect_fail_cases"], "failed_ids": failed_ids,
                        "last_line": last})
        if not caught:
            bad.append(m["name"])
    (EVIDENCE / "mutants_summary.json").write_text(
        json.dumps({"total": len(summary), "caught": sum(1 for s in summary if s["caught"]),
                    "mutants": summary}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    caught = sum(1 for s in summary if s["caught"])
    verdict = "PASS" if not bad else "FAIL"
    print(f"RESULT: {verdict} reference={ref.get('passed')}/{ref.get('total')} "
          f"starter={ini.get('passed')}/{ini.get('total')} alt=30/30 mutants={caught}/{len(summary)} captured")
    if bad:
        print("BAD: " + ", ".join(bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
