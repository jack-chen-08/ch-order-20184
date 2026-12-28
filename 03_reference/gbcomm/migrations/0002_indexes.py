"""补齐性能索引（参考解新增）。

starter 里只有 Django 自动建的普通索引（外键 + 唯一键）；这里按查询形态补 5 个复合索引：
- 结算表：按 leader + status + placed_on 过滤并聚合；
- 汇总：按 status + placed_on 全表分组；
- 调账单：按 leader + adjusted_on 与 adjusted_on 过滤；
- 自提点：按 leader + active 统计在用数。
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gbcomm", "0001_initial"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="order",
            index=models.Index(fields=["leader", "status", "placed_on"],
                               name="gbord_leader_status_day_idx"),
        ),
        migrations.AddIndex(
            model_name="order",
            index=models.Index(fields=["status", "placed_on", "leader"],
                               name="gbord_status_day_leader_idx"),
        ),
        migrations.AddIndex(
            model_name="payoutadjustment",
            index=models.Index(fields=["leader", "adjusted_on"], name="gbadj_leader_day_idx"),
        ),
        migrations.AddIndex(
            model_name="payoutadjustment",
            index=models.Index(fields=["adjusted_on", "leader"], name="gbadj_day_leader_idx"),
        ),
        migrations.AddIndex(
            model_name="pickuppoint",
            index=models.Index(fields=["leader", "active"], name="gbpp_leader_active_idx"),
        ),
    ]
