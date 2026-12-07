# 参与 LIFE-OS 开发

简体中文 | [English](CONTRIBUTING.en.md)

欢迎参与 LIFE-OS 的开发！请先按照 [README.md](README.md#快速开始) 的快速开始步骤跑通本地演示，并针对每项独立改动创建单独的工作分支。

项目结构清晰直观：每个模块都在 `app/modules/` 下维护各自的页面路由与业务逻辑，所有页面共用 `app/templates/base.html` 与本地样式表。

### 开发你的专属模块

你可以只为自己的私人实例编写模块，也欢迎将通用模块贡献给社区。后续版本计划支持模块独立挂载，方便其他用户按需启用你发布的功能。

跟着[模块开发指南](docs/modules.md)接入一个「新年倒计时」模块，试着为首页添加一张卡片，再验证演示页面和私人实例的访问权限。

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
5. 将改动提交到自己的分支，推送到你在 GitHub 上的 Fork。向 `K1ngFjsh/life-os` 的 `main` 分支提交 Pull Request，说明涉及的模块、改动前后的行为、测试命令与结果。截图请从全新的虚构演示实例中截取。

### 数据隐私与外部来源规范

- **坚持虚构内容**：示例、测试用例、演示新闻正文、配图与截图均须使用原创虚构内容。真实记录、私人服务地址、账号配置、凭据、终端日志及生产数据库绝不可进入仓库，须始终保留在各自实例中。
- **合规引入第三方素材**：任何第三方数据或素材都必须具备可核实的来源及明确的再分发许可。
- **外部连接显式 opt-in**：新增外部服务集成必须默认关闭，由实例所有者显式启用；同时需提供本地测试替身（mock/stub），并充分验证「未配置」与「服务暂时不可用」两种状态。
- **共享服务与存储变更**：修改共享基础服务时，需同时验证演示实例与私人实例。涉及存储格式变更时，须在虚构的旧版本数据库上测试迁移、重复执行（幂等性）及故障恢复，并在升级文档中写明版本兼容性与回退方法。
