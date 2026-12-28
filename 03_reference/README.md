# 03_reference · 参考解（Django + Postgres）

## 起库

```bash
docker compose up -d      # postgres:16，容器名 pg20184，宿主机端口 55435
```

连接参数走环境变量：`PGHOST=127.0.0.1 PGPORT=55435 PGUSER=bench PGPASSWORD=<见 .env.example> PGDATABASE=gbcomm`

## 起工程

```bash
python3 -m pip install -r requirements.txt
python3 manage.py migrate
python3 manage.py seed_demo                                  # demo 规模（8 团长 / 200 单）
python3 manage.py seed_demo --flush --leaders 80 --orders 6000   # 基准规模
python3 manage.py test gbcomm.tests_smoke -v 2
python3 manage.py runserver 0.0.0.0:8019
```

## 相对 starter 改了什么

见 `CHANGES.md`。一句话：把 Python 侧逐团长/逐单聚合改成 SQL 侧聚合（GROUP BY + `Count(filter=...)` +
相关子查询），分页下推 SQL，补 5 个复合索引。基准规模实测 SQL 条数：
commissions 6（starter 81）/ detail 3（52）/ summary 5（163）/ leaders 2（41）。
