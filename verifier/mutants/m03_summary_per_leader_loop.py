"""MUTANT commission_summary 逐团长循环聚合（N+1）

由参考解 views.py 定点改动生成的变异体，仅用于验证判分器有牙。
"""

"""社区团购团长佣金结算接口 —— 参考解（聚合全部下推数据库）。

要点：
1. 区间统计 / 累计应付 / 调账净额各用一条 GROUP BY 聚合一次性算出整页团长，
   SQL 条数与 page_size、团长数无关（常量 6 条左右）；
2. 团长列表的自提点数（总数 / 在用数）用 annotate + Count(distinct=True, filter=...) 一次带出；
3. 明细的「当日调账净额」用相关子查询（Subquery）带出，不逐单回查；
4. 聚合一律在数据库侧做完，不把明细整行拉回 Python 累加；不做进程内缓存。
"""
import json
from datetime import date
from math import ceil

from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import Leader, Order, PayoutAdjustment

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_ABS_AMOUNT = 5000000
MAX_REASON_LEN = 100
ZERO = Value(0)


def err(code, field=None, message="", status=400):
    return JsonResponse({"error": {"code": code, "field": field, "message": message}}, status=status)


def parse_day(raw):
    """严格 YYYY-MM-DD；其余一律视为非法日期。"""
    if not isinstance(raw, str) or len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def read_dates(request):
    """按 date_from -> date_to -> 区间倒置 的顺序校验。返回 (d1, d2, err_response)。"""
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


def _sum_by_leader(qs, field):
    """{leader_id: sum}；一条 GROUP BY 查询。"""
    rows = qs.values("leader_id").annotate(s=Sum(field))
    return {r["leader_id"]: (r["s"] or 0) for r in rows}


def _leader_qs(filter_code=None):
    qs = Leader.objects.annotate(
        pickup_count=Count("pickup_points", distinct=True),
        active_pickup_count=Count("pickup_points", filter=Q(pickup_points__active=True), distinct=True),
    ).order_by("code")
    if filter_code:
        qs = qs.filter(code=filter_code)
    return qs


def health(request):
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    return JsonResponse({"status": "ok"})


def leader_list(request):
    """团长列表：带自提点总数与在用数（一次查询带出，常量条数）。"""
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    page, page_size, perr = read_pagination(request)
    if perr:
        return perr
    qs = _leader_qs()
    total = qs.count()
    offset = (page - 1) * page_size
    rows = [
        {
            "leader_code": l.code,
            "leader_name": l.name,
            "community": l.community,
            "rate_bp": l.rate_bp,
            "pickup_count": l.pickup_count,
            "active_pickup_count": l.active_pickup_count,
        }
        for l in qs[offset:offset + page_size]
    ]
    return JsonResponse({
        "page": page, "page_size": page_size, "total": total,
        "pages": _pages(total, page_size), "rows": rows,
    })


def commission_list(request):
    """团长佣金结算表（逐团长一行）。"""
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    d1, d2, derr = read_dates(request)
    if derr:
        return derr
    page, page_size, perr = read_pagination(request)
    if perr:
        return perr

    leader_code = request.GET.get("leader_code")
    if leader_code and not Leader.objects.filter(code=leader_code).exists():
        return err("leader_not_found", "leader_code", f"团长 {leader_code} 不存在", 404)

    qs = _leader_qs(leader_code or None)
    total = qs.count()
    offset = (page - 1) * page_size
    page_leaders = list(qs[offset:offset + page_size])
    ids = [l.id for l in page_leaders]

    stats, cum_comm, adj_range, adj_cum = {}, {}, {}, {}
    if ids:
        for r in (
            Order.objects.filter(status="completed", placed_on__range=(d1, d2), leader_id__in=ids)
            .values("leader_id")
            .annotate(j_count=Count("id"), j_items=Sum("item_count"),
                      j_gross=Sum("amount_cents"), j_comm=Sum("commission_cents"))
        ):
            stats[r["leader_id"]] = r
        cum_comm = _sum_by_leader(
            Order.objects.filter(status="completed", placed_on__lte=d2, leader_id__in=ids),
            "commission_cents",
        )
        adj_range = _sum_by_leader(
            PayoutAdjustment.objects.filter(adjusted_on__range=(d1, d2), leader_id__in=ids),
            "amount_cents",
        )
        adj_cum = _sum_by_leader(
            PayoutAdjustment.objects.filter(adjusted_on__lte=d2, leader_id__in=ids),
            "amount_cents",
        )

    rows = []
    for l in page_leaders:
        st = stats.get(l.id) or {}
        comm = st.get("j_comm") or 0
        adjust = adj_range.get(l.id, 0)
        rows.append({
            "leader_code": l.code,
            "leader_name": l.name,
            "community": l.community,
            "order_count": st.get("j_count") or 0,
            "item_count": st.get("j_items") or 0,
            "gross_cents": st.get("j_gross") or 0,
            "commission_cents": comm,
            "adjust_cents": adjust,
            "net_cents": comm + adjust,
            "payable_cents": cum_comm.get(l.id, 0) + adj_cum.get(l.id, 0),
            "pickup_count": l.pickup_count,
            "active_pickup_count": l.active_pickup_count,
        })
    return JsonResponse({
        "date_from": d1.isoformat(), "date_to": d2.isoformat(),
        "page": page, "page_size": page_size, "total": total,
        "pages": _pages(total, page_size), "rows": rows,
    })


