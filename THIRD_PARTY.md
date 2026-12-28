# 第三方依赖

简体中文 | [English](THIRD_PARTY.en.md)

LIFE-OS 通过公开 PyPI 安装运行与开发依赖。各依赖包的精确版本、下载来源及校验哈希均记录在 [uv.lock](uv.lock) 中。下表列出当前锁定的软件包及其发行包声明的主要许可证，完整版权声明与附加条款随各发行包一并提供。

| 主要许可证 | 软件包 |
| :--- | :--- |
| **MIT** | `annotated-doc`、`annotated-types`、`anyio`、`fastapi`、`h11`、`pydantic`、`pydantic-core`、`typing-inspection`、`attrs`、`jsonschema`、`jsonschema-specifications`、`mcp`、`mcp-types`、`pyjwt`、`referencing`、`rpds-py`、`truststore` |
| **MIT-0** | `cffi` |
| **BSD-3-Clause** | `click`、`httpcore`、`httpx`、`idna`、`Jinja2`、`MarkupSafe`、`starlette`、`uvicorn`、`httpcore2`、`httpx2`、`pycparser`、`sse-starlette` |
| **Apache-2.0 OR BSD-3-Clause** | `cryptography` |
| **Apache-2.0** | `opentelemetry-api`、`python-multipart` |
| **MPL-2.0** | `certifi` |
| **zlib** | `sqlcipher3` |
| **PSF-2.0** | `typing-extensions` |

**补充说明：**

- `sqlcipher3` 自带编译好的 SQLCipher（BSD 风格许可证，Zetetic LLC）、SQLite（公有领域）与 OpenSSL（Apache-2.0），用来加密私人实例的数据库。
- `mcp` 及其依赖用于 AI 只读接口。`pywin32` 只在 Windows 安装，`httpx2-jsfetch` 只在浏览器版 Python 安装，许可证见各自发行包。
- HTTP 客户端（`httpx` / `httpcore`）仅用于本地 Web 测试。
- 前端页面完全基于本地 HTML、CSS、JavaScript 与系统字体构建，无外部 CDN 依赖。
- 演示记录与示例新闻均由项目从零原创构造。
