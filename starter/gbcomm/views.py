"""社区团购团长佣金结算接口 —— 初始 workspace（starter）。

功能口径是**对的**（契约用例 V01–V23 应该全绿），性能是**错的**：
- 逐团长查订单、逐团长查调账单、逐团长数自提点；
- 明细逐单回查当日调账；
- 汇总在 Python 侧循环累加；
- 没有为结算查询补复合索引。

请把聚合下推到数据库（GROUP BY / 子查询 / annotate + Count(filter=...)）、
让 SQL 条数与行数无关，并补上必要索引。
"""
import json
from datetime import date
from math import ceil

from django.db.models import Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import Leader, Order, PayoutAdjustment, PickupPoint

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_ABS_AMOUNT = 5000000
MAX_REASON_LEN = 100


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


def _pickup_counts(leader):
    all_pp = PickupPoint.objects.filter(leader=leader)
    return all_pp.count(), all_pp.filter(active=True).count()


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
    all_leaders = list(Leader.objects.all().order_by("code"))
    total = len(all_leaders)
    offset = (page - 1) * page_size
    rows = []
    for l in all_leaders[offset:offset + page_size]:
        total_pp, active_pp = _pickup_counts(l)
        rows.append({
            "leader_code": l.code, "leader_name": l.name, "community": l.community,
            "rate_bp": l.rate_bp, "pickup_count": total_pp, "active_pickup_count": active_pp,
        })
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

    leader_code = request.GET.get("leader_code")
    if leader_code and not Leader.objects.filter(code=leader_code).exists():
        return err("leader_not_found", "leader_code", f"团长 {leader_code} 不存在", 404)

    qs = Leader.objects.all()
    if leader_code:
        qs = qs.filter(code=leader_code)
    leaders = list(qs.order_by("code"))
    total = len(leaders)
    offset = (page - 1) * page_size
    rows = []
    for l in leaders[offset:offset + page_size]:
        cnt = items = gross = comm = cum_comm = 0
        for o in Order.objects.filter(leader=l, status="completed"):
            if o.placed_on <= d2:
                cum_comm += o.commission_cents
            if d1 <= o.placed_on <= d2:
                cnt += 1
                items += o.item_count
                gross += o.amount_cents
                comm += o.commission_cents
        adjust = cum_adj = 0
        for a in PayoutAdjustment.objects.filter(leader=l):
            if a.adjusted_on <= d2:
                cum_adj += a.amount_cents
                if a.adjusted_on >= d1:
                    adjust += a.amount_cents
        total_pp, active_pp = _pickup_counts(l)
        rows.append({
            "leader_code": l.code, "leader_name": l.name, "community": l.community,
            "order_count": cnt, "item_count": items, "gross_cents": gross,
            "commission_cents": comm, "adjust_cents": adjust, "net_cents": comm + adjust,
            "payable_cents": cum_comm + cum_adj,
            "pickup_count": total_pp, "active_pickup_count": active_pp,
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

    ordered = list(
        Order.objects.filter(leader=leader, status="completed", placed_on__range=(d1, d2))
        .order_by("placed_on", "order_no")
    )
    total = len(ordered)
    offset = (page - 1) * page_size
    rows = []
    for o in ordered[offset:offset + page_size]:
        adj = PayoutAdjustment.objects.filter(leader=leader, adjusted_on=o.placed_on).aggregate(
            s=Sum("amount_cents"))["s"] or 0
        rows.append({
            "order_no": o.order_no, "placed_on": o.placed_on.isoformat(),
            "item_count": o.item_count, "amount_cents": o.amount_cents,
            "commission_cents": o.commission_cents, "adjust_cents": adj,
        })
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

    total_orders = total_items = total_gross = total_comm = 0
    for o in Order.objects.filter(status="completed", placed_on__range=(d1, d2)):
        total_orders += 1
        total_items += o.item_count
        total_gross += o.amount_cents
        total_comm += o.commission_cents
    total_adjust = 0
    for a in PayoutAdjustment.objects.filter(adjusted_on__range=(d1, d2)):
        total_adjust += a.amount_cents

    payable = []
    payable_total = 0
    for l in Leader.objects.all():
        cum_comm = 0
        for o in Order.objects.filter(leader=l, status="completed", placed_on__lte=d2):
            cum_comm += o.commission_cents
        cum_adj = 0
        for a in PayoutAdjustment.objects.filter(leader=l, adjusted_on__lte=d2):
            cum_adj += a.amount_cents
        amt = cum_comm + cum_adj
        payable_total += amt
        if amt > 0:
            payable.append((l.code, l.name, amt))
    payable.sort(key=lambda x: (-x[2], x[0]))
    return JsonResponse({
        "date_from": d1.isoformat(), "date_to": d2.isoformat(),
        "total_orders": total_orders, "total_items": total_items,
        "total_gross_cents": total_gross, "total_commission_cents": total_comm,
        "total_adjust_cents": total_adjust, "total_net_cents": total_comm + total_adjust,
        "payable_total_cents": payable_total,
        "leaders_with_payable": len(payable),
        "top_payable": [
            {"leader_code": c, "leader_name": n, "payable_cents": a} for c, n, a in payable[:3]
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
        "adjust_no": adj.adjust_no, "leader_code": leader.code,
        "adjusted_on": adj.adjusted_on.isoformat(), "amount_cents": adj.amount_cents,
        "reason": adj.reason,
    }, status=201)
