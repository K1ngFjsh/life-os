# 用 Docker 运行 LIFE-OS

简体中文 | [English](docker.en.md) · [返回首页](../README.md)

安装支持 Linux 容器的 Docker 和 Docker Compose v2，在仓库根目录打开终端。首次构建需要联网下载 Python 基础镜像、uv 和锁定的依赖包。

## 体验七个模块

```bash
docker compose up --build demo
```

打开 [本机演示](http://127.0.0.1:8000)。在酒窖取用一瓶虚构酒款，再回到总览查看库存变化。按 Ctrl+C 停止演示。下次启动会重新生成虚构记录。

## 创建私人实例

```bash
docker compose up --build -d --wait private
docker compose exec private cat /data/instance/setup-key.txt
```

打开 [私人实例](http://127.0.0.1:8001)。在首次设置页面填写终端中的一次性认领码，设置用户名和至少 12 个字符的密码。认领成功后，认领码立即失效。服务日志只显示认领码文件的路径。

私人实例从空数据库开始，将数据保存在当前 Compose 项目的 `private-data` 命名卷中。演示实例使用临时存储。两个实例各有独立的容器网络，宿主机仅在 `127.0.0.1` 发布端口。在自己的服务器上运行时，可以通过 SSH 将服务器的 8001 端口转发到本机的 8001 端口。

## 备份、更新和重启

认领后，可将备份写入运行中的容器，再复制到仓库外的安全目录。每次备份请使用新的目录名。命令会询问你的密码。复制完成并核实备份文件后再重建容器。

```bash
docker compose exec private python -m app.backup save /data /tmp/life-os-backup-01
docker compose cp private:/tmp/life-os-backup-01 ../life-os-backup-01
```

在原仓库目录更新代码后，用相同的 Compose 项目名重新构建。默认项目名取自目录名。更改目录名或项目名可能会创建另一个空卷。删除命名卷会删除其中的私人数据。

```bash
docker compose up --build -d --wait private
```

每次重启后请打开网页用密码登录一次。数据库是[加密](encryption.md)的，登录之后 AI 和手机才能使用。

如果新版本提示数据来自旧版本，命名卷里的数据不会改动，但服务不会启动。请按下文把备份恢复到新目录，恢复时会自动升级，再用 Python 启动。

运行 `docker compose stop private` 可停止私人实例。需要恢复备份时，请按[备份与恢复说明](../README.md#备份恢复与升级)恢复到新的空目录，并用 Python 启动该实例。
