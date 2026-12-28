# RUN · 复核手册（陌生人可照着跑）

## 0. 前置

- Python 3.12 + `pip install -r requirements.txt`（Django 6.1.4、psycopg 3.3.9）
- Docker（起 Postgres 16）；包根 `docker-compose.yml` 已配好容器名 `pg20184`、端口 `55435`
- 无外网也能跑（依赖已装、数据程序生成）

## 1. 最短复核路径（5 条命令）

```bash
cd 20184
docker compose up -d                        # Postgres 16 → 127.0.0.1:55435
set -a && . ./.env.example && set +a        # 本机一次性口令，可用默认值
python3 03_reference/manage.py migrate
python3 03_reference/manage.py seed_demo --flush --leaders 80 --orders 6000
python3 verifier/run_verify.py --target 03_reference     # 期望: RESULT: PASS 30/30
```

## 2. 判 starter / 变异体 / 等价实现

```bash
python3 verifier/run_verify.py --target starter          # 期望: RESULT: FAIL 23/30
python3 verifier/run_verify.py --variant alt             # 期望: RESULT: PASS 30/30
python3 verifier/run_verify.py --mutant verifier/mutants/m01_n_plus_one_commission_list.py
```

## 3. 一键复跑全部证据

```bash
python3 scripts/run_evidence.py
# 末行: RESULT: PASS reference=30/30 starter=23/30 alt=30/30 mutants=9/9 captured
```

## 4. 包自检 / 哈希 / 授权

```bash
python3 verifier/package_gate.py           # 期望末行: PACKAGE-SELFCHECK 18/18 PASS
python3 04_rubric/render_rubric.py --check # 期望: RUBRIC: OK
sha256sum -c SHA256SUMS.txt                # 期望全 OK
```

## 5. 退出码约定

| 码 | 含义 |
|---|---|
| 0 | 全绿 / 自检通过 |
| 1 | 有用例失败（正常判分行为） |
| 2 | 环境错误（连不上库 / 参数错）或真源不一致 |
