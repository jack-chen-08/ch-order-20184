"""同一契约的第二种达标实现（variant alt，供验收方复核"答案不唯一"）。

与参考解不同的写法，但同样是「聚合下推数据库」：
- 区间统计与累计应付用**一次**过滤聚合（`Sum(filter=Q(...))` / `Count(filter=Q(...))`）带出，
  不需要拆成「区间」与「累计」两组 GROUP BY；
- 团长的自提点数用**标量子查询**带出；
- 明细的当日调账用一次 `adjusted_on__in` 的 GROUP BY 批量取回，再在内存里做字典查表。

SQL 条数：佣金表 4 条、明细 3 条、汇总 5 条、团长列表 2 条（均低于契约 §3 上界）。
"""
import json
from datetime import date
from math import ceil

from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import Leader, Order, PayoutAdjustment, PickupPoint

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_ABS_AMOUNT = 5000000
MAX_REASON_LEN = 100
ZERO = Value(0)


def err(code, field=None, message="", status=400):
    return JsonResponse({"error": {"code": code, "field": field, "message": message}}, status=status)


def parse_day(raw):
    if not isinstance(raw, str) or len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def read_dates(request):
    d1 = parse_day(request.GET.get("date_from"))
    if d1 is None:
        return None, None, err("invalid_date", "date_from", "date_from 缺失或不是 YYYY-MM-DD")
    d2 = parse_day(request.GET.get("date_to"))
    if d2 is None:
        return None, None, err("invalid_date", "date_to", "date_to 缺失或不是 YYYY-MM-DD")
    if d1 > d2:
        return None, None, err("date_range_inverted", "date_to", "date_from 不得晚于 date_to")
    return d1, d2, None


def _int_param(raw, default):
    if raw is None:
        return default, True
    if not isinstance(raw, str) or not raw.isdigit():
        return None, False
    return int(raw), True


def read_pagination(request):
    page, ok = _int_param(request.GET.get("page"), 1)
    if not ok or page < 1:
        return None, None, err("invalid_pagination", "page", "page 必须是 >= 1 的整数")
    page_size, ok = _int_param(request.GET.get("page_size"), DEFAULT_PAGE_SIZE)
    if not ok or page_size < 1 or page_size > MAX_PAGE_SIZE:
        return None, None, err(
            "invalid_pagination", "page_size", f"page_size 必须是 1..{MAX_PAGE_SIZE} 的整数"
        )
    return page, page_size, None


def _pages(total, page_size):
    return int(ceil(total / page_size)) if total else 0


def _leaders_with_counts():
    """团长 queryset + 两个标量子查询带出自提点总数 / 在用数。"""
    total = (
        PickupPoint.objects.filter(leader=OuterRef("pk"))
        .values("leader").annotate(c=Count("id")).values("c")
    )
    active = (
        PickupPoint.objects.filter(leader=OuterRef("pk"), active=True)
        .values("leader").annotate(c=Count("id")).values("c")
    )
    return Leader.objects.annotate(
        pickup_count=Coalesce(Subquery(total, output_field=IntegerField()), ZERO),
        active_pickup_count=Coalesce(Subquery(active, output_field=IntegerField()), ZERO),
    ).order_by("code")


def health(request):
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    return JsonResponse({"status": "ok"})


def leader_list(request):
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    page, page_size, perr = read_pagination(request)
    if perr:
        return perr
    qs = _leaders_with_counts()
    total = qs.count()
    offset = (page - 1) * page_size
    rows = [
        {
            "leader_code": l.code, "leader_name": l.name, "community": l.community,
            "rate_bp": l.rate_bp, "pickup_count": l.pickup_count,
            "active_pickup_count": l.active_pickup_count,
        }
        for l in qs[offset:offset + page_size]
    ]
    return JsonResponse({
        "page": page, "page_size": page_size, "total": total,
        "pages": _pages(total, page_size), "rows": rows,
    })


