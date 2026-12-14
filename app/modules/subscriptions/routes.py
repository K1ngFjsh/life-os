"""Server-rendered subscriptions and a forecast for the current selection."""
import calendar
import secrets
import sqlite3
from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from app.modules.subscriptions import repo
from app.modules.subscriptions.logic import CURRENCIES, FREQUENCIES, format_amount, occurrences
from app.web import render

router = APIRouter(prefix="/subscriptions")
PERIODS = {"30": "未来 30 天", "next": "下个月", "year": "未来 12 个月"}


def breakdown(events, field, currency):
    groups = {}
    for day, item in events:
        key = item[field]
        label = item["method"] if field == "payment" else repo.CATEGORIES[key]
        record = groups.setdefault(key, dict(key=key, label=label, count=0, minor=0))
        record["count"] += 1
        record["minor"] += item["amount_minor"]
    ranked = sorted(groups.values(), key=lambda row: row["minor"], reverse=True)
    total = sum(row["minor"] for row in ranked)
    offset = 0
    for row in ranked:
        share = row["minor"] * 100 / total
        row.update(amount=format_amount(row["minor"], currency), share=share, offset=offset)
        offset += share
    return ranked


def chart(events, currency, start, end, monthly):
    def bucket(day):
        return day.strftime("%Y-%m" if monthly else "%Y-%m-%d")

    bins = {}
    day = start
    while day <= end:
        bins.setdefault(bucket(day), dict(key=bucket(day), date=day, count=0, minor=0))
        day += timedelta(days=1)
    for day, item in events:
        bar = bins[bucket(day)]
        bar["count"] += 1
        bar["minor"] += item["amount_minor"]
    peak = max(bar["minor"] for bar in bins.values())
    unit = 10 ** (len(str(peak // 3)) - 1)
    step = ((peak + 3 * unit - 1) // (3 * unit)) * unit
    ticks = [format_amount(step * i, currency).removesuffix(".00") for i in (3, 2, 1, 0)]
    for bar in bins.values():
        bar.update(height=100 * bar["minor"] / (step * 3), amount=format_amount(bar["minor"], currency))
    return dict(code=currency, bars=list(bins.values()), count=len(events), ticks=ticks,
                services=len({item["id"] for _, item in events}),
                payment=breakdown(events, "payment", currency),
                category=breakdown(events, "category", currency))


def forecast(items, today, period):
    start, end = today, today + timedelta(days=29)
    if period == "next":
        start = today.replace(day=28) + timedelta(days=4)
        start = start.replace(day=1)
        end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
    elif period == "year":
        # This month's remaining days and the following eleven calendar months.
        end = today.replace(year=today.year + 1, day=1) - timedelta(days=1)
    totals = defaultdict(int)
    upcoming = {}
    events = []
    for item in items:
        if item["due"] is None:
            continue
        code = item["currency"]
        if code not in upcoming or item["due"] < upcoming[code]["due"]:
            upcoming[code] = item
        dates = occurrences(item["anchor_date"], item["frequency"], start, end)
        if dates:
            totals[item["currency"]] += len(dates) * item["amount_minor"]
            events.extend((day, item) for day in dates)
    events.sort(key=lambda event: event[0])
    by_currency = defaultdict(list)
    for day, item in events:
        by_currency[item["currency"]].append((day, item))
    # A yearly subscription can have no charges in the selected month.
    codes = sorted(upcoming, key=lambda code: (-len(by_currency[code]), code))
    amounts = [(code, format_amount(totals[code], code)) for code in codes]
    charts = [chart(by_currency[code], code, start, end, period == "year") if by_currency[code]
              else dict(code=code, count=0, upcoming=upcoming[code]) for code in codes]
    return dict(start=start, end=end, amounts=amounts, events=events, charts=charts)


def page(request, *, q="", payment="", frequency="", category="", status="all", period="30",
         error="", code=200, form=None, editing=None):
    today = date.today()
    items, methods = repo.snapshot(today)
    if (len(q) > 80 or status not in {"all", *repo.STATES} or period not in PERIODS
            or (payment and payment not in methods) or (frequency and frequency not in FREQUENCIES)
            or (category and category not in repo.CATEGORIES)):
        error, code = "请检查筛选条件，搜索词最多 80 字。", 400
        q, payment, frequency, category, status, period = "", "", "", "", "all", "30"
    visible = [item for item in items if q.casefold() in item["name"].casefold()
               and (not payment or item["payment"] == payment)
               and (not frequency or item["frequency"] == frequency)
               and (not category or item["category"] == category)
               and (status == "all" or status == item["status"])]
    new = dict(token=secrets.token_hex(16), currency="SGD", frequency="monthly", category="uncategorized",
               status="active", anchor=today.isoformat())
    if form and editing is None:
        new.update(form)
        new["token"] = secrets.token_hex(16)
    if form and editing is not None:
        for item in visible:
            if item["id"] == editing:
                item["draft"] = {**form, "version": item["version"]}
    projection = forecast(visible, today, period)
    amounts = dict(projection["amounts"])
    currency = request.query_params.get("currency")
    if currency not in amounts:
        currency = next(iter(amounts), None)
    return render(request, "subscriptions.html", items=visible, methods=methods, frequencies=FREQUENCIES,
                  currencies=CURRENCIES, states=repo.STATES, today=today, new=new, error=error, editing=editing,
                  status_code=code, q=q, payment=payment, frequency=frequency, status=status,
                  periods=PERIODS, period=period, categories=repo.CATEGORIES, category=category,
                  deadlines=repo.alerts(visible, today), selected_currency=currency, **projection)


@router.get("")
def index(request: Request, q: str = "", payment: str = "", frequency: str = "", category: str = "",
          status: str = "all", period: str = "30"):
    return page(request, q=q.strip(), payment=payment, frequency=frequency, category=category,
                status=status, period=period)


def _save(request, form, key):
    try:
        saved = repo.save(form, date.today(), key=key)
    except LookupError as exc:
        return page(request, error=str(exc), code=404)
    except (ValueError, repo.Conflict) as exc:
        return page(request, error=str(exc), code=409 if isinstance(exc, repo.Conflict) else 400,
                    form=form, editing=key)
    except sqlite3.Error:
        return PlainTextResponse("暂时无法保存订阅，请返回上一页重试。", status_code=503)
    return RedirectResponse(f"/subscriptions#sub-{saved}", status_code=303)


async def _submit(request, key=None):
    fields = await request.form()
    names = ("token", "version", "name", "currency", "amount", "frequency", "payment", "anchor", "status", "cancel_by")
    form = {name: str(fields.get(name, "")).strip() for name in names}
    if "category" in fields:
        form["category"] = str(fields["category"]).strip()
    return await run_in_threadpool(_save, request, form, key)


@router.post("/new")
async def create(request: Request):
    return await _submit(request)


@router.post("/{item_id}/edit")
async def edit(request: Request, item_id: str):
    if not item_id.isascii() or not item_id.isdecimal() or len(item_id) > 19 or not 1 <= int(item_id) < 2**63:
        return PlainTextResponse("找不到这项订阅。", status_code=404)
    return await _submit(request, int(item_id))
