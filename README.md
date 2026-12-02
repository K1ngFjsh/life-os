# LIFE-OS

简体中文 | [English](README.en.md)

**LIFE-OS** 是一个开源、可自托管的个人生活助手。首版内置**酒窖、餐厅、旅行、提醒、信用卡还款、投资信号、新闻**七个基础模块，所有记录都保存在你自己维护的本地 SQLite 数据库中。你运行自己的实例，无需绑定维护者账号、申请第三方密钥或依赖任何外部服务。

[启动本地演示](#快速开始) · [部署私人实例](#部署你的私人实例)

### 首页与七个基础模块

展开首页的日常时间轴，可以在四个像素场景时段之间切换。画面上的时钟显示设备本地时间。以下画面均截自全新演示实例，使用虚构记录。点击预览可查看大图。

[![总览首页，包括日程、待处理事项和模块卡片](docs/demo.png)](docs/demo.png)

<p align="center"><img src="docs/scene.gif" alt="首页像素场景动图"></p>

| 酒窖 | 餐厅 |
| --- | --- |
| [![酒窖](docs/screenshots/cellar.png)](docs/screenshots/cellar.png)<br>按仓位和类别查看库存 | [![餐厅](docs/screenshots/dining.png)](docs/screenshots/dining.png)<br>查看想去的餐厅和到访记录 |

| 旅行 | 提醒 |
| --- | --- |
| [![旅行](docs/screenshots/travel.png)](docs/screenshots/travel.png)<br>查看行程、日期和停靠城市 | [![提醒](docs/screenshots/remind.png)](docs/screenshots/remind.png)<br>查看一周安排和完成情况 |

| 信用卡还款 | 投资信号 |
| --- | --- |
| [![信用卡还款](docs/screenshots/cards.png)](docs/screenshots/cards.png)<br>查看每张卡的还款日和还款记录 | [![投资信号](docs/screenshots/signals.png)](docs/screenshots/signals.png)<br>查看手工记录的点位和持仓变化 |

**每日新闻** · 搜索和阅读本地保存的新闻

<a href="docs/screenshots/news.png"><img src="docs/screenshots/news.png" alt="每日新闻" width="480"></a>

### 模块扩展路线

未来，你可以按自己的生活习惯编写专属模块并挂载到 LIFE-OS 实例中，也可以直接引入社区开发者分享的模块——比如自己写一个家庭植物养护记录，再从社区选一个读书笔记模块。

当前版本接入新模块仍需通过修改源码实现，具体开发方式请查看[贡献指南](CONTRIBUTING.md)。

### 快速开始

确保本机已安装 **Python 3.12** 与 **uv**，在源码根目录运行以下命令启动本地演示（本地没有缓存时会从公开 PyPI 下载锁定版本的依赖）：

```bash
uv sync --locked
uv run --locked python -m app.server demo
```

启动后，在同一台设备的浏览器中打开终端输出的地址（默认为 `http://127.0.0.1:8000`）即可体验。演示模式会自动生成一套虚构数据，按 `Ctrl+C` 即可退出。

默认情况下，演示实例运行在临时目录中，退出后会自动清理。如需保留演示进度，请指定一个位于仓库目录之外的专用数据目录：

```bash
uv run --locked python -m app.server demo --data-dir ../life-os-demo
```

#### 上手体验清单

进入演示页面后，不妨依次试试以下操作：

| 模块 | 推荐体验操作 |
| :--- | :--- |
| **酒窖** | 新建一个仓位，录入 2 瓶虚构酒款，取用 1 瓶后查看剩余库存。 |
| **餐厅** | 收藏一家虚构餐厅，记录一次到访，并核对累计到访次数。 |
| **旅行** | 用行程名称和起止日期创建一段周末行程，再填写城市名称和两位国家/地区代码，添加一站。 |
| **提醒** | 添加一条自今日起的每日提醒，在周计划中勾选完成，再撤销一次。 |
| **信用卡** | 添加卡片昵称与每月还款日，标记并撤销本期已还（尾号选填，仅支持四位数字）。 |
| **投资信号** | 记录两个不同日期的状态；重新提交同一天的记录即可更正，并在历史记录中查看结果。 |
| **新闻** | 浏览并搜索虚构新闻，自行撰写一条新内容，再从本地列表中打开阅读。 |

> **说明**：所有演示数据均在本机生成，浏览器仅与你自己的本地实例通信。首版聚焦手工录入与本地查询。

### 部署你的私人实例

正式使用时，请在源码仓库外新建独立目录来存放真实数据：

```bash
uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001
```

在浏览器打开启动地址，首次访问将进入账号初始化（认领）页面：

1. 查看终端输出，找到本地**认领码文件**的路径。
2. 仅在你自己实例的初始化页面中填入认领码，并设置用户名与密码（密码至少 12 个字符）。
3. 认领成功后认领码立即失效，正式实例将从空数据库起步。

**运维与安全建议：**

- 重启服务时请继续指向同一个 `--data-dir`。
- 数据目录的访问权限应仅限部署者及其运行服务账号。
- 请务必将演示实例与私人实例的数据目录分开存放。

#### 在 Linux 服务器上部署与配置 HTTPS

上述启动命令同样适用于你自己的 Linux 服务器。若仅作临时或私有访问，可直接通过 SSH 端口转发从本地电脑访问服务器的回环端口。

若希望绑定自有域名，请在自己的服务器上完成域名解析、TLS 证书与数据目录配置。以下示例使用保留域名 `life.example.org`，实际部署时请替换为你的真实域名：

```bash
uv run --locked python -m app.server serve \
  --data-dir ../life-os-private \
  --port 8001 \
  --public-origin https://life.example.org
```

配合本机 Caddy 反向代理提供 HTTPS：

```caddyfile
life.example.org {
    reverse_proxy 127.0.0.1:8001
}
```

在此配置下，LIFE-OS 仍仅监听本机回环地址，由本机 Caddy 负责 TLS 终结与 HTTPS 访问。如需长期稳定运行，请将启动命令交由 systemd 等进程管理器托管。你也可以让具备终端权限的 AI 助手按本指南在服务器上完成安装，但**首次认领与建号务必由实例所有者本人操作**。

### 备份、恢复与升级

正式实例的七个模块记录与本地账号均存储在数据目录下的 `instance/space.sqlite3` 中。完成建号后，即可随时执行备份（目标目录必须尚不存在，但其父目录须已存在）：

```bash
# 创建备份
uv run --locked python -m app.backup save ../life-os-private ../life-os-backup-01

# 从备份恢复到新目录
uv run --locked python -m app.backup restore ../life-os-backup-01 ../life-os-restored

# 启动恢复实例以核验数据
uv run --locked python -m app.server serve --data-dir ../life-os-restored --port 8002
```

使用原账号登录恢复实例，确认记录完整无误。由于备份文件包含私人数据与密码哈希，请对其施加与正式数据同等级别的访问权限控制。

**升级社区新版本时的推荐步骤：**

1. 保留仓库外的数据目录、域名与进程管理配置。
2. 先对现有数据执行完整备份。
3. 使用新版本代码在恢复出的副本上完成验证。
4. 停止旧进程，安装新版本锁定依赖（`uv sync --locked`），并指向原数据目录重启服务。
5. 若回退涉及数据库结构变更，请同步回退代码版本并恢复对应的历史备份。

### 开发与测试验证

在提交改动前，请运行以下两组本地测试：

```bash
# 数据层离线校验（在临时副本中仅使用标准库运行，并阻止 Python 发起外联）
uv run --locked python -I -S -B tools/check_offline.py

# 完整 Web 测试（覆盖 FastAPI 路由、HTML 表单、认证与实例管理）
uv run --locked python -B -m unittest discover -s web_tests -v
```

两组测试均基于从零构造的虚构数据运行。如需参与开发，请参阅[贡献指南](CONTRIBUTING.md)；第三方开源组件信息请参阅[依赖清单](THIRD_PARTY.md)。

### 许可证

LIFE-OS 项目代码采用 [Apache License 2.0](LICENSE) 开源许可，第三方依赖的许可说明见[依赖清单](THIRD_PARTY.md)。完整的许可证正文位于仓库根目录的 [LICENSE](LICENSE) 文件中。
