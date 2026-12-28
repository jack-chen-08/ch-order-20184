# evidence/ · 证据索引（20184）

全部为本机真实运行输出照录（`scripts/run_evidence.py` 一键复跑）。
环境：WSL2 / Python 3.12 / Django 6.1.4 / psycopg 3.3.9 / PostgreSQL 16（容器 `pg20184`，`127.0.0.1:55435`）。

| 文件 | 内容 | 结论 |
|---|---|---|
| `reference_run.txt` | 参考解全量日志 | 末行 `RESULT: PASS 30/30` |
| `reference.json` | 参考解机读结果（`verdict/passed/failed/failed_ids`） | PASS 30/30 |
| `initial_run.txt` | starter（初始 workspace）全量日志 | 末行 `RESULT: FAIL 23/30`，仅 P01–P07 挂 |
| `initial.json` | starter 机读结果 | `failed_ids = [P01..P07]` |
| `empty_run.txt` | 空目录（无实现） | 末行 `RESULT: FAIL 0/30` |
| `variant_alt_run.txt` | 等价实现 alt（`Sum/Count(filter=Q(...))` + 标量子查询 + `adjusted_on__in`） | 末行 `RESULT: PASS 30/30` |
| `variant_alt.json` | 等价实现机读结果 | PASS 30/30 |
| `mutants_summary.json` | 9 个变异体逐个的被抓情况 | `caught = total = 9`，失败集与 `expect_fail_cases` 逐字相等 |
| `mutant_m01..m09_*.txt` | 9 个变异体各自的运行日志 | 见 `mutants_summary.json` 对应行 |
| `package_selfcheck.json` | 包闸自检机读结果（`verifier/package_gate.py`） | 18/18 PASS |

## 变异体清单（`verifier/mutants/mutants.json`）

| # | 名字 | 改了什么 | 期望失败集 |
|---|---|---|---|
| m01 | `m01_n_plus_one_commission_list` | 佣金结算表逐团长发查询（N+1） | P01 P02 P06 P07 |
| m02 | `m02_n_plus_one_detail` | 明细分页逐单回查当日调账 | P03 |
| m03 | `m03_summary_per_leader_loop` | 汇总在 Python 侧逐团长循环累加 | P04 |
| m04 | `m04_leader_list_per_leader_count` | 团长列表逐团长 `count()` 自提点 | P05 |
| m05 | `m05_stale_response_cache` | 读接口加不失效的进程内响应缓存 | P02 V22 |
| m06 | `m06_negative_payable_clamped` | 累计应付被夹到 0 | V08 V12 V16 |
| m07 | `m07_pagination_before_dates` | 分页校验早于日期校验 | V06 |
| m08 | `m08_refunded_not_filtered` | 结算表把 `refunded` 单也计入 | V08 V12 |
| m09 | `m09_negative_counted_as_payable` | `leaders_with_payable` 把 `<=0` 也算进去 | V16 |

> 变异体覆盖点：性能（m01–m04）、假优化缓存（m05）、口径三处（m06 负数、m07 校验顺序、m08 状态过滤）、
> 汇总计数（m09）。逐个实测挂在期望的用例上，多挂/少挂都算校验器过宽或过窄。
