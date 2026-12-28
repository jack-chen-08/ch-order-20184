"""契约 + 性能验收用例 30 条（V01–V23 契约 + P01–P07 性能；unittest + django.test.Client，真 Postgres）。

判定原则：
- 只读需求与契约（本文件不 import 候选实现的任何函数，只 import 数据模型建世界）；
- 期望值由纯 Python 独立算出（`expected()` / `detail_expected()`），不复用候选代码的任何聚合逻辑；
- 性能主判据 = **单次请求的 SQL 条数上界**（确定性，与机器快慢无关）；
  辅判据 = 中位耗时宽松上界 1.2 s（只抓灾难性退化）；
- 用例之间互不依赖，每条都能单独复跑。
"""
import hashlib
import json
import os
import random
import statistics
import time
from datetime import date, timedelta
from pathlib import Path

from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from gbcomm.models import Leader, Order, PayoutAdjustment, PickupPoint

HERE = Path(__file__).resolve().parent
LATENCY_CEILING_MS = 1200.0

# ----------------------------------------------------------------- 小世界（契约用例用）
# 团长：code, name, community, city, rate_bp, joined_on
LEADERS = [
    ("L003", "陈晓梅", "锦绣花园", "华东", 6000, "2025-03-10"),
    ("L001", "王桂芳", "阳光小区", "华东", 6000, "2025-01-05"),
    ("L004", "刘建国", "翠湖名邸", "西南", 6500, "2025-06-18"),
    ("L002", "张丽", "幸福里", "华南", 5000, "2025-02-20"),
]
# 自提点：code, leader, name, active
PICKUPS = [
    ("PP-L001-1", "L001", "阳光小区东门", True),
    ("PP-L001-2", "L001", "阳光小区西门", True),
    ("PP-L002-1", "L002", "幸福里北门", True),
    ("PP-L003-1", "L003", "锦绣花园南门", True),
    ("PP-L003-2", "L003", "锦绣花园北门", False),
    ("PP-L003-3", "L003", "锦绣花园驿站", True),
    ("PP-L004-1", "L004", "翠湖名邸一号门", False),
]
# 订单：order_no, leader, placed_on, item_count, amount_cents, status
ORDERS = [
    ("SO-20260929-0001", "L001", "2026-09-29", 1, 4500, "completed"),
    ("SO-20261002-0002", "L001", "2026-10-02", 2, 3000, "completed"),
    ("SO-20261005-0003", "L001", "2026-10-05", 1, 9000, "completed"),
    ("SO-20261007-0004", "L001", "2026-10-07", 3, 2000, "refunded"),
    ("SO-20261003-0005", "L002", "2026-10-03", 1, 7000, "completed"),
    ("SO-20261005-0006", "L002", "2026-10-05", 2, 1500, "completed"),
    ("SO-20261012-0007", "L002", "2026-10-12", 4, 3333, "completed"),
    ("SO-20261005-0008", "L003", "2026-10-05", 5, 15000, "completed"),
    ("SO-20261010-0009", "L003", "2026-10-10", 2, 6000, "completed"),
    ("SO-20261010-0010", "L003", "2026-10-10", 1, 1800, "completed"),
    ("SO-20261012-0011", "L003", "2026-10-12", 2, 2500, "completed"),
    ("SO-20261102-0012", "L004", "2026-11-02", 1, 2800, "completed"),
    ("SO-20260930-0013", "L004", "2026-09-30", 1, 1900, "completed"),
    ("SO-20261120-0014", "L003", "2026-11-20", 3, 5000, "completed"),
]
# 调账单：adjust_no, leader, adjusted_on, amount_cents（有符号）, reason
ADJUSTMENTS = [
    ("PA-20261006-0001", "L001", "2026-10-06", -120, "团购取消补差扣回"),
    ("PA-20261005-0002", "L001", "2026-10-05", 60, "拉新奖励"),
    ("PA-20261005-0003", "L002", "2026-10-05", 150, "拉新奖励"),
    ("PA-20261012-0004", "L003", "2026-10-12", 200, "自提点运营补贴"),
    ("PA-20261120-0005", "L003", "2026-11-20", -300, "虚假订单扣回"),
    ("PA-20260930-0006", "L004", "2026-09-30", 100, "开业补贴"),
    ("PA-20261005-0007", "L004", "2026-10-05", -2000, "虚假订单扣回"),
]
RB = {c[0]: c[4] for c in LEADERS}
ROW_KEYS = [
    "leader_code", "leader_name", "community", "order_count", "item_count", "gross_cents",
    "commission_cents", "adjust_cents", "net_cents", "payable_cents",
    "pickup_count", "active_pickup_count",
]


