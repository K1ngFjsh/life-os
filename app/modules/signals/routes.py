from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.modules.signals import repo
from app.web import render

router = APIRouter(prefix="/signals")
MESSAGES = {
    "recorded": "已保存该日信号。", "same": "记录与已有数据相同。",
    "date": "请填写有效的记录日期。", "exposure": "请选择持有或空仓。",
    "number": "测量值须为有限数字，未知值请留空。",
}


def _close_chart(history):
    """Map saved closing values to date-proportional points, breaking lines at missing values."""
    rows = list(reversed(history))
    values = [row["close"] for row in rows if row["close"] is not None]
    if len(values) < 2:
        return None
    first, last = (date.fromisoformat(rows[i]["date"]) for i in (0, -1))
    scale = max(abs(min(values)), abs(max(values))) or 1
    low, high = min(values) / scale, max(values) / scale
    points, segments, current = [], [], []
    for row in rows:
        if row["close"] is None:
            if current:
                segments.append(" ".join(current))
                current = []
            continue
        x = 4 + 792 * (date.fromisoformat(row["date"]) - first).days / (last - first).days
        y = 51 if high == low else 95 - 88 * (row["close"] / scale - low) / (high - low)
        points.append((round(x, 2), round(y, 2)))
        current.append(f"{x:.2f},{y:.2f}")
    if current:
        segments.append(" ".join(current))
    return {"points": points, "segments": segments, "start": first, "end": last,
            "low": min(values), "high": max(values)}


@router.get("")
def index(request: Request):
    history = repo.history()
    return render(request, "signals.html", history=history, chart=_close_chart(history), today=date.today(),
                  message=MESSAGES.get(request.query_params.get("notice")))


@router.post("/record")
async def record(request: Request):
    form = await request.form()
    try:
        day = date.fromisoformat(str(form.get("date", "")))
    except ValueError:
        notice = "date"
    else:
        exposure = form.get("exposure")
        if exposure not in ("0", "1"):
            notice = "exposure"
        else:
            try:
                numbers = []
                for field in ("close", "sma200", "flip_level"):
                    value = str(form.get(field, "")).strip()
                    numbers.append(float(value) if value else None)
                changed = repo.record_day(repo.Day(day, int(exposure), *numbers))
            except (OverflowError, ValueError):
                notice = "number"
            else:
                notice = "recorded" if changed else "same"
    return RedirectResponse("/signals?notice=" + notice, status_code=303)
