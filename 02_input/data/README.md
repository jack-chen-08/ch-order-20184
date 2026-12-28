# 数据说明（02_input/data）

本包**不附带静态数据文件**：全部数据由命令生成，随机种子固定，可复现。

| 数据世界 | 生成方式 | 规模 | 用途 |
|---|---|---|---|
| demo | `python3 manage.py seed_demo` | 8 团长 / 16 自提点 / 200 订单 / 30 调账 | 手工试跑与冒烟 |
| 基准 | `python3 manage.py seed_demo --flush --leaders 80 --orders 6000` | 80 团长 / 160 自提点 / 6000 订单 / 30 调账 | 测 SQL 条数 |
| 校验器小世界 | `verifier/oracle_cases.py::WorldMixin` 自建 | 4 团长（`L001..L004`）/ 7 自提点 / 14 订单 / 7 调账 | 功能契约断言（隐藏） |
| 校验器大世界 | `verifier/oracle_cases.py::PerfCases.setUpClass` | 80 团长（`PL001..PL080`）/ 160 自提点 / 6000 订单 / 800 调账 + P07 追加 24000 单 | 性能断言（隐藏），种子 `20184` |

- 团长分成基点 `rate_bp` 取 `{5000, 5500, 6000, 6500}`；
- 订单状态 `completed` / `refunded`（约 8% 为 `refunded`，**不计入任何统计**）；
- `commission_cents` 在下单时按 `amount_cents * rate_bp // 10000` 算好落库，接口只汇总、不得重算；
- 金额一律整数「分」，`seed_demo` 的金额与日期由固定种子生成，重复执行结果一致；
- 调账 `amount_cents` 有正有负（正=补给团长的奖励/补贴，负=从佣金扣回）；
- **全部数据为虚构**：团长姓名、小区名、`leader_code`、订单号、金额均为占位/程序生成，无真实业务数据。