def expected(d1, d2, leader_code=None):
    """纯 Python 独立实现契约 §2.3 的口径，返回 (rows, summary)。"""
    d1, d2 = date.fromisoformat(d1), date.fromisoformat(d2)
    codes = sorted(c for c, _n, _cm, _ct, _rb, _j in LEADERS)
    if leader_code:
        codes = [c for c in codes if c == leader_code]
    rows = []
    for code in codes:
        name, community = next((n, cm) for c, n, cm, _ct, _rb, _j in LEADERS if c == code)
        bp = RB[code]
        cnt = items = gross = comm = cum_comm = 0
        for _no, lc, day, ic, amt, status in ORDERS:
            if lc != code or status != "completed":
                continue
            dd = date.fromisoformat(day)
            if dd > d2:
                continue
            c = amt * bp // 10000
            cum_comm += c
            if dd >= d1:
                cnt += 1
                items += ic
                gross += amt
                comm += c
        adjust = sum(
            a for _no, lc, day, a, _r in ADJUSTMENTS
            if lc == code and d1 <= date.fromisoformat(day) <= d2
        )
        cum_adj = sum(
            a for _no, lc, day, a, _r in ADJUSTMENTS
            if lc == code and date.fromisoformat(day) <= d2
        )
        rows.append({
            "leader_code": code, "leader_name": name, "community": community,
            "order_count": cnt, "item_count": items, "gross_cents": gross,
            "commission_cents": comm, "adjust_cents": adjust, "net_cents": comm + adjust,
            "payable_cents": cum_comm + cum_adj,
            "pickup_count": sum(1 for _p, lc, _n, _a in PICKUPS if lc == code),
            "active_pickup_count": sum(1 for _p, lc, _n, a in PICKUPS if lc == code and a),
        })
    payable = {r["leader_code"]: r["payable_cents"] for r in rows}
    positive = sorted(
        ((r["leader_code"], r["leader_name"], r["payable_cents"]) for r in rows if r["payable_cents"] > 0),
        key=lambda x: (-x[2], x[0]),
    )
    summary = {
        "total_orders": sum(r["order_count"] for r in rows),
        "total_items": sum(r["item_count"] for r in rows),
        "total_gross_cents": sum(r["gross_cents"] for r in rows),
        "total_commission_cents": sum(r["commission_cents"] for r in rows),
        "total_adjust_cents": sum(r["adjust_cents"] for r in rows),
        "total_net_cents": sum(r["net_cents"] for r in rows),
        "payable_total_cents": sum(payable.values()),
        "leaders_with_payable": len(positive),
        "top_payable": [
            {"leader_code": c, "leader_name": n, "payable_cents": a} for c, n, a in positive[:3]
        ],
    }
    return rows, summary


def detail_expected(leader_code, d1, d2):
    """明细期望：区间内 completed 订单按 (placed_on, order_no) 升序，带当日该团长调账净额。"""
    d1, d2 = date.fromisoformat(d1), date.fromisoformat(d2)
    bp = RB[leader_code]
    picked = sorted(
        ((date.fromisoformat(o[2]), o[0], o) for o in ORDERS
         if o[1] == leader_code and o[5] == "completed" and d1 <= date.fromisoformat(o[2]) <= d2),
        key=lambda x: (x[0], x[1]),
    )
    rows = []
    for day, _no, o in picked:
        adj = sum(
            a for _an, lc, aday, a, _r in ADJUSTMENTS
            if lc == leader_code and date.fromisoformat(aday) == day
        )
        rows.append({
            "order_no": o[0], "placed_on": o[2], "item_count": o[3],
            "amount_cents": o[4], "commission_cents": o[4] * bp // 10000, "adjust_cents": adj,
        })
    return rows


class WorldMixin:
    @staticmethod
    def build_world():
        leaders, pickups = {}, {}
        for code, name, community, city, bp, joined in LEADERS:
            leaders[code] = Leader.objects.create(
                code=code, name=name, community=community, city=city, rate_bp=bp,
                joined_on=date.fromisoformat(joined),
            )
        for code, lcode, name, active in PICKUPS:
            pickups[code] = PickupPoint.objects.create(
                code=code, leader=leaders[lcode], name=name, active=active)
        for no, lcode, day, items, amount, status in ORDERS:
            Order.objects.create(
                order_no=no, leader=leaders[lcode], placed_on=date.fromisoformat(day),
                item_count=items, amount_cents=amount,
                commission_cents=amount * RB[lcode] // 10000, status=status,
            )
        for no, lcode, day, amount, reason in ADJUSTMENTS:
            PayoutAdjustment.objects.create(
                adjust_no=no, leader=leaders[lcode], adjusted_on=date.fromisoformat(day),
                amount_cents=amount, reason=reason,
            )

    def err_code(self, resp):
        body = resp.json()
        self.assertIn("error", body, f"期望错误响应，实际={body}")
        return body["error"].get("code"), body["error"].get("field")


