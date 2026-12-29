# LIFE-OS

简体中文 | [English](README.en.md)

## 为 AI 个人助手打造的自托管个人数据库

**AI 会不断进化，你的人生数据应该始终属于你。**

每换一个 AI 助手，都要重新介绍自己的旅行计划、收藏的餐厅和账单还款情况吗？

LIFE-OS 把这些记录按日期、地点和状态整理到你自己电脑或服务器上的 SQLite 数据库里。即使换了模型，记录也留在你手里。我们的目标是让你决定助手能查哪些记录，并能随时收回授权。

**当前版本**支持在网页上录入和查询记录，也支持本地备份，无需维护者账号或第三方密钥。AI 助手可以[按模块查询](docs/ai-access.md)，默认全部关闭。

**[在线体验](https://k1ngfjsh.github.io/life-os/demo/)** · [看 30 秒演示](https://k1ngfjsh.github.io/life-os/tour.mp4) · [用 Docker 启动](#快速开始) · [开发自己的模块](docs/modules.md)

试着完成一条提醒，再回到首页查看变化。在线体验免登录，全部使用虚构数据，刷新即可还原。

<p align="center"><img src="docs/scene.gif" alt="首页像素场景动图"></p>

### 一次出差，三个模块，一个问题

> 我出差那几天，有什么事要办？哪张卡还没标记为已还？

假设你在「旅行」里记下了 6 月 10 日至 14 日的行程。「提醒」里有一项 12 日前要确认的预约。「信用卡」里，山茶卡 13 日到期，本期还没有还款记录。

现在，你可以在这三个模块里核对记录。未来，获得授权的助手可以用行程日期筛选待办和还款记录，给出这样的回答。

> 6 月 12 日前要确认预约。山茶卡 13 日到期，你还没在 LIFE-OS 里标记已还。

以上是虚构示例。还款状态来自你的记录，LIFE-OS 不会查询银行账户。

### 你的数据与 AI 助手如何连接

```mermaid
flowchart TD
    M["七个基础模块"] --> D[("你的 SQLite 数据库")]
    X["自建或社区模块"] --> D
    D --> P["按模块授权的查询接口"]
    P --> A["你选择的 AI 个人助手"]
```

每个人独立部署自己的数据库。七个基础模块只是起点。你可以按个人需要开发新模块，也可以和社区一起维护它们。

### 首页与七个基础模块

**酒窖、餐厅、旅行、提醒、信用卡还款、投资信号、新闻**共用一个首页。展开时间轴，可以切换四个像素场景。时钟显示设备的本地时间。

<details>
<summary>展开完整首页截图</summary>

[![总览首页，包括日程、待处理事项和模块卡片](docs/demo.png)](docs/demo.png)

</details>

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

### 开发自己的模块与 AI 接入路线

**现在就能做** · [模块开发指南](docs/modules.md)用「新年倒计时」演示如何修改源码、添加页面、接入首页并运行测试。[贡献指南](CONTRIBUTING.md)介绍如何把模块分享给社区。

**连接 AI 助手** · 通过 MCP（模型上下文协议）按授权范围查询，不能改你的记录。你可以只开放旅行和提醒，保留信用卡记录的隐私。见 [AI 授权说明](docs/ai-access.md)。

**用手机应用** · 在手机上查看和修改七个模块，确认拍照、语音和 AI 的建议。手机需要通过你自己的 HTTPS 地址连接。见[手机应用说明](docs/phone-app.md)。

**衣柜** · 记下衣物和出门要带的东西。行程、城市、餐厅、提醒和衣物会在底层自动连在一起，给建议和你授权的 AI 用。见[知识图谱说明](docs/knowledge-map.md)。

**想在前面** · 新建一段行程，LIFE-OS 会问要不要整理衣柜，例如去滑雪该带什么、还缺什么。快喝完的酒和总是晚做的提醒，也会在各自的页面里说。你授权的 AI 能读到这些，并替你整理一份清单，等你确认。见[想在前面说明](docs/ahead.md)。

**后续计划**

1. 支持跨模块提问和自然语言录入。助手修改重要记录前，先请你确认。
2. 支持直接挂载自建模块和社区模块，无需修改核心代码。比如，自己写一个植物养护模块，再从社区选一个读书笔记模块。

### 快速开始

安装 Git 和 Docker Compose v2 后，在终端运行以下命令。

```bash
git clone https://github.com/K1ngFjsh/life-os.git
cd life-os
docker compose up --build demo
```

打开[本机演示](http://127.0.0.1:8000)，按 Ctrl+C 停止。要长期保存个人记录，请按 [Docker 部署指南](docs/docker.md)创建带独立账号和数据卷的私人实例。

#### 用 Python 在本机运行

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

使用 Docker 时，请按[私人实例部署步骤](docs/docker.md)操作。以下命令适用于 Python 和 uv。

正式使用时，请在源码仓库外新建独立目录来存放真实数据：

```bash
uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001
```

在浏览器打开启动地址，首次访问将进入账号初始化（认领）页面：

1. 查看终端输出，找到本地**认领码文件**的路径。
2. 仅在你自己实例的初始化页面中填入认领码，并设置用户名与密码（密码至少 12 个字符）。
3. 认领成功后认领码立即失效，正式实例将从空数据库起步。

**运维与安全建议：**

- 建号后页面会显示一次**恢复钥匙**，请抄下来。密码和恢复钥匙都丢了，数据就找不回来。
- 每次重启后 LIFE-OS 都是锁上的。你用密码登录一次才会解锁，在那之前 AI 和手机都读不到数据。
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

正式实例的模块记录与本地账号均存储在数据目录下的 `instance/space.sqlite3` 中，这个文件是加密的。同一目录的 `keys.json` 存着上了锁的钥匙，两个文件缺一不可。命令会询问密码，也可以用恢复钥匙回答。完成建号后，即可随时执行备份（目标目录必须尚不存在，但其父目录须已存在）：

```bash
# 创建备份
uv run --locked python -m app.backup save ../life-os-private ../life-os-backup-01

# 从备份恢复到新目录
uv run --locked python -m app.backup restore ../life-os-backup-01 ../life-os-restored

# 启动恢复实例以核验数据
uv run --locked python -m app.server serve --data-dir ../life-os-restored --port 8002
```

使用原账号登录恢复实例，确认记录完整无误。备份同样是加密的，用备份当时的密码或恢复钥匙打开。加密的作用和限度见[加密说明](docs/encryption.md)。

**升级社区新版本时的推荐步骤：**

1. 保留仓库外的数据目录、域名与进程管理配置。
2. 先对现有数据执行完整备份。
3. 使用新版本代码在恢复出的副本上完成验证。
4. 停止旧进程，安装新版本锁定依赖（`uv sync --locked`），并指向原数据目录重启服务。
5. 如果新版本提示数据来自旧版本，请把服务指向第 3 步恢复出的新目录。恢复时会自动升级，原目录保持不变，可以随旧代码继续使用。
6. 若回退涉及数据库结构变更，请同步回退代码版本并恢复对应的历史备份。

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
