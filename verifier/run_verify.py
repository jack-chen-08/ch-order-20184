#!/usr/bin/env python3
"""独立校验入口：对任意一份 Django 工程跑 30 条用例（V01–V23 契约 + P01–P07 性能）（真 Postgres 测试库）。

用法：
  HOME=/home/ubuntuuser python3 run_verify.py                       # 跑 ../03_reference
  HOME=/home/ubuntuuser python3 run_verify.py --target ../starter
  HOME=/home/ubuntuuser python3 run_verify.py --variant alt         # 以参考解工程为底，换上 variant/alt/views.py
  HOME=/home/ubuntuuser python3 run_verify.py --json evidence/reference.json

末行结论串：RESULT: PASS 30/30  （或 RESULT: FAIL n/30，并列出失败用例号）
退出码：0 = 全绿；1 = 有用例失败；2 = 环境错误（连不上库等）。
"""
import argparse
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_TARGET = HERE.parent / "03_reference"


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--target", default=str(DEFAULT_TARGET), help="目标 Django 工程目录（含 manage.py）")
    p.add_argument("--variant", default=None, help="variant/<name>/views.py 覆盖到参考解工程上再跑")
    p.add_argument("--mutant", default=None, help="mutants/<文件>.py 覆盖到参考解工程上再跑")
    p.add_argument("--json", dest="json_out", default=None)
    p.add_argument("--quiet", action="store_true")
    return p.parse_args()


def prepare_target(args):
    """返回 (target_dir, 说明)。variant 模式下复制到临时目录并覆盖 views.py。"""
    target = Path(args.target).resolve()
    if not (target / "manage.py").exists():
        return None, f"target={target.name} (缺 manage.py，空提交)"
    if not args.variant and not args.mutant:
        return target, f"target={target.name}"
    if args.mutant:
        src = HERE / "mutants" / args.mutant
        tag = f"mutant={args.mutant}"
    else:
        src = HERE / "variant" / args.variant / "views.py"
        tag = f"variant={args.variant}"
    if not src.exists():
        raise SystemExit(f"找不到覆盖实现：{src}")
    tmp = Path(tempfile.mkdtemp(prefix="verify_overlay_"))
    dst = tmp / target.name
    shutil.copytree(target, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
    shutil.copy(src, dst / "gbcomm" / "views.py")
    return dst, f"{tag} (base={target.name}, overlay=gbcomm/views.py)"


def main():
    args = parse_args()
    target, label = prepare_target(args)
    if target is None:
        print(f"SUMMARY {label} total=30 passed=0 failed=30")
        print("RESULT: FAIL 0/30")
        return 1

    sys.path.insert(0, str(target))
    sys.path.insert(1, str(HERE))
    os.environ["DJANGO_SETTINGS_MODULE"] = "groupbuy.settings"
    os.environ.setdefault("PGHOST", "127.0.0.1")
    os.environ.setdefault("PGPORT", "55435")
    os.environ.setdefault("PGUSER", "bench")
    os.environ.setdefault("PGPASSWORD", "benchpw")
    os.environ.setdefault("PGDATABASE", "gbcomm")

    import django
    from django.db import connection

    try:
        django.setup()
        connection.ensure_connection()
    except Exception as exc:  # 环境问题，不算用例失败
        print(f"ENV-ERROR: 无法建立数据库连接：{exc}")
        print("RESULT: ENV-ERROR 0/30")
        return 2

    orig_db = connection.settings_dict["NAME"]
    test_db = "test_" + orig_db
    # 上一轮异常退出可能留下孤儿测试库（或有残留连接）：先踢连接再删库，保证每次都是干净库。
    try:
        with connection.cursor() as cur:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                [test_db],
            )
        connection.close()
        with connection.cursor() as cur:
            cur.execute(f'DROP DATABASE IF EXISTS "{test_db}"')
    except Exception as exc:
        print(f"ENV-ERROR: 清理孤儿测试库失败：{exc}")
        print("RESULT: ENV-ERROR 0/30")
        return 2

    try:
        connection.creation.create_test_db(verbosity=0, autoclobber=True, keepdb=False)
    except Exception as exc:
        print(f"ENV-ERROR: 建立测试库失败：{exc}")
        print("RESULT: ENV-ERROR 0/30")
        return 2

    import oracle_cases

    loader = unittest.TestLoader()
    loader.sortTestMethodsUsing = lambda a, b: (a > b) - (a < b)
    suite = loader.loadTestsFromModule(oracle_cases)

    buf = io.StringIO()
    runner = unittest.TextTestRunner(stream=buf if args.quiet else sys.stdout, verbosity=2)
    result = runner.run(suite)

    total = result.testsRun
    failed = len(result.failures) + len(result.errors)
    passed = total - failed
    failed_ids = []
    for case, _tb in result.failures + result.errors:
        failed_ids.append(case._testMethodName.split("_", 2)[1] if hasattr(case, "_testMethodName") else str(case))
    failed_ids.sort()

    try:
        connection.creation.destroy_test_db(orig_db, verbosity=0)
    except Exception as exc:
        print(f"WARN: 清理测试库失败：{exc}")

    if args.json_out:
        payload = {
            "label": label,
            "total": total,
            "passed": passed,
            "failed": failed,
            "failed_ids": failed_ids,
            "verdict": "PASS" if failed == 0 else "FAIL",
            "timing_seconds": round(result.timeTaken if hasattr(result, "timeTaken") else 0, 2),
        }
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"SUMMARY {label} total={total} passed={passed} failed={failed}")
    if failed_ids:
        print("FAILED_CASES " + ",".join(failed_ids))
    print(f"RESULT: {'PASS' if failed == 0 else 'FAIL'} {passed}/{total}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
