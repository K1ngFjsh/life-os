# 用手机应用连接 LIFE-OS

简体中文 | [English](phone-app.en.md) · [返回首页](../README.md)

手机应用能查看和修改七个基础模块、衣柜和训练，也能把拍照、语音和 AI 的建议放进「待确认」。建议不会自己存进模块，你在手机上确认后才会保存。

## 登录

1. 先在电脑上启动私人实例，并完成账号认领。演示不能用手机应用登录。
2. 在应用里填写 LIFE-OS 的 HTTPS 地址、你的用户名和密码。
3. 登录后，手机保存一把单独的钥匙，LIFE-OS 只保存它的摘要。连续 60 天没有连接，就要重新登录。

这把钥匙能读写全部这些模块，包括训练这样的健康数据，所以不要交给 AI。AI 查询用的是另一种钥匙，见[让 AI 查询](ai-access.md)。

## 让手机连到这台电脑

LIFE-OS 只监听 `127.0.0.1`，手机不能直接连接。你需要在同一台电脑上放一个 HTTPS 代理，并用同一个地址启动：

```bash
uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001 --public-origin https://你的地址
```

设了 `--public-origin` 之后，电脑上的浏览器也要用这个 HTTPS 地址打开。

有自己的域名时，可以用[首页说明里的 Caddy 例子](../README.md#在-linux-服务器上部署与配置-https)。只想自己用、不想公开端口时，Tailscale Serve 是一种办法：

1. 在电脑和手机上安装 Tailscale，登录同一个账号。
2. 在 Tailscale 管理页的 DNS 一栏打开 MagicDNS 和 HTTPS 证书。证书会把电脑名和网络名写进公开的证书日志，名称里不要有私人信息。
3. 在电脑上运行：

```bash
tailscale serve --bg 8001
tailscale serve status
```

4. 把 `status` 显示的 `https://电脑名.网络名.ts.net` 填进 `--public-origin`，重新启动 LIFE-OS，再填进手机应用。

停用时运行 `tailscale serve reset`，它会清除这台电脑上全部的 Serve 设置。不要用 `tailscale funnel`，那会对整个互联网公开。

以上命令按 Tailscale 官方文档（[Serve](https://tailscale.com/docs/features/tailscale-serve)、[命令说明](https://tailscale.com/docs/reference/tailscale-cli/serve)、[HTTPS](https://tailscale.com/kb/1153/enabling-https)）核对，但我们还没有在真实的 Tailscale 网络里测试。

## 「今天」是哪一天

提醒、还款日和到访日期都按 LIFE-OS 所在电脑的时区算「今天」。用 Docker 运行时，默认时区是香港（`Asia/Hong_Kong`）。在别的地方，启动前设置 `TZ`，或者写进仓库根目录的 `.env` 文件：

```bash
TZ=Europe/London docker compose up --build -d --wait private
```

不用 Docker 时，LIFE-OS 跟随系统时区。很多云服务器用的是 UTC，香港早上 8 点前会算成前一天。请在 Linux 或 macOS 上这样启动，或者改系统时区：

```bash
TZ=Asia/Hong_Kong uv run --locked python -m app.server serve --data-dir ../life-os-private --port 8001
```

时区名要写成 `Asia/Hong_Kong` 这种形式。名称写错时系统不会报错，而是按 UTC 计算。

## 手机丢了

在电脑上打开「AI 授权」，找到「登录了应用的手机」，点「退出这台手机」。那台手机下一次连接就会被拒绝。已经存在手机里的离线内容收不回来，请同时用手机厂商的功能锁定或清除它。

## 改动记录

从手机做的每次改动都会留下一条记录，包括改动前的内容。行程要带的东西除外，那里只保存现在的清单。删除的内容因此还会留在数据库和之后的备份里。网页上只有衣柜的改动会进这份记录，其他模块的不会。

一次改动和它的记录同时写入。中途断电或断网时，要么两者都有，要么都没有。手机重发同一个请求，不会改两次。

## 升级旧数据到格式 6

手机应用、衣柜和训练计划需要新的数据格式。旧目录不会被改动，升级发生在恢复出来的新目录里。先停止旧服务，再运行：

```bash
uv run --locked python -m app.backup save ../life-os-private ../life-os-backup-04
uv run --locked python -m app.backup restore ../life-os-backup-04 ../life-os-encrypted
uv run --locked python -m app.server serve --data-dir ../life-os-encrypted --port 8001
```

格式 1 至 6 都可以直接升级。已有的记录会自动连进[知识图谱](knowledge-map.md)。AI 钥匙和手机登录不会带过来，需要重新发放和登录。

恢复出来的数据库是加密的。两条命令都会询问你的密码，第一条还会显示一次恢复钥匙，请抄下来。旧目录里的数据没有加密，确认新目录没有问题之后，请自己删除旧目录和旧备份。

请让新目录继续使用原来的地址，手机才会保留还没发出的改动。LIFE-OS 重启之后，手机会要求再登录一次，这次登录同时解锁数据库。

**退回旧版本**：停止服务，换回旧版本的代码，再用原来的目录启动。升级之后新增的内容不在旧目录里，旧版本也打不开加密的数据库。