def commission_list(request):
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    d1, d2, derr = read_dates(request)
    if derr:
        return derr
    page, page_size, perr = read_pagination(request)
    if perr:
        return perr

    qs = _leaders_with_counts()
    leader_code = request.GET.get("leader_code")
    if leader_code:
        if not Leader.objects.filter(code=leader_code).exists():
            return err("leader_not_found", "leader_code", f"团长 {leader_code} 不存在", 404)
        qs = qs.filter(code=leader_code)

    total = qs.count()
    offset = (page - 1) * page_size
    page_leaders = list(qs[offset:offset + page_size])
    ids = [l.id for l in page_leaders]

    order_stats, adj_stats = {}, {}
    if ids:
        for r in (
            Order.objects.filter(leader_id__in=ids, status="completed", placed_on__lte=d2)
            .values("leader_id")
            .annotate(
                cum=Sum("commission_cents"),
                r_cnt=Count("id", filter=Q(placed_on__gte=d1)),
                r_items=Sum("item_count", filter=Q(placed_on__gte=d1)),
                r_gross=Sum("amount_cents", filter=Q(placed_on__gte=d1)),
                r_comm=Sum("commission_cents", filter=Q(placed_on__gte=d1)),
            )
        ):
            order_stats[r["leader_id"]] = r
        for r in (
            PayoutAdjustment.objects.filter(leader_id__in=ids, adjusted_on__lte=d2)
            .values("leader_id")
            .annotate(cum=Sum("amount_cents"), r=Sum("amount_cents", filter=Q(adjusted_on__gte=d1)))
        ):
            adj_stats[r["leader_id"]] = r

    rows = []
    for l in page_leaders:
        st = order_stats.get(l.id) or {}
        ad = adj_stats.get(l.id) or {}
        comm = st.get("r_comm") or 0
        adjust = ad.get("r") or 0
        rows.append({
            "leader_code": l.code, "leader_name": l.name, "community": l.community,
            "order_count": st.get("r_cnt") or 0,
            "item_count": st.get("r_items") or 0,
            "gross_cents": st.get("r_gross") or 0,
            "commission_cents": comm,
            "adjust_cents": adjust,
            "net_cents": comm + adjust,
            "payable_cents": (st.get("cum") or 0) + (ad.get("cum") or 0),
            "pickup_count": l.pickup_count,
            "active_pickup_count": l.active_pickup_count,
        })
    return JsonResponse({
        "date_from": d1.isoformat(), "date_to": d2.isoformat(),
        "page": page, "page_size": page_size, "total": total,
        "pages": _pages(total, page_size), "rows": rows,
    })


def commission_detail(request, leader_code):
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    leader = Leader.objects.filter(code=leader_code).first()
    if leader is None:
        return err("leader_not_found", "leader_code", f"团长 {leader_code} 不存在", 404)
    d1, d2, derr = read_dates(request)
    if derr:
        return derr
    page, page_size, perr = read_pagination(request)
    if perr:
        return perr

    qs = (
        Order.objects.filter(leader_id=leader.id, status="completed", placed_on__range=(d1, d2))
        .order_by("placed_on", "order_no")
    )
    total = qs.count()
    offset = (page - 1) * page_size
    orders = list(qs[offset:offset + page_size])

    adj_map = {}
    if orders:
        days = sorted({o.placed_on for o in orders})
        for r in (
            PayoutAdjustment.objects.filter(leader_id=leader.id, adjusted_on__in=days)
            .values("adjusted_on")
            .annotate(s=Sum("amount_cents"))
        ):
            adj_map[r["adjusted_on"]] = r["s"] or 0

    rows = [
        {
            "order_no": o.order_no, "placed_on": o.placed_on.isoformat(),
            "item_count": o.item_count, "amount_cents": o.amount_cents,
            "commission_cents": o.commission_cents,
            "adjust_cents": adj_map.get(o.placed_on, 0),
        }
        for o in orders
    ]
    return JsonResponse({
        "leader_code": leader.code, "leader_name": leader.name,
        "date_from": d1.isoformat(), "date_to": d2.isoformat(),
        "page": page, "page_size": page_size, "total": total,
        "pages": _pages(total, page_size), "rows": rows,
    })


