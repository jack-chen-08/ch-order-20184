"""冒烟测试：不涉及性能，只看接口形状与口径是否对。

初始 workspace（starter）与参考解都必须跑绿这 5 条 —— 它们只描述"应该是什么"，
不提示"怎么才算快"。
"""
import json
from datetime import date, timedelta

from django.test import TestCase

from .models import Leader, Order, PayoutAdjustment, PickupPoint


class SmokeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        l1 = Leader.objects.create(code="L001", name="王桂芳", community="阳光小区",
                                   city="华东", rate_bp=6000, joined_on=date(2025, 1, 5))
        l2 = Leader.objects.create(code="L002", name="张丽", community="幸福里",
                                   city="华南", rate_bp=5000, joined_on=date(2025, 2, 20))
        PickupPoint.objects.create(code="PP-L001-1", leader=l1, name="阳光小区东门", active=True)
        PickupPoint.objects.create(code="PP-L001-2", leader=l1, name="阳光小区西门", active=True)
        PickupPoint.objects.create(code="PP-L002-1", leader=l2, name="幸福里北门", active=False)
        Order.objects.create(order_no="SO-20261005-0001", leader=l1, placed_on=date(2026, 10, 5),
                             item_count=2, amount_cents=1000, commission_cents=600,
                             status="completed")
        Order.objects.create(order_no="SO-20261006-0002", leader=l1, placed_on=date(2026, 10, 6),
                             item_count=1, amount_cents=500, commission_cents=300,
                             status="refunded")
        PayoutAdjustment.objects.create(adjust_no="PA-20261005-0001", leader=l1,
                                        adjusted_on=date(2026, 10, 5), amount_cents=-100,
                                        reason="虚假订单扣回")
        cls.l2 = l2

    def test_health(self):
        r = self.client.get("/api/health/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})

    def test_leader_list_shape(self):
        r = self.client.get("/api/leaders/")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual((body["total"], body["pages"]), (2, 1))
        row = body["rows"][0]
        self.assertEqual(
            (row["leader_code"], row["rate_bp"], row["pickup_count"], row["active_pickup_count"]),
            ("L001", 6000, 2, 2))

    def test_commission_row(self):
        r = self.client.get("/api/commissions/?date_from=2026-10-01&date_to=2026-10-31")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual((body["total"], body["pages"]), (2, 1))
        row = body["rows"][0]
        self.assertEqual(row["leader_code"], "L001")
        self.assertEqual((row["order_count"], row["item_count"]), (1, 2))
        self.assertEqual((row["gross_cents"], row["commission_cents"], row["adjust_cents"]),
                         (1000, 600, -100))
        self.assertEqual((row["net_cents"], row["payable_cents"]), (500, 500))
        self.assertEqual((row["pickup_count"], row["active_pickup_count"]), (2, 2))
        # 第二家团长区间内没有任何订单与调账，但行必须仍然给出（全 0）
        row2 = body["rows"][1]
        self.assertEqual((row2["leader_code"], row2["net_cents"], row2["payable_cents"]),
                         ("L002", 0, 0))
        self.assertEqual((row2["pickup_count"], row2["active_pickup_count"]), (1, 0))

    def test_invalid_date_and_pagination(self):
        self.assertEqual(
            self.client.get("/api/commissions/?date_from=2026-10-01").json()["error"]["code"],
            "invalid_date",
        )
        self.assertEqual(
            self.client.get(
                "/api/commissions/?date_from=2026-10-01&date_to=2026-10-31&page=0"
            ).json()["error"]["code"],
            "invalid_pagination",
        )

    def test_post_adjustment(self):
        day = date.today() - timedelta(days=1)
        r = self.client.post(
            "/api/payout-adjustments/",
            data=json.dumps({
                "leader_code": "L002", "adjusted_on": day.isoformat(),
                "amount_cents": 250, "reason": "拉新奖励",
            }),
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 201)
        body = r.json()
        self.assertEqual(body["adjust_no"], f"PA-{day:%Y%m%d}-0001")
        self.assertEqual((body["leader_code"], body["amount_cents"]), ("L002", 250))
