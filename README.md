# LIFE-OS

LIFE-OS 是可自行部署的个人助手，包含酒窖、餐厅、旅行、提醒、信用卡、投资信号和新闻。每个人运行自己的实例。应用把记录保存在部署者的 SQLite 数据库中，七个模块都能在没有维护者账号、密钥和服务连接的环境中使用。

## 快速开始

准备 Python 3.12 和 uv，在源码目录运行以下命令。首次安装从公开 PyPI 下载锁定版本的依赖。

```shell
uv sync --locked
uv run --locked python -m app.server demo
```

在同一台设备打开终端显示的地址，默认为 `http://127.0.0.1:8000`。演示自动生成虚构资料。按 Ctrl+C 结束。默认演示在临时目录中运行，退出后清理。如果想保留演示进度，可以显式指定仓库外的专用目录：

```shell
uv run --locked python -m app.server demo --data-dir ../life-os-demo
```

### 第一次使用

| 模块 | 可以亲手完成的操作 |
| --- | --- |
| 酒窖 | 建一个仓位，登记 2 瓶虚构酒款，取用 1 瓶后查看余量。 |
| 餐厅 | 收藏一家虚构餐厅，登记一次到访，核对到访次数。 |
| 旅行 | 建一段周末行程，填写城市名和两位国家或地区代码，在行程中添加一站。 |
| 提醒 | 添加一条从今天开始的每日提醒，在周计划中标记完成，再撤销一次。 |
| 信用卡 | 添加卡片昵称和每月还款日，登记与撤销本期已还。尾号选填，仅接受四位数字。 |
| 投资信号 | 登记两个日期的状态。重新提交同一天的记录即可更正，在历史中查看结果。 |
| 新闻 | 阅读并搜索虚构新闻，自己撰写一条，再从本地列表打开。 |

演示数据在本机生成。浏览器只请求自己的实例。首版提供手工录入和本地查询。

![使用虚构资料的七模块演示首页](docs/demo.png)

## 部署自己的私人实例

用仓库外的新目录存放正式数据。例如：

```shell
uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001
```

打开启动地址。第一次访问会出现建号页。启动终端会显示认领码文件的本地路径。仅在自己实例的建号页填写文件里的认领码，然后设置用户名和至少 12 个字符的密码。正式数据库从空库开始。认领成功后，认领码失效。重启时使用同一数据目录。选择只有部署者及其服务账号可访问的目录，演示与私人实例分别使用不同目录。

在自己的 Linux 服务器上同样可以运行以上命令。可以通过 SSH 端口转发从自己的电脑访问回环端口。若使用自己的域名，请将域名、证书和数据目录都配置在自己的服务器上。以下命令与 Caddy 配置使用保留示例域名，实际部署时改为自己的域名。

```shell
uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001 --public-origin https://life.example.org
```

```caddyfile
life.example.org {
    reverse_proxy 127.0.0.1:8001
}
```

应用仍监听本机回环地址，由本机 Caddy 提供 HTTPS。需要长期运行时，将上述应用命令交给自己的进程管理器。也可以让有终端权限的 AI 助手按本页在自己的服务器上安装。首次认领由实例所有者完成。

## 备份、恢复与升级

正式实例的七模块记录和本地账号保存在数据目录下的 `instance/space.sqlite3`。已建号后可以备份到一个尚不存在的目录。父目录需要存在。

```shell
uv run --locked python -m app.backup save ../life-os-private ../life-os-backup-01
uv run --locked python -m app.backup restore ../life-os-backup-01 ../life-os-restored
uv run --locked python -m app.server serve --data-dir ../life-os-restored --port 8002
```

用原账号登录恢复实例，核对记录。备份含私人数据和密码哈希，应与原数据一样限制访问。更新社区代码时，保留仓外数据目录、域名和进程管理配置。先备份，用新代码在恢复副本上测试，再停止旧进程，安装新版本锁定依赖，并指向原数据目录重启。回退涉及数据库格式变化时，同时恢复匹配版本和备份。

## 开发与验证

```shell
uv run --locked python -I -S -B tools/check_offline.py
uv run --locked python -B -m unittest discover -s web_tests -v
```

第一组在临时副本中用标准库验证数据逻辑并阻止 Python 外联。第二组验证实际 FastAPI 路由、HTML 表单、认证和实例管理。两组都使用从零构造的虚构数据。贡献流程见[贡献指南](CONTRIBUTING.md)，第三方包说明见[依赖清单](THIRD_PARTY.md)。


## 许可证

LIFE-OS 的项目代码采用 [Apache License 2.0](LICENSE)。第三方依赖的许可证见[依赖清单](THIRD_PARTY.md)。
