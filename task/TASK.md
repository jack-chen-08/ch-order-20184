# TASK · 社区团购团长佣金结算接口「性能优化」（Django + Postgres）

## 1. 场景

社区团购平台上，团长替平台组织社区拼团：居民下单、次日到自提点取货，平台按团长的分成基点
（`rate_bp`，万分之几）把每单成交额的一部分算作团长佣金。运营侧还有「佣金调账单」——
拉新奖励、自提点补贴、取消/虚假订单扣回等，金额可正可负。
运营每天早上要对团长对账：区间内成交多少单、多少件、成交额与佣金多少、调了多少、净额多少、
截至日累计应付多少、自提点总数与在营自提点多少。

后端是 Django 6.1.4 + psycopg 3.3.9 + Postgres 16，六个接口：
`GET /api/health/`、`GET /api/leaders/`、`GET /api/commissions/`、
`GET /api/commissions/summary/`、`GET /api/commissions/<leader_code>/detail/`、
`POST /api/payout-adjustments/`。完整口径见 `docs/接口契约.md`（唯一判据来源）。

starter 工程功能上**已经能跑对**：30 条验收用例里 23 条功能契约用例初始即通过。
它的问题是**性能**——`gbcomm/views.py` 在每个团长上各打一轮查询、明细分页逐单回查当日调账
（N+1），把汇总留在 Python 侧累加。在 80 团长 / 6000 订单 / 800 调账单的基准库上：

| 接口 | starter SQL 条数（实测） | 契约上限 |
|---|---:|---:|
| `GET /api/commissions/?page_size=20` | **81** | ≤ 12 |
| `GET /api/commissions/?page_size=100` | **321** | ≤ 12，且与 page_size=20 的差 ≤ 2 |
| `GET /api/commissions/<code>/detail/?page_size=50` | **52** | ≤ 12 |
| `GET /api/commissions/summary/` | **163** | ≤ 10 |
| `GET /api/leaders/?page_size=20` | **41** | ≤ 8 |

你的任务是：**在不破坏既有功能契约的前提下，把聚合下推到数据库侧**，让上述五个接口
一次请求的 SQL 条数降到上界以内，并让 `page_size=20` 与 `page_size=100` 的 SQL 条数基本相等。

## 2. 环境

| 项 | 值 |
|---|---|
| 运行时 | Python 3.12、Django 6.1.4、psycopg 3.3.9 |
| 数据库 | Postgres 16（`docker compose up -d`，见包根 `docker-compose.yml`，宿主机端口 55435） |
| 依赖 | `pip install -r requirements.txt` |
| 连接 | 全部走环境变量：`PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE`（见 `.env.example`） |

启动三步：

```
docker compose up -d                                  # 起 Postgres 16（宿主机端口 55435）
python3 manage.py migrate && python3 manage.py seed_demo
python3 manage.py test gbcomm.tests_smoke             # 既有 5 条冒烟
```

## 3. 你要交付什么

1. 六个接口按 `docs/接口契约.md` 实现（功能口径初始已正确，改完必须仍然正确）。
2. **SQL 条数达标**：聚合在数据库侧完成，不得把明细整行拉回 Python 再统计。
3. **不改** `docs/接口契约.md`、**不改** `gbcomm/tests_smoke.py`、**不改** 数据模型的表名与字段名
   （允许新增 `Meta.indexes` 与迁移）。
4. 既有 `gbcomm/tests_smoke.py` 五条必须继续通过（回归基线）。
5. 写一份变更说明 `CHANGES.md`（改了哪些函数、为什么、效果如何：SQL 条数前后对比）。

## 4. 契约速查

| # | 路由 | 要点 | SQL 上限 |
|---|---|---|---|
| 1 | `GET /api/health/` | `{"status":"ok"}` | — |
| 2 | `GET /api/leaders/` | 分页信封 `page/page_size/total/pages/rows`；按 `leader_code` 升序；`pickup_count`/`active_pickup_count` 不分区间 | ≤ 8 |
| 3 | `GET /api/commissions/` | 一行一团长、无单也出行（0）；12 个键不多不少；`payable_cents` 为截至 `date_to` 累计（不受 `date_from` 影响、可为负）；非法分页 `invalid_pagination` + `field` | ≤ 12 |
| 4 | `GET /api/commissions/<code>/detail/` | 只列 `completed`；排序 `(placed_on, order_no)`；`adjust_cents` 为该单当日调账净额；404 优先于日期与分页 | ≤ 12 |
| 5 | `GET /api/commissions/summary/` | 汇总 8 个数值 + `leaders_with_payable` + `top_payable`（降序取 3） | ≤ 10 |
| 6 | `POST /api/payout-adjustments/` | 201；`adjust_no = PA-<YYYYMMDD>-<4 位日序>`；校验顺序 7 步 | — |

性能硬指标详见 `docs/接口契约.md` 与 `verifier/oracle_cases.py` 的 `P01`–`P07`。

## 5. 交付物

| 路径 | 内容 |
|---|---|
| `03_reference/` | 参考解（30/30）——本包即参考解所在的工程目录 |
| `verifier/` | 独立校验器（30 条用例 + 9 个性能/口径变异体 + 1 份等价实现） |
| `04_rubric/` | 百分制评分细则（30 条 × 3 分 + 回归 5 + 变更说明 5） |

## 6. 评审要点（给复核人）

- 先跑 `python3 verifier/run_verify.py`（期望 `RESULT: PASS 30/30`）。
- 再跑 `python3 scripts/run_evidence.py` 复现四态 + 9 变异体证据（前提：Postgres 16 已起）。
- 判分口径与分档见 `04_rubric/RUBRIC.md`；不合格直判条件见 `docs/BLOCKING_CRITERIA.md`。
