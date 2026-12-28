# RUBRIC · 20184 社区团购团长佣金结算接口「性能优化」（Django + Postgres 16）

总分 **100**；参考解 100、初始 workspace 74、空提交 0。

> 初始分拆解：功能契约 23×3=69 + 性能 0 + 冒烟回归 5 + 变更说明 0（starter 的 CHANGES.md 为占位）= 74

## 1. 维度

| 维度 | 分值 | 判法 |
|---|---:|---|
| 功能契约用例（`contract`） | 69 | V01–V23 共 23 条 × 3 分，逐条判定，无部分分 |
| 性能用例（`perf`） | 21 | P01–P07 共 7 条 × 3 分：单次请求 SQL 条数上界、SQL 条数与 page_size 无关、聚合下推（中位耗时兜底）。初始 7 条全挂，是本题主战场 |
| 冒烟回归（`regression`） | 5 | 既有 gbcomm/tests_smoke.py 五条全过（初始即全绿，防性能优化改坏既有行为） |
| 变更说明（`changes_doc`） | 5 | CHANGES.md 写明改了哪些函数、为什么、效果（SQL 条数前后对比），与代码一致（≥3 条定位到函数）；starter 的 CHANGES.md 是占位文件，不计分 |

## 2. 分组

| 组 | 说明 | 用例 |
|---|---|---|
| G1 | 健康检查与团长列表（信封、排序、计数、分页） | V01, V02, V03 |
| G2 | 日期/分页参数校验与错误码、校验顺序 | V04, V05, V06 |
| G3 | 佣金结算表（形状、数值、空区间、筛选、分页、累计应付） | V07, V08, V09, V10, V11, V12 |
| G4 | 团长明细（404 优先、行集、当日调账） | V13, V14, V15 |
| G5 | 汇总（8 数值 + leaders_with_payable + top_payable） | V16, V17 |
| G6 | 调账写入（201、日序、非法体、未来日期、写后读） | V18, V19, V20, V21, V22 |
| G7 | 契约与冒烟文件未被改 | V23 |
| G8 | 性能：SQL 条数上界 + page_size 无关 + 深页 + 放大 | P01, P02, P03, P04, P05, P06, P07 |

## 3. 逐条判据

| 用例 | 测试方法 | 组 | 分 | 初始态 |
|---|---|---|---:|---|
| V01 | `test_V01_health` | G1 | 3 | 绿 |
| V02 | `test_V02_leader_list_shape_and_counts` | G1 | 3 | 绿 |
| V03 | `test_V03_leader_list_pagination` | G1 | 3 | 绿 |
| V04 | `test_V04_date_error_variants` | G2 | 3 | 绿 |
| V05 | `test_V05_pagination_error_variants` | G2 | 3 | 绿 |
| V06 | `test_V06_validation_order_contract` | G2 | 3 | 绿 |
| V07 | `test_V07_commission_list_shape_defaults` | G3 | 3 | 绿 |
| V08 | `test_V08_commission_rows_numbers` | G3 | 3 | 绿 |
| V09 | `test_V09_empty_range_keeps_rows_with_zeros` | G3 | 3 | 绿 |
| V10 | `test_V10_leader_code_filter_and_404` | G3 | 3 | 绿 |
| V11 | `test_V11_commission_pagination` | G3 | 3 | 绿 |
| V12 | `test_V12_payable_cumulative_and_negative_not_clamped` | G3 | 3 | 绿 |
| V13 | `test_V13_detail_404_and_validation_order` | G4 | 3 | 绿 |
| V14 | `test_V14_detail_rows_l001` | G4 | 3 | 绿 |
| V15 | `test_V15_detail_same_day_adjust_net` | G4 | 3 | 绿 |
| V16 | `test_V16_summary_numbers_and_top3` | G5 | 3 | 绿 |
| V17 | `test_V17_summary_empty_range_and_date_errors` | G5 | 3 | 绿 |
| V18 | `test_V18_post_adjustment_happy_path` | G6 | 3 | 绿 |
| V19 | `test_V19_post_adjustment_sequence_same_day` | G6 | 3 | 绿 |
| V20 | `test_V20_post_invalid_body_variants` | G6 | 3 | 绿 |
| V21 | `test_V21_post_leader_date_future_and_order` | G6 | 3 | 绿 |
| V22 | `test_V22_write_then_same_params_reflects_new_data` | G6 | 3 | 绿 |
| V23 | `test_V23_contract_files_untouched` | G7 | 3 | 绿 |
| P01 | `test_P01_commission_list_query_count_and_latency` | G8 | 3 | 红 |
| P02 | `test_P02_commission_query_count_independent_of_page_size` | G8 | 3 | 红 |
| P03 | `test_P03_detail_query_count` | G8 | 3 | 红 |
| P04 | `test_P04_summary_query_count` | G8 | 3 | 红 |
| P05 | `test_P05_leader_list_query_count` | G8 | 3 | 红 |
| P06 | `test_P06_commission_deep_page` | G8 | 3 | 红 |
| P07 | `test_P07_aggregation_pushed_down_under_scale` | G8 | 3 | 红 |

## 4. 分档

| 总分 ≥ | 档位 |
|---|---|
| 90 | 优秀 |
| 75 | 良好 |
| 60 | 及格 |
| 0 | 不合格 |

## 5. 计分方式

- 30 条断言（`verifier/oracle_cases.py`）逐条独立 PASS/FAIL，无部分分：过则得该条满分，挂则 0 分。
- 合计 30 × 3 = 90 分与上表四个维度口径一致（契约 69 / 性能 21 = 90；
  回归 5 分与变更说明 5 分由 `verifier/test_package.py` 的冒烟与 `CHANGES.md` 检查给出）。
- 判分入口：`python3 verifier/run_verify.py --target <工程目录>`，末行 `RESULT: PASS|FAIL n/30`。
