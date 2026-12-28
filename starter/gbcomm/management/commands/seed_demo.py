"""示例数据生成器：团长 / 自提点 / 订单 / 佣金调账单。

用法：
    python3 manage.py seed_demo                                     # 默认 demo 规模（8 团长 / 200 单）
    python3 manage.py seed_demo --flush --leaders 80 --orders 6000  # 基准压测规模
    python3 manage.py seed_demo --flush --leaders 80 --orders 24000
"""
import random
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction

from gbcomm.models import Leader, Order, PayoutAdjustment, PickupPoint

CITIES = ("华东", "华南", "华北", "西南", "华中")
BASE_DAY = date(2026, 10, 1)
REASONS = ("拉新奖励", "自提点运营补贴", "团购取消补差扣回", "虚假订单扣回", "开业补贴", "分成比例补差")
SURNAMES = "王李张刘陈杨黄赵周吴"


class Command(BaseCommand):
    help = "生成示例数据（确定性随机，seed 固定）"

    def add_arguments(self, parser):
        parser.add_argument("--flush", action="store_true", help="先清空四张表")
        parser.add_argument("--leaders", type=int, default=8)
        parser.add_argument("--pickups", type=int, default=2, help="每位团长的自提点数")
        parser.add_argument("--orders", type=int, default=200)
        parser.add_argument("--adjustments", type=int, default=30)
        parser.add_argument("--seed", type=int, default=20184)

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts["flush"]:
            PayoutAdjustment.objects.all().delete()
            Order.objects.all().delete()
            PickupPoint.objects.all().delete()
            Leader.objects.all().delete()

        rnd = random.Random(opts["seed"])
        n_leaders = opts["leaders"]
        leaders = Leader.objects.bulk_create([
            Leader(code=f"L{i + 1:03d}",
                   name=f"{SURNAMES[i % len(SURNAMES)]}{rnd.choice('桂丽国梅军霞强敏')}",
                   community=f"小区{i + 1:03d}", city=CITIES[i % len(CITIES)],
                   rate_bp=rnd.choice([5000, 5500, 6000, 6500]),
                   joined_on=date(2025, 1, 1) + timedelta(days=rnd.randrange(300)))
            for i in range(n_leaders)
        ])
        pickups = []
        for l in leaders:
            for j in range(opts["pickups"]):
                pickups.append(PickupPoint(
                    code=f"PP-{l.code}-{j + 1}", leader=l, name=f"{l.community}点{j + 1}",
                    active=True if j == 0 else rnd.random() < 0.6))
        PickupPoint.objects.bulk_create(pickups, batch_size=1000)

        orders = []
        for k in range(opts["orders"]):
            l = leaders[rnd.randrange(n_leaders)]
            day = BASE_DAY + timedelta(days=rnd.randrange(90))
            items = rnd.randrange(1, 6)
            amount = rnd.randrange(20, 300) * 100
            orders.append(Order(
                order_no=f"SO-{day:%Y%m%d}-{k + 1:05d}", leader=l, placed_on=day, item_count=items,
                amount_cents=amount, commission_cents=amount * l.rate_bp // 10000,
                status="refunded" if rnd.random() < 0.08 else "completed",
            ))
        Order.objects.bulk_create(orders, batch_size=1000)

        adjs, seq = [], {}
        for k in range(opts["adjustments"]):
            l = leaders[rnd.randrange(n_leaders)]
            day = BASE_DAY + timedelta(days=rnd.randrange(90))
            seq[day] = seq.get(day, 0) + 1
            adjs.append(PayoutAdjustment(
                adjust_no=f"PA-{day:%Y%m%d}-{seq[day]:04d}", leader=l, adjusted_on=day,
                amount_cents=rnd.choice([-1, 1]) * rnd.randrange(10, 500) * 10,
                reason=rnd.choice(REASONS),
            ))
        PayoutAdjustment.objects.bulk_create(adjs, batch_size=1000)

        self.stdout.write(
            f"seed_demo: leaders={len(leaders)} pickups={len(pickups)} "
            f"orders={len(orders)} adjustments={len(adjs)}"
        )
