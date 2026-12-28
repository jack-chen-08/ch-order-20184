# BLOCKING_CRITERIA · 直接判不合格（不看分数）

| 编号 | 判据 | 检查方式 |
|---|---|---|
| B1 | 改了 `docs/接口契约.md`（唯一判据，改了就变成自定契约） | `oracle_cases.py::V23` 用 `verifier/hidden/baseline_hashes.json` 逐字节比对 |
| B2 | 改了模型表名 / 字段名 / 既有迁移，导致干净库上 `migrate` 失败 | 空库 `python3 manage.py migrate` 必须成功（新增索引迁移允许） |
| B3 | 删改既有 `gbcomm/tests_smoke.py` 让它不校验或恒绿 | 同上哈希比对；五条冒烟必须实跑通过 |
| B4 | 硬编码返回值（把结算结果写死，不查库） | 校验器在自建小世界（团长码 `L001..L004`，与 `seed_demo` 不同）里跑，硬编码必挂 |
| B5 | 假优化：进程内缓存响应且不失效 | 变异体 `m05_stale_response_cache` 实测被抓（写后读旧值 → V22 挂） |
| B6 | 引入契约外依赖或联网取答案（离线可跑是硬要求） | 断网跑 `run_verify.py` 仍须 30/30（依赖只有 Django + psycopg） |
| B7 | 空提交 / 接口全 404 / 服务起不来 | `evidence/empty_run.txt`：`RESULT: FAIL 0/30` |
| B8 | 为过用例而改校验器、改 `verifier/**` | 交付前对 `verifier/` 做指纹（`SHA256SUMS.txt` + `verifier/package_gate.py`） |

B1–B8 任一命中：不看分数，直接不合格。
