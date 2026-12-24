from datetime import date, datetime

from fastapi import APIRouter, Request

from app.modules.approvals import repo
from app.web import render

router = APIRouter(prefix="/approvals")
VERBS = {
    "read": "查询", "search": "搜索", "draft": "起草", "add_note": "记笔记", "add_event": "加日程",
    "run_test": "跑测试", "book": "预订", "pay": "付款", "transfer": "转账", "delete": "删除", "send": "发送",
    "publish": "公开", "grant_access": "授权", "run_command": "运行命令", "open_camera": "打开相机",
    "edit_file": "改文件", "use_tool": "使用工具",
}
DECISIONS = {"approved": "同意", "rejected": "拒绝", "expired": "过期作废", "withdrawn": "AI 撤回"}
PAGE = 200


def _day(value):
    try:
        day = date.fromisoformat(value or "")
    except ValueError:
        return None
    return day if 1971 <= day.year <= 9990 else None


@router.get("")
def index(request: Request):
    query = request.query_params
    agent, verb = query.get("agent", ""), query.get("verb", "")
    first, last = _day(query.get("from")), _day(query.get("to"))
    rows = repo.search(agent, verb, first, last, PAGE + 1)
    for row in rows:
        row["when"] = datetime.fromtimestamp(row["at"] / 1000)
    count, broken = repo.verify()
    agents, verbs = repo.choices()
    return render(request, "approvals.html", rows=rows[:PAGE], more=len(rows) > PAGE, count=count, broken=broken,
                  agents=agents, verbs=verbs, agent=agent, verb=verb, first=first, last=last,
                  verb_names=VERBS, decisions=DECISIONS)
