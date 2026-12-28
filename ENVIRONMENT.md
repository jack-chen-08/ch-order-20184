# ENVIRONMENT · 技术栈与运行环境（20184）

## 1. 技术栈

| 层 | 选型 | 版本 | 说明 |
|---|---|---|---|
| 语言 | Python | 3.12 | 系统自带 python3 |
| Web 框架 | Django | 6.1.4 | 只用 `django.http` / `django.db` / `django.test` 标准能力，无第三方插件 |
| 驱动 | psycopg | 3.3.9 | `django.db.backends.postgresql` |
| 数据库 | PostgreSQL | 16 | `docker compose up -d`（镜像 `postgres:16`） |
| 容器 | Docker Compose | v2 | 服务名 `db`，容器名 `pg20184`，宿主机端口 `55435` |
| 数据 | 程序生成 | — | `seed_demo`（demo 8 团长 / 200 单；基准 80 团长 / 6000 单），种子固定 `20184` |

## 2. 依赖清单（`requirements.txt`）

```
Django==6.1.4
psycopg==3.3.9
```

仅此两项；不联网、不引额外包（`package_gate.py::P5` 强制）。

## 3. 环境变量（`.env.example` 全部占位 / 本机一次性取值）

| 变量 | 默认/占位 | 用途 |
|---|---|---|
| `PGHOST` | `127.0.0.1` | 数据库主机 |
| `PGPORT` | `55435` | 数据库端口（与 `docker-compose.yml` 一致） |
| `PGUSER` | `bench` | 用户名 |
| `PGPASSWORD` | 见 `.env.example` | 本机一次性口令（非线上凭据） |
| `PGDATABASE` | `gbcomm` | 库名（测试库 `test_gbcomm` 由校验器自建自删） |
| `DJANGO_SECRET_KEY` | 见 `.env.example` | 仅本地开发用，未用于任何线上用途 |
| `DJANGO_DEBUG` | `1` | 1 = 打开调试 |

## 4. 端口与进程

| 项 | 值 |
|---|---|
| Postgres | 宿主机 `127.0.0.1:55435` → 容器 `5432` |
| `runserver`（可选） | 参考解文档用 `0.0.0.0:8019`，未启动亦可（校验器用 Django test client，不走 HTTP 端口） |
| 残留检查 | 校验器跑前踢 `test_gbcomm` 连接并删孤儿库，不留库 |

## 5. 资源与耗时（WSL2 / 4 vCPU 实测）

| 动作 | 耗时 |
|---|---|
| `migrate`（空库） | ~2 s |
| `seed_demo`（8 团长 / 200 单） | ~1 s |
| 基准造数（80 团长 / 6000 单） | ~5 s |
| `run_verify.py` 单次（30 条，参考解） | ~3–4 s |
| `run_evidence.py` 全量（4 目标 + 9 变异体） | ~2 min |

## 6. 离线约束

- 依赖装机后**断网可跑**：无 HTTP 下载、无 CDN、无外网 API 调用。
- 数据由程序生成（随机种子 `20184`），包内不含静态数据文件。
- 不调用任何平台 API（ClawHunt 侧操作在交付外单独立项）。
