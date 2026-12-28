# 20184 · 社区团购团长佣金结算接口「性能优化」（Django + Postgres 16）

| 订单 | 标题 | 分支 | 交付说明 |
|---|---|---|---|
| 20184 | B5 性能优化 · 社区团购团长佣金结算接口（Django + Postgres，中等 #11171） | `order-20184` | [docs/orders/20184.md](docs/orders/20184.md) |

## 1. 这是什么

一份可直接验收的 **GT 交付包**：真源参数 + 初始 workspace（starter，功能对、性能差）
+ 参考解（reference，30/30）+ 断言式判分器（30 条用例 + 9 变异体 + 1 等价实现）
+ 四态证据（真实运行输出）+ 交付说明。数据全部虚构，离线可跑。

## 2. 目录

| 目录 | 内容 | 文件数 |
|---|---|---:|
| `01_requirement/` | 需求原文 / AC 原文 / 题目详情（委托方原始件，一字未改） | 3 |
| `02_input/` | 接口契约（真源）、设计对照、数据说明、起库脚本 | 4 |
| `starter/` | 初始 workspace（Django 工程，N+1 版本，23/30） | 20 |
| `03_reference/` | 参考解（聚合下推 + 5 个复合索引，30/30） | 21 |
| `verifier/` | 独立校验器（30 用例 / 9 变异体 / 等价实现 / 包闸） | 17 |
| `04_rubric/` | 百分制评分细则（`rubric.json` + 渲染 `RUBRIC.md`） | 3 |
| `05_license/` | LICENSE、授权说明、第三方许可 3 份、`verify_log.txt` | 6 |
| `docs/` | 复核手册、来源与授权、不合格直判、试做记录、校验器复核、订单交付说明 | 6 |
| `evidence/` | 四态 + 9 变异体运行输出（真实照录）+ `INDEX.md` | 19 |
| `task/` | `TASK.md`（做题人题面） | 1 |
| `scripts/` | `run_evidence.py`（一键复跑全部证据） | 1 |
| 根 | `README.md`、`ENVIRONMENT.md`、`docker-compose.yml`、`.env.example`、`SHA256SUMS.txt` | — |

## 3. 三条命令验起来

```bash
cd 20184 && docker compose up -d
python3 verifier/run_verify.py --target 03_reference     # RESULT: PASS 30/30
python3 verifier/package_gate.py                         # PACKAGE-SELFCHECK 18/18 PASS
```

详细复核路径见 `docs/RUN.md`，环境与依赖见 `ENVIRONMENT.md`。

## 4. 判分口径

30 条断言 × 3 分（契约 23 + 性能 7）+ 回归 5 + 变更说明 5 = 100 分。
参考解 100、starter 74、空提交 0。逐条见 `04_rubric/RUBRIC.md`；
直接判不合格的 8 条见 `docs/BLOCKING_CRITERIA.md`。末行固定 `RESULT: PASS|FAIL n/30`。
