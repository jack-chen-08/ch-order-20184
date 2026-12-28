# SOURCES_AND_LICENSES · 来源与授权

## 1. 来源

| 项 | 说明 |
|---|---|
| 题目来源 | ClawHunt 单号 20184（`B5 性能优化·Django + Postgres·中等·#11171`），需求原文与 AC 原文见 `01_requirement/`（一字未改） |
| 业务场景 | 社区团购团长佣金结算：团长/自提点/订单/佣金调账单四张表，接口对账口径为本包原创设计 |
| 造数 | `seed_demo`（demo 8 团长 / 200 单；基准 80 团长 / 6000 单）与校验器隐藏世界均为程序生成，固定随机种子 `20184`，无外部数据源 |
| 代码 | Django 工程骨架、`gbcomm/views.py`（starter 与 reference）、`verifier/**` 均为本包原创编写 |

## 2. 第三方组件与授权

| 组件 | 版本 | 授权 | 文件 |
|---|---|---|---|
| Django | 6.1.4 | BSD-3-Clause | `05_license/licenses/Django-6.1.4-LICENSE-BSD-3-Clause.txt` |
| PostgreSQL | 16 | PostgreSQL License | `05_license/licenses/PostgreSQL-16-LICENSE.txt` |
| psycopg | 3.3.9 | LGPL-3.0 | `05_license/licenses/psycopg-3.3.9-LICENSE-LGPL-3.0.txt` |

## 3. 授权结论

- 本包（题面、starter、参考解、校验器、文档）以 `05_license/LICENSE` 的条款交付给需求方使用。
- 第三方组件未修改、未再分发源码，仅以依赖形式引用，各自保留原授权。
- 交付物不含任何真实凭据：`.env.example` 与 `docker-compose.yml` 中的口令均为本机一次性容器的占位值。
