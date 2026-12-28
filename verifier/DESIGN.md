# VERIFIER_DESIGN · 独立校验器口径（20184）

## 1. 定位

- **独立**：`oracle_cases.py` 只按 `02_input/docs/接口契约.md` 写成，不 import 候选实现的任何函数，
  只通过 HTTP（`django.test.Client`）打 6 个路由，断言可观察契约：状态码、错误码、`field`、字段名、数值、排序、SQL 条数。
  换写法不掉分——`variant/alt/views.py` 用另一种聚合写法（`Sum/Count(filter=Q(...))` + 标量子查询 +
  一次 `adjusted_on__in` 批量取回）重写全部接口，30/30 全绿。
- **隐藏世界**：功能用例用小世界（4 团长 `L001..L004` / 7 自提点 / 14 订单 / 7 调账），
  **与 `seed_demo` 的团长码、日期、数量全不同**；性能用例另造大世界
  （80 团长 `PL001..PL080` / 160 自提点 / 6000 订单 / 800 调账，随机种子 `20184`，`base = 2026-10-01`），
  P07 再追加 24000 单做放大验证。
- **跑在真 Postgres 上**：`run_verify.py` 建 `test_gbcomm` 测试库（跑前踢残留连接 + 删孤儿库），跑完销毁。

## 2. 入口

```
python3 verifier/run_verify.py                          # 跑 ../03_reference，期望 RESULT: PASS 30/30
python3 verifier/run_verify.py --target <工程目录>      # 跑候选实现（如 starter/）
python3 verifier/run_verify.py --variant alt            # 以 03_reference 为底换 variant/alt/views.py
python3 verifier/run_verify.py --mutant <文件>.py       # 以 03_reference 为底换 mutants/ 里的变异体
python3 scripts/run_evidence.py                         # 一键复跑全部证据（起库 + 四目标 + 9 变异体）
python3 verifier/test_package.py                        # 包闸自检（齐件 / 哈希冻结 / 防串案 / 证据链）
```

退出码：0 全绿；1 有用例失败；2 环境错误（连不上库）。末行固定 `RESULT: PASS|FAIL n/30`。

## 3. 用例结构

30 条 / 8 组（见 `04_rubric/RUBRIC.md`）：`test_V01..V23` 功能契约 23 条 + `test_P01..P07` 性能 7 条。
性能判据：`CaptureQueriesContext` 数 SQL 条数（阈值 12/10/8），`time.perf_counter` 量中位耗时（≤ 1200 ms），
每次测量换 `date_to` 防进程内响应缓存取巧。

## 4. 反向验证

| 目标 | 期望 | 实测 | 证据 |
|---|---|---|---|
| `03_reference/` | 30/30 | PASS 30/30 | `evidence/reference_run.txt` / `reference.json` |
| `starter/`（23 条过、7 条性能挂） | 23/30 | FAIL 23/30，挂 P01–P07 | `evidence/initial_run.txt` / `initial.json` |
| 空目录 | 0/30 | FAIL 0/30 | `evidence/empty_run.txt` |
| `variant/alt/`（另一种达标写法） | 30/30 | PASS 30/30 | `evidence/variant_alt_run.txt` / `variant_alt.json` |
| `mutants/m01..m09` | 逐个被抓 | 9/9 caught，失败集与期望集逐字相等 | `evidence/mutants_summary.json` |

实测 SQL 条数（80 团长 / 6000 单）：

| 接口 | 参考解 | 上界 | 初始 starter |
|---|---:|---:|---:|
| `GET /api/commissions/?page_size=20` | 6 | 12 | 81 |
| `GET /api/commissions/?page_size=100` | 6 | 12 | 321 |
| `GET /api/commissions/?page=2&page_size=20` | 6 | 12 | 81 |
| `GET /api/commissions/<code>/detail/?page_size=50` | 3 | 12 | 52 |
| `GET /api/commissions/summary/` | 5 | 10 | 163 |
| `GET /api/leaders/?page_size=20` | 2 | 8 | 41 |
| 放大 4 倍后 `page_size=100`（P07 口径） | 6 | 12 | 321 |

## 5. 自检不是同义反复

1. **变异体敏感性**：每个变异体只改一处，实测挂在 `mutants/mutants.json` 的 `expect_fail_cases` 上，
   `evidence/mutants_summary.json` 逐个比对失败集是否逐字相等（多挂/少挂都算不通过）。
2. **等价实现**：`variant/alt/views.py` 与参考解写法不同（不用 `Case/When` 分箱，改用
   `Sum(filter=Q(...))`；自提点数用标量子查询；明细当日调账用一次 `adjusted_on__in` 批量取回），
   30/30 全绿，证明用例判的是契约与 SQL 条数，不是参考解的写法。
3. **功能口径双算**：`oracle_cases.py` 里每条断言前用纯 Python 独立 `expected()`/`detail_expected()`
   按契约算一遍期望值，再与 HTTP 响应逐字段比对，不依赖被测实现。

## 6. 已知边界

- 耗时断言只做**宽松兜底**（1200 ms 中位上界）——主判据是确定性的 SQL 条数；机器慢也不会误杀。
- `P07` 的放大造数在单测试类内进行（`setUpClass` 建 6000 单 → P07 追加 24000 单）。
  本机 WSL2 上整套 `run_evidence.py`（起库 + 4 目标 + 9 变异体共 13 次校验）约 2 分钟，
  单次 `run_verify.py`（参考解）约 3–4 秒。
