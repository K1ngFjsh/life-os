# 参与 LIFE-OS 开发

从 README 的快速开始启动演示。为单个改动创建工作分支。每个模块在 `app/modules/` 下有自己的页面路由和业务代码。页面共用 `app/templates/base.html` 和本地样式。

## 完成一次小改动

1. 在虚构演示中添加一条每日提醒，在周计划里找到它。
2. 要修改完成状态的显示，请查看 `app/modules/remind/routes.py` 和 `app/templates/remind.html`。排期及反馈逻辑位于 `app/modules/remind/logic.py`。
3. 先运行相关网页测试，再运行数据层与完整网页测试。

```shell
uv sync --locked
uv run --locked python -B -m unittest discover -s web_tests -p test_rules_web.py -v
uv run --locked python -I -S -B tools/check_offline.py
uv run --locked python -B -m unittest discover -s web_tests -v
```

4. 用浏览器复查改动。界面问题同时检查手机宽度。提交 PR，说明影响的模块、操作前后的结果、测试命令和结果。附图时只使用全新演示实例。

## 数据与外部来源

示例、测试、新闻正文、图片和截图都使用原创虚构内容。真实记录、私人服务地址、账户配置、凭据、终端日志和运行数据库留在各自实例。第三方数据和素材需要有可核实的来源及再分发依据。新增外部连接应由实例所有者显式启用，附上本地测试替代实现，并验证未配置和暂时不可用的状态。

修改共享服务时，同时验证演示与私人实例。存储格式变更应在虚构旧版本数据库上测试迁移、重复运行和故障恢复。升级文档应说明版本兼容性和恢复方法。
