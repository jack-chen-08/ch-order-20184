# MODEL_TRIAL · 试做记录（K1–K5）

题目包定稿前用五条不同强度的求解路径试做过，记下它们卡在哪、哪些卡点是设计意图。

| # | 试做路径 | 结果 | 观察 |
|---|---|---|---|
| K1 | 照 starter 逐团长循环，只加 `select_related`/`prefetch_related` | P01–P07 全挂 | `prefetch_related` 只减少 JOIN 不减少查询条数；循环里 `.count()` 仍是 N+1。最常见的误判：以为"用了 ORM 预取"就等于下推 |
| K2 | 把循环改成一条 `annotate(Sum(...))` 但不分区间/累计 | V08/V09 挂 | 契约里 `order_count/item_count/gross_cents/commission_cents/adjust_cents/net_cents` 是**区间**量，`payable_cents` 是**截至 date_to 累计**量（不设下界、可为负）。一把梭会把两者混掉 |
| K3 | 区间量做对了但 `payable_cents` 用了 `date_from` 下界 | V12/V16 挂 | 这是本题最容易错的单点；变异体 `m06`（夹到 0）与 `m08`（refunded 未过滤）都是这一类的变体 |
| K4 | 聚合下推了，但分页仍在 Python 侧（`list()` 全量再切） | P02/P06/P07 挂 | `page_size=100` 时聚合 SQL 条数不变但耗时随行数膨胀；P07 专门抓"下推了聚合、没下推分页" |
| K5 | 完整参考解（3 条 GROUP BY 聚合 + 相关子查询 + `Count(filter=...)` + 5 个复合索引） | 30/30 | commissions 6 条 SQL，`page_size` 20/100 同为 6 条，中位耗时 ~12/16 ms |

## 卡点归因

- **性能不是"优化多少"而是"口径对不对"**：SQL 条数上限是硬判据（12/10/8），先算清一轮请求需要几次往返，再决定写法。
- **口径与性能必须一起看**：K2/K3 都是"性能做对了、口径写错了"，说明两块不可偏废（69 + 21 分）。
- **最容易的假阳性是进程内缓存**：给读接口加 dict 缓存能过 P01，但 V22（写后立刻可读）会挂；变异体 `m05` 已验证会被抓。