def commission_detail(request, leader_code):
    """团长逐单明细（已完成订单，按 placed_on, order_no 升序）。"""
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

    day_adj = (
        PayoutAdjustment.objects.filter(leader_id=OuterRef("leader_id"), adjusted_on=OuterRef("placed_on"))
        .values("leader_id")
        .annotate(s=Sum("amount_cents"))
        .values("s")
    )
    qs = (
        Order.objects.filter(leader_id=leader.id, status="completed", placed_on__range=(d1, d2))
        .annotate(adj_cents=Coalesce(Subquery(day_adj, output_field=IntegerField()), ZERO))
        .order_by("placed_on", "order_no")
    )
    total = qs.count()
    offset = (page - 1) * page_size
    rows = [
        {
            "order_no": o.order_no,
            "placed_on": o.placed_on.isoformat(),
            "item_count": o.item_count,
            "amount_cents": o.amount_cents,
            "commission_cents": o.commission_cents,
            "adjust_cents": o.adj_cents,
        }
        for o in qs[offset:offset + page_size]
    ]
    return JsonResponse({
        "leader_code": leader.code, "leader_name": leader.name,
        "date_from": d1.isoformat(), "date_to": d2.isoformat(),
        "page": page, "page_size": page_size, "total": total,
        "pages": _pages(total, page_size), "rows": rows,
    })


def commission_summary(request):
    """区间汇总 + 累计应付 Top3。"""
    if request.method != "GET":
        return err("method_not_allowed", None, "只允许 GET", 405)
    d1, d2, derr = read_dates(request)
    if derr:
        return derr

    agg = Order.objects.filter(status="completed", placed_on__range=(d1, d2)).aggregate(
        j_count=Count("id"), j_items=Sum("item_count"),
        j_gross=Sum("amount_cents"), j_comm=Sum("commission_cents"),
    )
    adj_total = PayoutAdjustment.objects.filter(adjusted_on__range=(d1, d2)).aggregate(
        s=Sum("amount_cents")
    )["s"] or 0

    # MUTANT: 逐团长循环聚合累计应付（N+1，SQL 条数随团长数增长）
    cum_comm, cum_adj = {}, {}
    for _l in Leader.objects.all():
        cum_comm[_l.id] = Order.objects.filter(
            status="completed", placed_on__lte=d2, leader_id=_l.id
        ).aggregate(s=Sum("commission_cents"))["s"] or 0
        cum_adj[_l.id] = PayoutAdjustment.objects.filter(
            adjusted_on__lte=d2, leader_id=_l.id
        ).aggregate(s=Sum("amount_cents"))["s"] or 0
    leaders = {l.id: l for l in Leader.objects.only("id", "code", "name")}

    payable = {}
    for lid in set(cum_comm) | set(cum_adj):
        if lid in leaders:
            payable[lid] = cum_comm.get(lid, 0) + cum_adj.get(lid, 0)
    with_payable = sorted(
        ((leaders[lid].code, leaders[lid].name, amt) for lid, amt in payable.items() if amt > 0),
        key=lambda x: (-x[2], x[0]),
    )

    total_comm = agg["j_comm"] or 0
    return JsonResponse({
        "date_from": d1.isoformat(), "date_to": d2.isoformat(),
        "total_orders": agg["j_count"] or 0,
        "total_items": agg["j_items"] or 0,
        "total_gross_cents": agg["j_gross"] or 0,
        "total_commission_cents": total_comm,
        "total_adjust_cents": adj_total,
        "total_net_cents": total_comm + adj_total,
        "payable_total_cents": sum(payable.values()),
        "leaders_with_payable": len(with_payable),
        "top_payable": [
            {"leader_code": c, "leader_name": n, "payable_cents": a} for c, n, a in with_payable[:3]
        ],
    })


@csrf_exempt
def payout_adjustment_create(request):
    """录入一笔佣金调账单。校验顺序：JSON -> leader -> 金额 -> 事由 -> 日期格式 -> 未来日期。"""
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
        .order_by("-adjust_no")
        .values_list("adjust_no", flat=True)
        .first()
    )
    seq = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    adj = PayoutAdjustment.objects.create(
        adjust_no=f"PA-{day:%Y%m%d}-{seq:04d}", leader=leader, adjusted_on=day,
        amount_cents=amount, reason=reason.strip(),
    )
    return JsonResponse({
        "adjust_no": adj.adjust_no,
        "leader_code": leader.code,
        "adjusted_on": adj.adjusted_on.isoformat(),
        "amount_cents": adj.amount_cents,
        "reason": adj.reason,
    }, status=201)
