# Contributing to LIFE-OS

[简体中文](CONTRIBUTING.md) | English

Thanks for your interest in contributing to **LIFE-OS**! Start by launching the demo from the Quick Start section in [README.en.md](README.en.md#quick-start), and create a dedicated working branch for each focused change.

Each module lives under `app/modules/` with its own routes and business logic. All pages share `app/templates/base.html` and local stylesheets.

### Building Your Own Module

You can build modules strictly for your own instance or share them with the community. Standalone module mounting is on the roadmap so other operators can enable community modules on demand.

Until plug-in mounting lands, adding a module requires editing the source code:

1. Follow the directory layout of `app/modules/remind/` when creating your module.
2. Register the module identifier and navigation label in `app/web.py`. Define its URL routes in the module’s `routes.py`.
3. Add the dashboard summary for your module in `app/main.py`, its icon in `app/templates/icons.html`, and its theme color in `app/static/site.css`.
4. If the module persists data, register its table-creation script in `app/instance.py` and provide migrations for existing instances.
5. Verify module operations, restarts, and backup/restore cycles using fictional data.

### Walking Through a Small Change

Here is a typical workflow using the **Reminders** module as an example:

1. Add a daily reminder in the fictional demo and confirm it appears in the weekly schedule.
2. To adjust how completion status renders, inspect `app/modules/remind/routes.py` and `app/templates/remind.html`. Scheduling and feedback logic lives in `app/modules/remind/logic.py`.
3. Run the targeted web test first, followed by the offline data checks and the full web suite:

```bash
uv sync --locked
uv run --locked python -B -m unittest discover -s web_tests -p test_rules_web.py -v
uv run --locked python -I -S -B tools/check_offline.py
uv run --locked python -B -m unittest discover -s web_tests -v
```

4. Review the change in a browser—and check mobile viewport widths for any UI edits.
5. Open a pull request describing the affected modules, before-and-after behavior, and the test commands you ran along with their results. When attaching screenshots, capture them only from a fresh demo instance.

### Data Hygiene & External Sources

- **Original fictional data only**: Examples, tests, demo news copy, images, and screenshots must use original fictional content. Never commit real records, private URLs, account configs, credentials, terminal logs, or live databases—keep them strictly in each operator's own instance.
- **Verifiable third-party assets**: Any third-party data or media must have verifiable provenance and clear redistribution rights.
- **Opt-in external integrations**: Any new external connection must be disabled by default and explicitly enabled by the instance owner, accompanied by local test doubles and tests covering both unconfigured and temporarily unavailable states.
- **Shared services & schema changes**: Test shared service changes against both demo and private instances. For storage format changes, test migrations on a fictional legacy database, verify repeated runs (idempotency) and failure recovery, and document version compatibility and rollback steps in the upgrade notes.