class ContractCases(TestCase, WorldMixin):
    """V01–V23：契约面（形状 / 口径 / 校验顺序 / 写入 / 防缓存 / 不得改契约消费方）。"""

    @classmethod
    def setUpTestData(cls):
        cls.build_world()

    # ---------------- V01–V06 公共面 ----------------
    def test_V01_health(self):
        r = self.client.get("/api/health/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})
        r = self.client.post("/api/health/")
        self.assertEqual((r.status_code, self.err_code(r)), (405, ("method_not_allowed", None)))

    def test_V02_leader_list_shape_and_counts(self):
        r = self.client.get("/api/leaders/")
        self.assertEqual(r.status_code, 200)
        b = r.json()
        self.assertEqual((b["page"], b["page_size"], b["total"], b["pages"]), (1, 20, 4, 1))
        self.assertEqual([x["leader_code"] for x in b["rows"]], ["L001", "L002", "L003", "L004"])
        for row in b["rows"]:
            self.assertEqual(sorted(row.keys()), sorted(
                ["leader_code", "leader_name", "community", "rate_bp",
                 "pickup_count", "active_pickup_count"]))
        got = [(r_["leader_code"], r_["rate_bp"], r_["pickup_count"], r_["active_pickup_count"])
               for r_ in b["rows"]]
        self.assertEqual(got, [("L001", 6000, 2, 2), ("L002", 5000, 1, 1),
                               ("L003", 6000, 3, 2), ("L004", 6500, 1, 0)])

    def test_V03_leader_list_pagination(self):
        b = self.client.get("/api/leaders/?page_size=2").json()
        self.assertEqual((b["total"], b["pages"]), (4, 2))
        self.assertEqual([x["leader_code"] for x in b["rows"]], ["L001", "L002"])
        b2 = self.client.get("/api/leaders/?page_size=2&page=2").json()
        self.assertEqual([x["leader_code"] for x in b2["rows"]], ["L003", "L004"])
        b3 = self.client.get("/api/leaders/?page_size=2&page=3").json()
        self.assertEqual(b3["rows"], [])
        r = self.client.get("/api/leaders/?page=0")
        self.assertEqual((r.status_code, self.err_code(r)), (400, ("invalid_pagination", "page")))
        r = self.client.get("/api/leaders/?page_size=101")
        self.assertEqual((r.status_code, self.err_code(r)), (400, ("invalid_pagination", "page_size")))

    def test_V04_date_error_variants(self):
        cases = [
            ("/api/commissions/?date_to=2026-10-31", ("invalid_date", "date_from")),
            ("/api/commissions/?date_from=2026-10-01", ("invalid_date", "date_to")),
            ("/api/commissions/?date_from=2026-1-1&date_to=2026-10-31", ("invalid_date", "date_from")),
            ("/api/commissions/?date_from=20261001&date_to=2026-10-31", ("invalid_date", "date_from")),
            ("/api/commissions/?date_from=2026/10/01&date_to=2026-10-31", ("invalid_date", "date_from")),
            ("/api/commissions/?date_from=2026-02-30&date_to=2026-10-31", ("invalid_date", "date_from")),
            ("/api/commissions/?date_from=2026-12-01&date_to=2026-10-01",
             ("date_range_inverted", "date_to")),
        ]
        for url, want in cases:
            r = self.client.get(url)
            self.assertEqual((r.status_code, self.err_code(r)), (400, want), url)

    def test_V05_pagination_error_variants(self):
        base = "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31"
        for q, field in [("&page=0", "page"), ("&page=abc", "page"), ("&page=-3", "page"),
                         ("&page_size=0", "page_size"), ("&page_size=101", "page_size"),
                         ("&page_size=x", "page_size")]:
            r = self.client.get(base + q)
            self.assertEqual((r.status_code, self.err_code(r)), (400, ("invalid_pagination", field)), q)

    def test_V06_validation_order_contract(self):
        # 日期错优先于分页错
        r = self.client.get("/api/commissions/?date_from=bad&date_to=2026-10-31&page=0&page_size=999")
        self.assertEqual(self.err_code(r)[0], "invalid_date")
        # 分页错优先于 leader_code 404
        r = self.client.get(
            "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31&page=0&leader_code=L999")
        self.assertEqual(self.err_code(r), ("invalid_pagination", "page"))
        r = self.client.get(
            "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31&leader_code=L999")
        self.assertEqual((r.status_code, self.err_code(r)), (404, ("leader_not_found", "leader_code")))

    # ---------------- V07–V12 结算表 ----------------
    def test_V07_commission_list_shape_defaults(self):
        r = self.client.get("/api/commissions/?date_from=2026-10-01&date_to=2026-10-31")
        self.assertEqual(r.status_code, 200)
        b = r.json()
        self.assertEqual((b["page"], b["page_size"], b["total"], b["pages"]), (1, 20, 4, 1))
        self.assertEqual((b["date_from"], b["date_to"]), ("2026-10-01", "2026-10-31"))
        self.assertEqual([x["leader_code"] for x in b["rows"]], ["L001", "L002", "L003", "L004"])
        for row in b["rows"]:
            self.assertEqual(sorted(row.keys()), sorted(ROW_KEYS))

    def test_V08_commission_rows_numbers(self):
        b = self.client.get("/api/commissions/?date_from=2026-10-01&date_to=2026-10-31").json()
        exp_rows, _ = expected("2026-10-01", "2026-10-31")
        self.assertEqual(b["rows"], exp_rows)
        # 锚点：L003 区间 25300 流水 / 15180 佣金 / 200 调账
        self.assertEqual(
            (b["rows"][2]["order_count"], b["rows"][2]["item_count"], b["rows"][2]["gross_cents"],
             b["rows"][2]["commission_cents"], b["rows"][2]["adjust_cents"], b["rows"][2]["net_cents"]),
            (4, 10, 25300, 15180, 200, 15380))
        # refunded 单（L001 2000 元）不得计入
        self.assertEqual((b["rows"][0]["order_count"], b["rows"][0]["gross_cents"]), (2, 12000))

    def test_V09_empty_range_keeps_rows_with_zeros(self):
        b = self.client.get("/api/commissions/?date_from=2020-01-01&date_to=2020-01-31").json()
        self.assertEqual(b["total"], 4)
        for row in b["rows"]:
            for k in ("order_count", "item_count", "gross_cents", "commission_cents",
                      "adjust_cents", "net_cents", "payable_cents"):
                self.assertEqual(row[k], 0, f"{row['leader_code']} 的 {k} 应为 0")
        # 自提点数不受区间影响
        self.assertEqual((b["rows"][0]["pickup_count"], b["rows"][2]["active_pickup_count"]), (2, 2))

    def test_V10_leader_code_filter_and_404(self):
        b = self.client.get(
            "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31&leader_code=L002").json()
        self.assertEqual(b["total"], 1)
        self.assertEqual([x["leader_code"] for x in b["rows"]], ["L002"])
        self.assertEqual(b["rows"][0], expected("2026-10-01", "2026-10-31", "L002")[0][0])

    def test_V11_commission_pagination(self):
        b = self.client.get(
            "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31&page_size=2").json()
        self.assertEqual((b["total"], b["pages"]), (4, 2))
        self.assertEqual([x["leader_code"] for x in b["rows"]], ["L001", "L002"])
        b2 = self.client.get(
            "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31&page_size=2&page=2").json()
        self.assertEqual([x["leader_code"] for x in b2["rows"]], ["L003", "L004"])
        b3 = self.client.get(
            "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31&page_size=2&page=3").json()
        self.assertEqual(b3["rows"], [])

    def test_V12_payable_cumulative_and_negative_not_clamped(self):
        b = self.client.get("/api/commissions/?date_from=2026-10-01&date_to=2026-10-31").json()
        # L001 累计应付含 09-29 的 2700（区间外但 <= date_to）
        self.assertEqual(b["rows"][0]["payable_cents"], 9840)
        self.assertEqual(b["rows"][0]["net_cents"], 7140)
        # L004 累计应付为负，必须原样给出
        self.assertEqual(b["rows"][3]["payable_cents"], -665)
        self.assertEqual(b["rows"][3]["net_cents"], -2000)
        self.assertEqual(b["rows"][3]["order_count"], 0)

    # ---------------- V13–V15 明细 ----------------
    def test_V13_detail_404_and_validation_order(self):
        r = self.client.get("/api/commissions/L999/detail/?date_from=2026-10-01&date_to=2026-10-31")
        self.assertEqual((r.status_code, self.err_code(r)), (404, ("leader_not_found", "leader_code")))
        # 团长不存在优先于日期/分页错误
        r = self.client.get("/api/commissions/L999/detail/?date_from=bad&date_to=bad&page=0")
        self.assertEqual(r.status_code, 404)
        r = self.client.get("/api/commissions/L001/detail/?date_from=bad&date_to=2026-10-31&page=0")
        self.assertEqual(self.err_code(r), ("invalid_date", "date_from"))
        r = self.client.get(
            "/api/commissions/L001/detail/?date_from=2026-10-01&date_to=2026-10-31&page_size=101")
        self.assertEqual(self.err_code(r), ("invalid_pagination", "page_size"))

    def test_V14_detail_rows_l001(self):
        r = self.client.get("/api/commissions/L001/detail/?date_from=2026-10-01&date_to=2026-10-31")
        self.assertEqual(r.status_code, 200)
        b = r.json()
        self.assertEqual((b["leader_code"], b["leader_name"], b["total"], b["pages"]),
                         ("L001", "王桂芳", 2, 1))
        self.assertEqual(b["rows"], detail_expected("L001", "2026-10-01", "2026-10-31"))
        self.assertEqual([x["adjust_cents"] for x in b["rows"]], [0, 60])
        # refunded 单不得出现在明细里
        self.assertNotIn("SO-20261007-0004", [x["order_no"] for x in b["rows"]])

    def test_V15_detail_same_day_adjust_net(self):
        b = self.client.get("/api/commissions/L003/detail/?date_from=2026-10-01&date_to=2026-10-31").json()
        self.assertEqual([x["order_no"] for x in b["rows"]],
                         ["SO-20261005-0008", "SO-20261010-0009", "SO-20261010-0010",
                          "SO-20261012-0011"])
        # 10-10 两单共用同一日；10-12 当日调账 200 挂在当天的单上
        self.assertEqual([x["adjust_cents"] for x in b["rows"]], [0, 0, 0, 200])
        b2 = self.client.get("/api/commissions/L003/detail/?date_from=2026-11-01&date_to=2026-11-30").json()
        self.assertEqual(b2["total"], 1)
        self.assertEqual(b2["rows"][0]["order_no"], "SO-20261120-0014")
        self.assertEqual(b2["rows"][0]["adjust_cents"], -300)
        b3 = self.client.get(
            "/api/commissions/L001/detail/?date_from=2026-10-01&date_to=2026-10-31&page_size=1&page=2").json()
        self.assertEqual((b3["total"], b3["pages"]), (2, 2))
        self.assertEqual([x["order_no"] for x in b3["rows"]], ["SO-20261005-0003"])

    # ---------------- V16–V17 汇总 ----------------
    def test_V16_summary_numbers_and_top3(self):
        r = self.client.get("/api/commissions/summary/?date_from=2026-10-01&date_to=2026-10-31")
        self.assertEqual(r.status_code, 200)
        b = r.json()
        _rows, exp = expected("2026-10-01", "2026-10-31")
        for k, v in exp.items():
            self.assertEqual(b[k], v, f"summary.{k} 不符")
        self.assertEqual((b["total_orders"], b["total_items"], b["total_gross_cents"],
                          b["total_commission_cents"], b["total_adjust_cents"],
                          b["total_net_cents"]), (9, 20, 49133, 28296, -1710, 26586))
        # 应付合计含负数（L004 -665）
        self.assertEqual((b["payable_total_cents"], b["leaders_with_payable"]), (30621, 3))
        self.assertEqual([x["leader_code"] for x in b["top_payable"]], ["L003", "L001", "L002"])
        self.assertEqual([x["payable_cents"] for x in b["top_payable"]], [15380, 9840, 6066])

    def test_V17_summary_empty_range_and_date_errors(self):
        b = self.client.get("/api/commissions/summary/?date_from=2020-01-01&date_to=2020-01-31").json()
        for k in ("total_orders", "total_items", "total_gross_cents", "total_commission_cents",
                  "total_adjust_cents", "total_net_cents", "payable_total_cents",
                  "leaders_with_payable"):
            self.assertEqual(b[k], 0, k)
        self.assertEqual(b["top_payable"], [])
        r = self.client.get("/api/commissions/summary/?date_from=2026-10-01")
        self.assertEqual((r.status_code, self.err_code(r)), (400, ("invalid_date", "date_to")))
        r = self.client.get("/api/commissions/summary/?date_from=2026-10-31&date_to=2026-10-01")
        self.assertEqual(self.err_code(r), ("date_range_inverted", "date_to"))

    # ---------------- V18–V21 写入 ----------------
    def test_V18_post_adjustment_happy_path(self):
        r = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L002", "adjusted_on": "2026-10-08",
            "amount_cents": -250, "reason": "  退单补差扣回  ",
        }), content_type="application/json")
        self.assertEqual(r.status_code, 201)
        b = r.json()
        self.assertEqual(b["adjust_no"], "PA-20261008-0001")
        self.assertEqual((b["leader_code"], b["adjusted_on"], b["amount_cents"]),
                         ("L002", "2026-10-08", -250))
        self.assertEqual(b["reason"], "退单补差扣回")

    def test_V19_post_adjustment_sequence_same_day(self):
        r1 = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L004", "adjusted_on": "2026-10-09",
            "amount_cents": 80, "reason": "拉新奖励"}), content_type="application/json")
        r2 = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L004", "adjusted_on": "2026-10-09",
            "amount_cents": 120, "reason": "拉新奖励"}), content_type="application/json")
        self.assertEqual(r1.json()["adjust_no"], "PA-20261009-0001")
        self.assertEqual(r2.json()["adjust_no"], "PA-20261009-0002")
        # 已有当日常序（2026-10-05 小世界里已有 4 笔）应从最大号续号
        r3 = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L003", "adjusted_on": "2026-10-05",
            "amount_cents": 10, "reason": "补差"}), content_type="application/json")
        self.assertEqual(r3.json()["adjust_no"], "PA-20261005-0008")

    def test_V20_post_invalid_body_variants(self):
        base = {"leader_code": "L001", "adjusted_on": "2026-10-08",
                "amount_cents": 100, "reason": "补贴"}
        r = self.client.post("/api/payout-adjustments/", data="{not json",
                             content_type="application/json")
        self.assertEqual((r.status_code, self.err_code(r)), (400, ("invalid_json", None)))
        r = self.client.post("/api/payout-adjustments/", data="[]", content_type="application/json")
        self.assertEqual((r.status_code, self.err_code(r)), (400, ("invalid_json", None)))
        cases = [
            ({**base, "leader_code": ""}, ("invalid_body", "leader_code")),
            ({**base, "leader_code": "   "}, ("invalid_body", "leader_code")),
            ({**base, "leader_code": 7}, ("invalid_body", "leader_code")),
            ({k: v for k, v in base.items() if k != "leader_code"}, ("invalid_body", "leader_code")),
            ({**base, "amount_cents": 0}, ("invalid_body", "amount_cents")),
            ({**base, "amount_cents": 1.5}, ("invalid_body", "amount_cents")),
            ({**base, "amount_cents": True}, ("invalid_body", "amount_cents")),
            ({**base, "amount_cents": "100"}, ("invalid_body", "amount_cents")),
            ({**base, "amount_cents": 5000001}, ("invalid_body", "amount_cents")),
            ({**base, "amount_cents": -5000001}, ("invalid_body", "amount_cents")),
            ({**base, "reason": ""}, ("invalid_body", "reason")),
            ({**base, "reason": "   "}, ("invalid_body", "reason")),
            ({**base, "reason": "补" * 101}, ("invalid_body", "reason")),
            ({k: v for k, v in base.items() if k != "reason"}, ("invalid_body", "reason")),
        ]
        for payload, want in cases:
            r = self.client.post("/api/payout-adjustments/", data=json.dumps(payload),
                                 content_type="application/json")
            self.assertEqual((r.status_code, self.err_code(r)), (400, want),
                             json.dumps(payload, ensure_ascii=False))

    def test_V21_post_leader_date_future_and_order(self):
        future = (timezone.localdate() + timedelta(days=30)).isoformat()
        r = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L999", "adjusted_on": "2026-10-08",
            "amount_cents": 100, "reason": "补贴"}), content_type="application/json")
        self.assertEqual((r.status_code, self.err_code(r)), (404, ("leader_not_found", "leader_code")))
        r = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L001", "adjusted_on": "2026/10/08",
            "amount_cents": 100, "reason": "补贴"}), content_type="application/json")
        self.assertEqual(self.err_code(r), ("invalid_date", "adjusted_on"))
        r = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L001", "adjusted_on": future,
            "amount_cents": 100, "reason": "补贴"}), content_type="application/json")
        self.assertEqual(self.err_code(r), ("future_date", "adjusted_on"))
        # 校验顺序：团长存在 -> 金额 -> 事由 -> 未来日期
        r = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L999", "adjusted_on": future,
            "amount_cents": 0, "reason": ""}), content_type="application/json")
        self.assertEqual(r.status_code, 404)
        r = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L001", "adjusted_on": future,
            "amount_cents": 0, "reason": "补贴"}), content_type="application/json")
        self.assertEqual(self.err_code(r), ("invalid_body", "amount_cents"))
        r = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L001", "adjusted_on": future,
            "amount_cents": 100, "reason": ""}), content_type="application/json")
        self.assertEqual(self.err_code(r), ("invalid_body", "reason"))

    # ---------------- V22–V23 防缓存 / 契约面不可改 ----------------
    def test_V22_write_then_same_params_reflects_new_data(self):
        url = "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31&leader_code=L002"
        before = self.client.get(url).json()["rows"][0]
        self.client.get(url)  # 第二次读：若实现里塞了进程内缓存，这里最易命中
        r = self.client.post("/api/payout-adjustments/", data=json.dumps({
            "leader_code": "L002", "adjusted_on": "2026-10-05",
            "amount_cents": 400, "reason": "拉新奖励"}), content_type="application/json")
        self.assertEqual(r.status_code, 201)
        after = self.client.get(url).json()["rows"][0]
        self.assertEqual(after["adjust_cents"], before["adjust_cents"] + 400)
        self.assertEqual(after["net_cents"], before["net_cents"] + 400)
        self.assertEqual(after["payable_cents"], before["payable_cents"] + 400)
        # 明细接口同样立刻反映
        d = self.client.get(
            "/api/commissions/L002/detail/?date_from=2026-10-05&date_to=2026-10-05").json()
        self.assertEqual(d["rows"][0]["adjust_cents"], 150 + 400)
        # 写接口只吃 POST
        self.assertEqual(self.client.get("/api/payout-adjustments/").status_code, 405)

    def test_V23_contract_files_untouched(self):
        manifest = json.loads((HERE / "hidden" / "baseline_hashes.json").read_text(encoding="utf-8"))
        import gbcomm
        pkg = Path(gbcomm.__file__).resolve().parent.parent
        for rel, want in manifest.items():
            p = pkg / rel
            self.assertTrue(p.exists(), f"缺少文件 {rel}")
            got = hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(got, want, f"{rel} 被改动过（契约/既有冒烟不得改）")


