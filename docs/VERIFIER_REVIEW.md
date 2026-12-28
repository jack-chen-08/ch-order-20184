# VERIFIER_REVIEW · 校验器独立设计与复核记录

## 1. 设计要点

- **独立入口**：`verifier/run_verify.py --target <工程目录>`，不依赖被测工程的测试运行器，自己起 Django、
  自己建/删测试库（`test_gbcomm`），每次跑前先踢连接再删库，避免孤儿库污染。
- **独立世界**：`oracle_cases.py` 不复用 `seed_demo` 的数据，自建 4 团长（`L001..L004`）/ 7 自提点 /
  14 订单 / 7 调账作为功能世界，确保硬编码答案必挂；性能世界单独造数
  （80 团长 `PL001..PL080` / 160 自提点 / 6000 订单 / 800 调账，种子 `20184`），P07 再追加 24000 单放大。
- **两种断言**：功能用例断言响应体逐字段（期望值由纯 Python 独立 `expected()`/`detail_expected()` 算出）；
  性能用例用 `django.test.utils.CaptureQueriesContext` 数 SQL 条数 + `time.perf_counter` 量中位耗时，
  且每次换 `date_to` 防进程内缓存取巧。
- **覆盖**：功能 23 条 + 性能 7 条 = 30 条；另有既有 `gbcomm/tests_smoke.py` 五条回归。

## 2. 迭代记录（I1–I5）

| # | 发现 | 处理 |
|---|---|---|
| I1 | starter 只测功能会误导：功能 23 条全绿、性能 7 条全挂，若不跑完 30 条就被当成"能交" | 明确 `run_verify.py` 一次跑满 30 条，`evidence/initial.json` 钉住 `failed_ids = P01..P07`（`package_gate.py::P11` 校验） |
| I2 | 只数 SQL 条数时，「聚合没下推但条数少」的实现抓不到 | 加中位耗时兜底（≤ 1200 ms）与 P07 放大场景（追加 24000 单 + `page_size=100`） |
| I3 | 分页断言只看信封，N+1 在 `page_size=20` 下也可能被"恰好压线"蒙混 | 加 P02（`page_size` 20↔100 条数差 ≤ 2）与 P06（深页 `page=4`）；`m01` 实测挂 P01/P02/P06/P07 |
| I4 | 校验顺序只测单错，分页校验提前发现不了 | 加 V06（日期与分页双错必须先报 `invalid_date`）；`m07` 实测被抓 |
| I5 | 空提交分支的分母/口径与 30 条不符 | 统一为 30，`evidence/empty_run.txt` 末行 `RESULT: FAIL 0/30` |

## 3. 未采纳建议（S1–S3）

| # | 建议 | 未采纳理由 |
|---|---|---|
| S1 | 把 SQL 条数阈值降到 4 条（贴参考解实现） | 会误杀合理写法（例如单独查团长元数据 + 一次聚合）；12 条是契约定值，也是区分 N+1 与下推的分界 |
| S2 | 用 `pytest-django` 替 unittest | 增加依赖，且 `--target` 跨工程复用需要自定义 settings 注入；unittest + 自建测试库已在离线环境验证稳定 |
| S3 | 给性能用例加 5% 容差带 | 硬阈值才有意义（差 1 条 SQL 就是没下推）；容差带会让 13 条 SQL 的实现通过 |

## 4. 对抗验证（证据）

| 项 | 证据文件 | 结果 |
|---|---|---|
| 参考解 | `evidence/reference.json` / `reference_run.txt` | PASS 30/30 |
| starter | `evidence/initial.json` / `initial_run.txt` | FAIL 23/30（仅 P01–P07 挂） |
| 空提交 | `evidence/empty_run.txt` | FAIL 0/30 |
| 替代实现（`Sum/Count(filter=Q(...))` + 标量子查询 + `adjusted_on__in`） | `evidence/variant_alt.json` / `variant_alt_run.txt` | PASS 30/30 |
| 9 个变异体 | `evidence/mutants_summary.json` | 9/9 被逐个抓住，失败集与期望集逐字相等 |
