# CHANGES · starter → reference

## 1. `gbcomm/views.py`

| 位置 | starter（初始 workspace） | reference（本包） |
|---|---|---|
| `commission_list` | 逐团长查订单、逐团长查调账单、逐团长数自提点；区间统计与累计应付在 Python 循环里累加 | 三条 `GROUP BY` 聚合一次算完当前页全部团长：① 订单按 `leader_id` 聚合出区间 `order_count/item_count/gross_cents/commission_cents` 与累计 `payable`（截至 `date_to` 的 `commission_cents` + 调账净额），`status='completed'` 过滤写在 `Q` 里；② 调账单按 `leader_id` 聚合出区间 `adjust_cents`；③ 团长 `annotate(Count(distinct=True, filter=...))` 带出 `pickup_count`/`active_pickup_count`。再按 `leader_id` 贴回当前页行 |
| `commission_summary` | 再跑一遍逐团长循环，外加区间合计 | 区间合计用 `aggregate(Sum(...))`，`top_payable` 用一条 `annotate(payable=...)` 排序取 3，共 5 条 SQL |
| `commission_detail` | 逐张订单回查当日调账净额（N+1） | 当日调账净额用相关子查询（`OuterRef` 对齐 `placed_on`）一次带出；订单列表走 SQL `OFFSET/LIMIT` 切片 |
| `leader_list` | 逐团长 `count()` 自提点总数与在用数 | `annotate(Count(distinct=True, filter=Q(...)))` 一次带出；分页走 SQL 切片 |
| 分页 | 先 `list()` 全量再 Python 切片 | SQL `OFFSET/LIMIT` 切片，条数与 `page_size` 无关 |
| 参数校验 | 校验顺序与错误码散落 | 统一 `read_dates()` → `read_pagination()`（**日期先于分页**，契约明文） |

## 2. `gbcomm/migrations/0002_indexes.py`（新增）

5 个复合索引：

- `order(leader, status, placed_on)`、`order(status, placed_on, leader)`
- `payoutadjustment(leader, adjusted_on)`、`payoutadjustment(adjusted_on, leader)`
- `pickuppoint(leader, active)`

（`order.order_no`、`leader.code` 等已有唯一索引，不重复建。）

## 3. 没改什么

- 模型字段、表名、接口路径、响应字段、错误码、校验顺序 —— 一律不动（契约面）。
- `docs/接口契约.md` 与 `gbcomm/tests_smoke.py` 不改（逐字节一致，见 `verifier/hidden/baseline_hashes.json`）。

## 4. 效果（基准规模 80 团长 / 6000 订单 / 800 调账单）

| 接口 | starter SQL 条数 | reference SQL 条数 | reference 中位耗时 |
|---|---:|---:|---:|
| `GET /api/commissions/?page_size=20` | **81** | **6** | 12 ms |
| `GET /api/commissions/?page_size=100` | **321** | **6** | 16 ms |
| `GET /api/commissions/?page_size=20&page=2` | **81** | **6** | 13 ms |
| `GET /api/commissions/summary/` | **163** | **5** | 9 ms |
| `GET /api/commissions/L001/detail/?page_size=50` | **52** | **3** | 7 ms |
| `GET /api/leaders/?page_size=20` | **41** | **2** | 3 ms |
| 放大 4 倍后 `GET /api/commissions/?page_size=100` | **321** | **6** | — |

（starter 数字取自 `evidence/initial_run.txt` 的断言消息；reference 数字为
`django.test.Client` + `CaptureQueriesContext` 实测，三次取中位。）
