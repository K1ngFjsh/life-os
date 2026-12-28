# Build and share a LIFE-OS module

[简体中文](modules.md) | English · [Contributing guide](../CONTRIBUTING.en.md)

LIFE-OS ships with seven starter modules. Add an eighth on your own branch, or contribute a reusable module through a pull request. Today, you integrate modules by editing the source. The roadmap includes mounting personal and community modules on demand.

This example adds a New Year countdown tile to the dashboard. Select it to see the number of days until January 1. It uses the server’s local date and requires no new tables or external services. Try it directly in the demo. The private instance uses its usual login checks. The labels match the Chinese interface.

## 1. Add the calculation and page

Create `app/modules/newyear/` at the repository root. The name `newyear` is the Python directory, first URL segment, navigation identifier, and dashboard key. For your own module, choose a unique lowercase identifier. Reserve `static`, `setup`, `login`, and `logout` for the application.

Create `app/modules/newyear/logic.py`.

```python
from datetime import date


def days_left(today: date) -> int:
    return (date(today.year + 1, 1, 1) - today).days
```

Create `app/modules/newyear/routes.py` and expose a router named `router`.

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

Create `app/templates/newyear.html`. Extend the base template to reuse navigation and styles.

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

## 2. Connect navigation and the dashboard

Add this entry before the closing parenthesis of the `MODULES` tuple in [app/web.py](../app/web.py). The application factory `create_app()` uses this identifier to import `app.modules.newyear.routes` and register `router`.

```python
    ("newyear", "新年倒计时"),
```

Add this import to [app/main.py](../app/main.py).

```python
from app.modules.newyear.logic import days_left
```

In that file, add an entry to the `tiles` dictionary in `_dashboard()`. The dashboard looks up a tile for every navigation identifier.

```python
        "newyear": Tile(days_left(today), "天", "距离下一个元旦"),
```

In [home.html](../app/templates/home.html), change `aria-label="七个模块"` to `aria-label="模块导航"` so screen readers announce the module navigation without a fixed count.

In the `icon` macro in [icons.html](../app/templates/icons.html), insert this branch just before `{% endif %}`.

```html
{% elif name == 'newyear' %}
<rect x="3" y="5" width="18" height="16" rx="2"/>
<path d="M7 3v4m10-4v4M3 10h18m-11 5 2-1v4"/>
```

Add the theme colors alongside the existing module colors in [site.css](../app/static/site.css).

```css
[data-module="newyear"] { --accent: #375678; --tint: #e6eef7; }
```

## 3. Verify the countdown and access controls

Create `web_tests/test_newyear.py`. These tests cover a leap year, the last day of the year, the dashboard tile, the module page, and the setup redirect on a new private instance.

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

Run these commands from the repository root.

```bash
uv sync --locked
uv run --locked python -B -m unittest discover -s web_tests -p test_newyear.py -v
uv run --locked python -I -S -B tools/check_offline.py
uv run --locked python -B -m unittest discover -s web_tests -v
uv run --locked python -m app.server demo
```

Both example tests should pass. Open the URL printed in the terminal. Select **新年倒计时** on the dashboard, check that both views show the same count, then select **返回总览** to return. Check the navigation at a narrow viewport width. Press `Ctrl+C` to stop the demo.

## 4. Prepare a pull request for a module that stores data

- **Data access**. Use `app.db.get_connection()` in the module’s `repo.py` to access the current instance. Parameterize SQL and keep related writes in one transaction. To make several `repo.py` functions succeed or fail together, call them inside `with db.transaction():`. Submit changes with POST, include `{{ csrf_field(request) }}` in forms, and validate input on the server. See the [reminder routes](../app/modules/remind/routes.py) and [reminder template](../app/templates/remind.html).
- **Schema and upgrades**. Add `schema.sql` to the module directory. Register the identifier in the separate `MODULES` lists in [app/instance.py](../app/instance.py) and [tests/test_storage.py](../tests/test_storage.py). Only new instances run the initialization scripts. Provide a migration for existing instances. To show the records in the knowledge map, add triggers and a backfill line for the table to [links/schema.sql](../app/modules/links/schema.sql) and [backfill.sql](../app/modules/links/backfill.sql), following the existing ones. Test upgrades, repeated execution, rollback after failure, and backup restoration with a fictional older database. Seed fictional demo records through the connection passed to [seed_demo()](../app/demo_data.py).
- **Access and external connections**. Use two temporary instances to check data isolation. Test signed-out access, a missing CSRF token, and invalid input. Keep optional integrations disabled by default. Use local test doubles in demos and tests. Document the fields and destinations of outgoing requests when enabled.
- **Sharing and reuse**. Describe the use case, compatible versions, data needs, third-party permissions, commands, and results in the PR. Capture screenshots from a fresh fictional demo. Before adopting community code, review data access, dependencies, and migrations on your own branch. Try the workflow on a temporary instance, then back up and upgrade your private installation.