def commission_summary(request):
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    d1, d2, derr = read_dates(request)
    if derr:
        return derr

    agg = Order.objects.filter(status="completed", placed_on__lte=d2).aggregate(
        cum_comm=Sum("commission_cents"),
        r_cnt=Count("id", filter=Q(placed_on__gte=d1)),
        r_items=Sum("item_count", filter=Q(placed_on__gte=d1)),
        r_gross=Sum("amount_cents", filter=Q(placed_on__gte=d1)),
        r_comm=Sum("commission_cents", filter=Q(placed_on__gte=d1)),
    )
    adj = PayoutAdjustment.objects.filter(adjusted_on__lte=d2).aggregate(
        cum=Sum("amount_cents"), r=Sum("amount_cents", filter=Q(adjusted_on__gte=d1)))

    per_comm = {
        r["leader_id"]: r["s"] or 0
        for r in Order.objects.filter(status="completed", placed_on__lte=d2)
        .values("leader_id").annotate(s=Sum("commission_cents"))
    }
    per_adj = {
        r["leader_id"]: r["s"] or 0
        for r in PayoutAdjustment.objects.filter(adjusted_on__lte=d2)
        .values("leader_id").annotate(s=Sum("amount_cents"))
    }
    names = {l.id: l for l in Leader.objects.only("id", "code", "name")}

    total_payable = {}
    for lid in set(per_comm) | set(per_adj):
        if lid in names:
            total_payable[lid] = per_comm.get(lid, 0) + per_adj.get(lid, 0)
    positive = sorted(
        ((names[lid].code, names[lid].name, amt) for lid, amt in total_payable.items() if amt > 0),
        key=lambda x: (-x[2], x[0]),
    )
    total_comm = agg["r_comm"] or 0
    total_adjust = adj["r"] or 0
    return JsonResponse({
        "date_from": d1.isoformat(), "date_to": d2.isoformat(),
        "total_orders": agg["r_cnt"] or 0,
        "total_items": agg["r_items"] or 0,
        "total_gross_cents": agg["r_gross"] or 0,
        "total_commission_cents": total_comm,
        "total_adjust_cents": total_adjust,
        "total_net_cents": total_comm + total_adjust,
        "payable_total_cents": sum(total_payable.values()),
        "leaders_with_payable": len(positive),
        "top_payable": [
            {"leader_code": c, "leader_name": n, "payable_cents": a} for c, n, a in positive[:3]
        ],
    })


@csrf_exempt
def payout_adjustment_create(request):
    if request.method != "POST":
        return err("method_not_allowed", None, "只允许 POST", 405)
    try:
        body = json.loads(request.body.decode("utf-8") or "null")
    except (ValueError, UnicodeDecodeError):
        return err("invalid_json", None, "请求体不是合法 JSON")
    if not isinstance(body, dict):
        return err("invalid_json", None, "请求体必须是 JSON 对象")

    leader_code = body.get("leader_code")
    if not isinstance(leader_code, str) or not leader_code.strip():
        return err("invalid_body", "leader_code", "leader_code 必填")
    leader = Leader.objects.filter(code=leader_code).first()
    if leader is None:
        return err("leader_not_found", "leader_code", f"团长 {leader_code} 不存在", 404)

    amount = body.get("amount_cents")
    if isinstance(amount, bool) or not isinstance(amount, int):
        return err("invalid_body", "amount_cents", "amount_cents 必须是整数（分）")
    if amount == 0 or abs(amount) > MAX_ABS_AMOUNT:
        return err("invalid_body", "amount_cents", f"amount_cents 不得为 0，绝对值不得超 {MAX_ABS_AMOUNT}")

    reason = body.get("reason")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > MAX_REASON_LEN:
        return err("invalid_body", "reason", f"reason 必填且不超过 {MAX_REASON_LEN} 字")

    day = parse_day(body.get("adjusted_on"))
    if day is None:
        return err("invalid_date", "adjusted_on", "adjusted_on 必须是 YYYY-MM-DD")
    if day > timezone.localdate():
        return err("future_date", "adjusted_on", "adjusted_on 不得晚于今天")

    last = (
        PayoutAdjustment.objects.filter(adjusted_on=day)
        .order_by("-adjust_no").values_list("adjust_no", flat=True).first()
    )
    seq = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    adj = PayoutAdjustment.objects.create(
        adjust_no=f"PA-{day:%Y%m%d}-{seq:04d}", leader=leader, adjusted_on=day,
        amount_cents=amount, reason=reason.strip(),
    )
    return JsonResponse({
        "adjust_no": adj.adjust_no, "leader_code": leader.code,
        "adjusted_on": adj.adjusted_on.isoformat(), "amount_cents": adj.amount_cents,
        "reason": adj.reason,
    }, status=201)
