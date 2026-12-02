# 第三方依赖

简体中文 | [English](THIRD_PARTY.en.md)

LIFE-OS 通过公开 PyPI 安装运行与开发依赖。各依赖包的精确版本、下载来源及校验哈希均记录在 [uv.lock](uv.lock) 中。下表列出当前锁定的软件包及其发行包声明的主要许可证，完整版权声明与附加条款随各发行包一并提供。

| 主要许可证 | 软件包 |
| :--- | :--- |
| **MIT** | `annotated-doc`、`annotated-types`、`anyio`、`fastapi`、`h11`、`pydantic`、`pydantic-core`、`typing-inspection` |
| **BSD-3-Clause** | `click`、`httpcore`、`httpx`、`idna`、`Jinja2`、`MarkupSafe`、`starlette`、`uvicorn` |
| **Apache-2.0** | `opentelemetry-api`、`python-multipart` |
| **MPL-2.0** | `certifi` |
| **PSF-2.0** | `typing-extensions` |

**补充说明：**

- HTTP 客户端（`httpx` / `httpcore`）仅用于本地 Web 测试。
- 前端页面完全基于本地 HTML、CSS、JavaScript 与系统字体构建，无外部 CDN 依赖。
- 演示记录与示例新闻均由项目从零原创构造。
