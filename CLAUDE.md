# LIFE-OS development

- Each operator owns their deployment. Ship cellar, dining, travel, reminders, cards, signals and news together.
- Keep application code in the repository. Keep private configuration, credentials, backups and live data outside it.
- Use Python 3.12 and uv. Install the locked environment with `uv sync --locked`.
- Start a disposable demo with `uv run --locked python -m app.server demo`.
- Run `uv run --locked python -I -S -B tools/check_offline.py` and `uv run --locked python -B -m unittest discover -s web_tests -v`.
- Use original fictional data. Local tests and the demo must work without the maintainer's accounts or endpoints.
- Create databases only through the explicit instance initializer. Preserve each operator's data when upgrading.
- Review the source, privacy and licensing of any new material before including it in a release.