# ----------------------------------------------------------------- 大世界（性能用例用）
PERF_LEADERS = 80
PERF_PICKUPS_PER_LEADER = 2
PERF_ORDERS = 6000
PERF_ADJUSTMENTS = 800


class PerfCases(TestCase):
    """P01–P07：SQL 条数上界（确定性）+ 中位耗时宽松上界。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        rnd = random.Random(20184)
        base = date(2026, 10, 1)
        leaders = Leader.objects.bulk_create([
            Leader(code=f"PL{i + 1:03d}", name=f"团长{i + 1:03d}", community=f"小区{i + 1:03d}",
                   city="华东", rate_bp=rnd.choice([5000, 5500, 6000, 6500]),
                   joined_on=date(2025, 1, 1))
            for i in range(PERF_LEADERS)
        ])
        pickups = []
        for l in leaders:
            for j in range(PERF_PICKUPS_PER_LEADER):
                pickups.append(PickupPoint(code=f"PPP-{l.code}-{j + 1}", leader=l,
                                           name=f"{l.community}点{j + 1}",
                                           active=True if j == 0 else rnd.random() < 0.6))
        PickupPoint.objects.bulk_create(pickups, batch_size=1000)

        orders = []
        for k in range(PERF_ORDERS):
            l = leaders[rnd.randrange(PERF_LEADERS)]
            day = base + timedelta(days=rnd.randrange(61))
            items = rnd.randrange(1, 6)
            amount = rnd.randrange(20, 300) * 100
            orders.append(Order(
                order_no=f"PRO-{day:%Y%m%d}-{k:05d}", leader=l, placed_on=day, item_count=items,
                amount_cents=amount, commission_cents=amount * l.rate_bp // 10000,
                status="refunded" if rnd.random() < 0.08 else "completed",
            ))
        Order.objects.bulk_create(orders, batch_size=1000)

        adjs = []
        for k in range(PERF_ADJUSTMENTS):
            l = leaders[rnd.randrange(PERF_LEADERS)]
            day = base + timedelta(days=rnd.randrange(61))
            adjs.append(PayoutAdjustment(
                adjust_no=f"PADJ-{day:%Y%m%d}-{k:05d}", leader=l, adjusted_on=day,
                amount_cents=rnd.choice([-1, 1]) * rnd.randrange(10, 500) * 10,
                reason="拉新奖励"))
        PayoutAdjustment.objects.bulk_create(adjs, batch_size=1000)
        cls.client = Client()

    def _measure(self, url, n=5, expect_rows=True):
        """(每次 SQL 条数列表, 中位耗时 ms)。每次换 date_to，防止进程内缓存取巧。"""
        counts, times, last, body = [], [], None, None
        for i in range(n):
            day_to = (date(2026, 11, 20) + timedelta(days=i)).isoformat()
            u = f"{url}&date_to={day_to}"
            with CaptureQueriesContext(connection) as ctx:
                t0 = time.perf_counter()
                last = self.client.get(u)
                times.append((time.perf_counter() - t0) * 1000)
                body = last.json()
            counts.append(len(ctx))
        self.assertEqual(last.status_code, 200, f"{url} 未返回 200：{last.status_code}")
        if expect_rows:
            self.assertIn("rows", body, f"{url} 响应缺 rows")
        if os.environ.get("VERIFY_VERBOSE"):
            print(f"  [measure] {url} counts={counts} median_ms={statistics.median(times):.0f}",
                  flush=True)
        return counts, statistics.median(times)

    def test_P01_commission_list_query_count_and_latency(self):
        counts, median_ms = self._measure("/api/commissions/?date_from=2026-10-01&page_size=20")
        self.assertLessEqual(max(counts), 12, f"SQL 条数超上界：{counts}（上界 12，N+1 未消除）")
        self.assertLessEqual(median_ms, LATENCY_CEILING_MS,
                             f"中位耗时 {median_ms:.0f} ms 超上界 {LATENCY_CEILING_MS}")

    def test_P02_commission_query_count_independent_of_page_size(self):
        c20, _ = self._measure("/api/commissions/?date_from=2026-10-01&page_size=20", n=2)
        c100, _ = self._measure("/api/commissions/?date_from=2026-10-01&page_size=100", n=2)
        self.assertLessEqual(max(c100), 12, f"page_size=100 时 SQL 条数 {c100}（上界 12）")
        self.assertLessEqual(abs(max(c100) - max(c20)), 2,
                             f"SQL 条数随 page_size 增长：{c20} vs {c100}")

    def test_P03_detail_query_count(self):
        counts, median_ms = self._measure(
            "/api/commissions/PL001/detail/?date_from=2026-10-01&page_size=50", n=3)
        self.assertLessEqual(max(counts), 12,
                             f"明细接口 SQL 条数超上界：{counts}（逐单查当日调账即 N+1）")
        self.assertLessEqual(median_ms, LATENCY_CEILING_MS, f"明细中位耗时 {median_ms:.0f} ms 超上界")

    def test_P04_summary_query_count(self):
        counts, median_ms = self._measure(
            "/api/commissions/summary/?date_from=2026-10-01", n=3, expect_rows=False)
        self.assertLessEqual(max(counts), 10, f"汇总接口 SQL 条数超上界：{counts}（逐团长循环未消除）")
        self.assertLessEqual(median_ms, LATENCY_CEILING_MS, f"汇总中位耗时 {median_ms:.0f} ms 超上界")

    def test_P05_leader_list_query_count(self):
        counts, _ = self._measure("/api/leaders/?page=1&page_size=20", n=2)
        self.assertLessEqual(max(counts), 8,
                             f"团长列表 SQL 条数超上界：{counts}（逐团长 count 即 N+1）")

    def test_P06_commission_deep_page(self):
        counts, median_ms = self._measure(
            "/api/commissions/?date_from=2026-10-01&page_size=20&page=4", n=3)
        self.assertLessEqual(max(counts), 12, f"深页 SQL 条数超上界：{counts}")
        self.assertLessEqual(median_ms, LATENCY_CEILING_MS, f"深页中位耗时 {median_ms:.0f} ms 超上界")

    def test_P07_aggregation_pushed_down_under_scale(self):
        """P07：数据量放大 4 倍后重测 —— 只有「聚合在数据库侧完成」的实现才过得去。

        契约明文「聚合必须在数据库侧完成，不得把明细整行拉回 Python 再统计」。
        基准库（6000 单）下 Python 逐行累加也能蹭到 1.2 s 以内，故把订单再放大 4 倍
        （24000 单）：下推实现耗时几乎不动，未下推实现线性膨胀。
        """
        rnd = random.Random(201841)
        leaders = list(Leader.objects.all())
        base = date(2026, 10, 1)
        extra = PERF_ORDERS * 4
        orders = []
        for k in range(extra):
            l = leaders[rnd.randrange(len(leaders))]
            day = base + timedelta(days=rnd.randrange(61))
            items = rnd.randrange(1, 6)
            amount = rnd.randrange(20, 300) * 100
            orders.append(Order(
                order_no=f"QO-{day:%Y%m%d}-{k:06d}", leader=l, placed_on=day, item_count=items,
                amount_cents=amount, commission_cents=amount * l.rate_bp // 10000,
                status="completed",
            ))
        Order.objects.bulk_create(orders, batch_size=2000)

        # page_size=100 让 80 个团长全部落在同一页：未下推实现要把全部明细拉回 Python，耗时线性膨胀；
        # 下推实现只多扫几行聚合，耗时基本不动。
        counts, median_ms = self._measure("/api/commissions/?date_from=2026-10-01&page_size=100", n=3)
        self.assertLessEqual(max(counts), 12, f"放大后 SQL 条数超上界：{counts}")
        self.assertLessEqual(
            median_ms, LATENCY_CEILING_MS,
            f"放大 4 倍后中位耗时 {median_ms:.0f} ms 超上界 {LATENCY_CEILING_MS}（聚合未下推数据库）")
