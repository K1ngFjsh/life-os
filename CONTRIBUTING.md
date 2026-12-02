# 参与 LIFE-OS 开发

简体中文 | [English](CONTRIBUTING.en.md)

欢迎参与 LIFE-OS 的开发！请先按照 [README.md](README.md#快速开始) 的快速开始步骤跑通本地演示，并针对每项独立改动创建单独的工作分支。

项目结构清晰直观：每个模块都在 `app/modules/` 下维护各自的页面路由与业务逻辑，所有页面共用 `app/templates/base.html` 与本地样式表。

### 开发你的专属模块

你可以只为自己的私人实例编写模块，也欢迎将通用模块贡献给社区。后续版本计划支持模块独立挂载，方便其他用户按需启用你发布的功能。

当前接入新模块需要修改源码，推荐按以下步骤推进：

1. 参考 `app/modules/remind/` 的目录结构创建新模块。
2. 在 `app/web.py` 中登记模块标识和导航名称，在模块的 `routes.py` 中定义 URL 路由。
3. 在 `app/main.py` 中补充首页总览统计，在 `app/templates/icons.html` 添加模块图标，在 `app/static/site.css` 定义模块主题色。
4. 若模块需要持久化数据，在 `app/instance.py` 中登记建表脚本，并为已有实例提供平滑迁移方案。
5. 使用虚构数据完整验证模块的日常操作、服务重启及备份恢复流程。

### 完整走通一次小改动

以调整「提醒」模块为例：

1. 在本地虚构演示中添加一条每日提醒，并在周计划视图中确认其显示。
2. 如需修改完成状态的展示方式，请查看 `app/modules/remind/routes.py` 和 `app/templates/remind.html`；排期与反馈核心逻辑位于 `app/modules/remind/logic.py`。
3. 先运行受影响模块的定向 Web 测试，再执行数据层校验与全量 Web 测试：

```bash
uv sync --locked
uv run --locked python -B -m unittest discover -s web_tests -p test_rules_web.py -v
uv run --locked python -I -S -B tools/check_offline.py
uv run --locked python -B -m unittest discover -s web_tests -v
```

4. 在浏览器中复查改动效果；涉及界面调整时，请同步检查移动端屏幕宽度下的排版。
5. 提交 Pull Request，清晰说明涉及模块、改动前后的行为对比以及测试命令与结果。如需附截图，请仅使用全新演示实例生成。

### 数据隐私与外部来源规范

- **坚持虚构内容**：示例、测试用例、演示新闻正文、配图与截图均须使用原创虚构内容。真实记录、私人服务地址、账号配置、凭据、终端日志及生产数据库绝不可进入仓库，须始终保留在各自实例中。
- **合规引入第三方素材**：任何第三方数据或素材都必须具备可核实的来源及明确的再分发许可。
- **外部连接显式 opt-in**：新增外部服务集成必须默认关闭，由实例所有者显式启用；同时需提供本地测试替身（mock/stub），并充分验证「未配置」与「服务暂时不可用」两种状态。
- **共享服务与存储变更**：修改共享基础服务时，需同时验证演示实例与私人实例。涉及存储格式变更时，须在虚构的旧版本数据库上测试迁移、重复执行（幂等性）及故障恢复，并在升级文档中写明版本兼容性与回退方法。
