# 开发与分享 LIFE-OS 模块

简体中文 | [English](modules.en.md) · [贡献指南](../CONTRIBUTING.md)

LIFE-OS 内置七个基础模块。你可以在自己的分支上增加第八个模块，也可以把通用功能提交给社区。当前版本通过源码接入模块。以后计划支持按需挂载自己或社区开发的模块。

下例在首页加一张「新年倒计时」卡片。点击卡片可以查看距下一个元旦还有多少天。计算使用服务器本地日期，无需新建数据表或连接外部服务。演示可以直接试用，私人实例沿用现有登录校验。

## 1. 添加计算逻辑和页面

在仓库根目录创建 `app/modules/newyear/`。这里的 `newyear` 同时作为 Python 目录名、网址首段、导航标识和首页卡片的键。给自己的模块选择一个唯一的小写标识，避开 `static`、`setup`、`login` 和 `logout`。

新建 `app/modules/newyear/logic.py`。

```python
from datetime import date


def days_left(today: date) -> int:
    return (date(today.year + 1, 1, 1) - today).days
```

新建 `app/modules/newyear/routes.py`，导出名为 `router` 的路由器。

```python
from datetime import date

from fastapi import APIRouter, Request

from app.modules.newyear.logic import days_left
from app.web import render

router = APIRouter(prefix="/newyear")


@router.get("")
def index(request: Request):
    today = date.today()
    return render(request, "newyear.html", year=today.year + 1, days=days_left(today))
```

新建 `app/templates/newyear.html`。继承公共模板即可使用现有导航和样式。

```html
{% extends "base.html" %}
{% block title %}新年倒计时{% endblock %}
{% block content %}
<h1>新年倒计时</h1>
<section class="card">
  <p>距离 {{ year }} 年 1 月 1 日还有 {{ days }} 天。</p>
  <a href="/">返回总览</a>
</section>
{% endblock %}
```

## 2. 接入导航和首页

在 [app/web.py](../app/web.py) 的 `MODULES` 元组末尾、右括号之前加一项。`create_app()` 会按标识导入 `app.modules.newyear.routes` 并注册 `router`。

```python
    ("newyear", "新年倒计时"),
```

在 [app/main.py](../app/main.py) 的导入区加一行。

```python
from app.modules.newyear.logic import days_left
```

在同一文件 `_dashboard()` 的 `tiles` 字典中加一项。首页会为每个导航标识读取对应的卡片。

```python
        "newyear": Tile(days_left(today), "天", "距离下一个元旦"),
```

在 [home.html](../app/templates/home.html) 中把 `aria-label="七个模块"` 改为 `aria-label="模块导航"`，让屏幕阅读器读出准确的名称。

在 [icons.html](../app/templates/icons.html) 的 `icon` 宏里，把下列分支插到 `{% endif %}` 前。

```html
{% elif name == 'newyear' %}
<rect x="3" y="5" width="18" height="16" rx="2"/>
<path d="M7 3v4m10-4v4M3 10h18m-11 5 2-1v4"/>
```

把主题色加入 [site.css](../app/static/site.css) 中其他模块的配色旁。

```css
[data-module="newyear"] { --accent: #375678; --tint: #e6eef7; }
```

## 3. 验证倒计时和访问权限

新建 `web_tests/test_newyear.py`。测试覆盖闰年、年末、首页卡片、模块页面和新私人实例的认领入口。

```python
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.instance import open_instance
from app.main import create_app
from app.modules.newyear.logic import days_left


class NewYearTests(unittest.TestCase):
    def test_calendar_boundaries(self):
        self.assertEqual(days_left(date(2028, 1, 1)), 366)
        self.assertEqual(days_left(date(2028, 12, 31)), 1)

    def test_demo_and_private_access(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            demo = open_instance(root / "demo", "demo")
            with TestClient(create_app(demo), base_url=demo.url) as client:
                self.assertIn('href="/newyear"', client.get("/").text)
                self.assertIn("距离下一个元旦", client.get("/").text)
                page = client.get("/newyear")
                self.assertEqual(page.status_code, 200)
                self.assertIn("年 1 月 1 日还有", page.text)

            private = open_instance(root / "private", "private")
            with TestClient(create_app(private), base_url=private.url) as client:
                response = client.get("/newyear", follow_redirects=False)
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers["location"], "/setup")
```

在仓库根目录依次运行以下命令。

```bash
uv sync --locked
uv run --locked python -B -m unittest discover -s web_tests -p test_newyear.py -v
uv run --locked python -I -S -B tools/check_offline.py
uv run --locked python -B -m unittest discover -s web_tests -v
uv run --locked python -m app.server demo
```

前两项示例测试应当通过。打开终端输出的地址，点击总览上的「新年倒计时」，核对卡片和详情页的天数，再点击「返回总览」。用窄屏复查导航，按 `Ctrl+C` 退出演示。

## 4. 为有数据的模块准备 PR

- **读写边界**　在模块的 `repo.py` 中通过 `app.db.get_connection()` 访问当前实例。使用参数化 SQL。同一次操作的相关写入放在同一事务中。需要让几个 `repo.py` 函数一起成功或一起撤销时，把它们放进 `with db.transaction():`。表单使用 POST 和 `{{ csrf_field(request) }}`，并在服务端校验输入。参考[提醒路由](../app/modules/remind/routes.py)和[提醒模板](../app/templates/remind.html)。
- **建表和升级**　在模块下添加 `schema.sql`，再把标识加入 [app/instance.py](../app/instance.py) 和 [tests/test_storage.py](../tests/test_storage.py) 各自的 `MODULES`。启动时只有新实例执行初始化建表。已有实例需要单独的迁移步骤。如果记录要出现在知识图谱里，在 [links/schema.sql](../app/modules/links/schema.sql) 和 [backfill.sql](../app/modules/links/backfill.sql) 里照已有的表加上触发器和补录。用虚构旧库验证升级、重复执行、失败回退和备份恢复。为新演示添加虚构记录时，使用 [seed_demo()](../app/demo_data.py) 收到的连接。
- **权限和外部连接**　用两个临时实例验证数据隔离。为未登录访问、缺少 CSRF 令牌和无效输入补测试。可选外部服务默认关闭，演示与测试使用本地替身。说明启用后会发送哪些字段、发往哪里。
- **提交和复用**　在 PR 中写明模块用途、兼容版本、所用数据、第三方素材授权、验证命令及结果。截图从全新虚构演示中截取。采用社区代码前，先在自己的分支审查读写路径、依赖和迁移，用临时实例走通场景，再备份和升级私人实例。
