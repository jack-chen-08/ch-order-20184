# starter · 初始 workspace（Django + Postgres，含性能缺陷）

这是做题人拿到的起点：接口**算得对**（5 条冒烟全绿，23 条契约断言通过），但**慢**。

## 起工程

```bash
python3 -m pip install -r requirements.txt
python3 manage.py migrate
python3 manage.py seed_demo
python3 manage.py test gbcomm.tests_smoke -v 2          # 5 条全绿
python3 manage.py seed_demo --flush --leaders 80 --orders 6000
python3 manage.py runserver 0.0.0.0:8019
```

数据库连接全部走环境变量：`PGHOST=127.0.0.1 PGPORT=55435 PGUSER=bench PGDATABASE=gbcomm`，
口令见包根 `.env.example`（本机一次性容器占位值）。

## 已知的性能问题（见 `gbcomm/views.py` 文件头的说明）

1. `commission_list`：逐团长查订单、逐团长查调账单、逐团长数自提点；区间统计与累计应付都在 Python 循环里算；
2. `commission_detail`：逐张订单回查当日调账净额（N+1）；
3. `commission_summary`：再跑一遍逐团长循环，外加区间合计；
4. `leader_list`：逐团长 `count()` 自提点总数与在用数；
5. 分页在 Python 侧切片（`list()` 全量再切）；
6. 迁移里没有任何与过滤列相关的复合索引。

## 本轮交付提交什么

把 `gbcomm/views.py` 改成聚合下推（GROUP BY / 子查询 / `annotate(Count(filter=...))`），
必要时在 `gbcomm/migrations/` 新增索引迁移，并在 `CHANGES.md` 写明改了什么、效果如何。
