# Third-party dependencies

[简体中文](THIRD_PARTY.md) | English

LIFE-OS installs runtime and development dependencies from public PyPI. Exact versions, download sources, and package hashes are pinned in [uv.lock](uv.lock). The table below summarizes the currently locked packages and their primary declared licenses; full notices and additional attributions are distributed with each package.

| Primary License | Packages |
| :--- | :--- |
| **MIT** | `annotated-doc`, `annotated-types`, `anyio`, `fastapi`, `h11`, `pydantic`, `pydantic-core`, `typing-inspection`, `attrs`, `jsonschema`, `jsonschema-specifications`, `mcp`, `mcp-types`, `pyjwt`, `referencing`, `rpds-py`, `truststore` |
| **MIT-0** | `cffi` |
| **BSD-3-Clause** | `click`, `httpcore`, `httpx`, `idna`, `Jinja2`, `MarkupSafe`, `starlette`, `uvicorn`, `httpcore2`, `httpx2`, `pycparser`, `sse-starlette` |
| **Apache-2.0 OR BSD-3-Clause** | `cryptography` |
| **Apache-2.0** | `opentelemetry-api`, `python-multipart` |
| **MPL-2.0** | `certifi` |
| **zlib** | `sqlcipher3` |
| **PSF-2.0** | `typing-extensions` |

**Additional Notes:**

- `sqlcipher3` carries compiled SQLCipher (BSD-style license, Zetetic LLC), SQLite (public domain) and OpenSSL (Apache-2.0). It encrypts the database of private instances.
- `mcp` and its dependencies provide the read-only AI endpoint. `pywin32` is installed only on Windows and `httpx2-jsfetch` only on browser-based Python; see their distributions for license terms.
- The HTTP client libraries (`httpx` / `httpcore`) are used for web testing.
- The web UI relies exclusively on local HTML, CSS, JavaScript, and system fonts.
- Demo records and sample news articles are authored from scratch by the project.
