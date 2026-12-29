from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.modules.fitness import repo as fitness
from app.modules.training import repo
from app.web import render

router = APIRouter(prefix="/training")
INPUTS = {"color": "彩色", "depth": "深度", "band": "手环"}


def _page(request: Request, error: str = "", status: int = 200):
    return render(request, "training.html", rows=repo.history(), fitness=fitness.page(date.today()), inputs=INPUTS, today=date.today(), error=error,
                  message="训练已记录。" if request.query_params.get("notice") == "created" else "", status_code=status)


@router.get("")
def index(request: Request):
    return _page(request)


@router.post("/new")
async def create(request: Request):
    form = await request.form()

    def number(name):
        text = str(form.get(name, "")).strip() or "0"
        return int(text[:9]) if text.isascii() and text.isdigit() else -1

    try:
        repo.add({"exercise": str(form.get("exercise", "")), "day": str(form.get("day", "")), "reps": number("reps"),
                  "unclear_reps": number("unclear_reps"), "note": str(form.get("note", ""))})
    except repo.TrainingError as error:
        return _page(request, str(error), 400)
    return RedirectResponse("/training?notice=created", status_code=303)
