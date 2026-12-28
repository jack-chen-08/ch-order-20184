"""社区团购团长佣金结算 —— 数据模型（4 张表，表名用 Django 默认命名）。

口径约定（与 docs/接口契约.md 一致）：
- Leader.rate_bp：团长佣金基点（万分比）。6000 = 团长拿流水 60%。
- Order.commission_cents：该单应付团长的佣金，下单时算好落库：
  commission_cents = amount_cents * leader.rate_bp // 10000（向下取整），结算接口只做汇总、不重算。
- Order.status：completed(已完成) / refunded(已退款)。只有 completed 参与结算。
- PayoutAdjustment.amount_cents：调账单金额，有符号（正=补给团长，负=从佣金扣回）。
"""
from django.db import models


class Leader(models.Model):
    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=64)
    community = models.CharField(max_length=64)
    city = models.CharField(max_length=32)
    rate_bp = models.PositiveSmallIntegerField()
    joined_on = models.DateField()

    class Meta:
        ordering = ["code"]


class PickupPoint(models.Model):
    code = models.CharField(max_length=24, unique=True)
    leader = models.ForeignKey(Leader, on_delete=models.CASCADE, related_name="pickup_points")
    name = models.CharField(max_length=64)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]


class Order(models.Model):
    STATUS_COMPLETED = "completed"
    STATUS_REFUNDED = "refunded"
    STATUS_CHOICES = ((STATUS_COMPLETED, "已完成"), (STATUS_REFUNDED, "已退款"))

    order_no = models.CharField(max_length=32, unique=True)
    leader = models.ForeignKey(Leader, on_delete=models.CASCADE, related_name="orders")
    placed_on = models.DateField()
    item_count = models.PositiveSmallIntegerField()
    amount_cents = models.IntegerField()
    commission_cents = models.IntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_COMPLETED)

    class Meta:
        ordering = ["order_no"]


class PayoutAdjustment(models.Model):
    adjust_no = models.CharField(max_length=32, unique=True)
    leader = models.ForeignKey(Leader, on_delete=models.CASCADE, related_name="adjustments")
    adjusted_on = models.DateField()
    amount_cents = models.IntegerField()
    reason = models.CharField(max_length=100)

    class Meta:
        ordering = ["adjust_no"]
