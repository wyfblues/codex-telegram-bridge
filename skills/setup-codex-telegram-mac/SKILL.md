---
name: setup-codex-telegram-mac
description: Install and start the wyfblues/codex-telegram-bridge on a Mac, guide first-time private Telegram pairing, and verify the selected Codex desktop conversation can receive tasks. Use for requests to install or set up this specific bridge on macOS.
---

# 在 Mac 上安装 Codex Telegram Bridge

目标是让用户在自己的 Telegram 私聊发任务，在这台 Mac 的原 Codex 会话中执行并收到答复。用中文给出实际下一步，尽量由 Codex 完成安装操作。

1. 确认用户正在本机 macOS 的 ChatGPT 桌面应用里使用 Codex，且已登录。沿用当前 Codex 项目的**实际工作目录**，没有明确项目时请用户选一个文件夹。安装前该目录需要有一条正常结束过的 Codex 桌面会话。此版本检测的是位于 `/Applications` 的 `ChatGPT.app`；若检测不通过，根据脚本提示处理兼容性。
2. 用本机可长期使用的 Python 3.9+ 执行本 Skill 的 `scripts/setup.py prepare --project <绝对目录>`。使用参数列表或安全的 shell 引号。优先使用已经安装且可运行的 Python。缺少 Python 时，让用户安装 [Python 官方 macOS 安装包](https://www.python.org/downloads/macos/)，然后继续。脚本检查运行环境、下载已验证版本，生成带路径的安装入口。拒绝在 Windows、远程主机或跨用户安装。
3. 给用户安装入口的可点击路径，请他在 Finder 双击打开，按终端提示继续。在 Telegram 里通过 [BotFather](https://t.me/BotFather) 的 `/newbot` 创建自己的专用 Bot，在**本机终端**的隐藏输入框粘贴 Token，再到 Bot 私聊发送终端显示的完整配对指令。若需代理，填本人可用的 HTTP 代理地址，直连则留空。Token 和配对码留在本机交互中；不要在 Codex 聊天、工具参数或日志中读取、索要或转述它们。脚本会自动配置项目、登记菜单并启动用户级 LaunchAgent。
4. 用同一个 Python 执行 `scripts/setup.py status` 查看服务，提示用户在 Bot 私聊发 `/health`，再发 `/projects` 选指定项目和一条空闲会话。请他用 Telegram 发「只回复：连接成功。不要修改文件或运行命令。」并确认 Mac 原会话收到请求、手机收到答复。当前安装聊天仍在运行时，验收应使用另一条空闲会话。可以等待用户完成配对并继续检查，同时脚本会独立完成启动。服务健康只证明安装启动，Telegram 往返需实际通过或由用户确认。

安装前告诉用户，选中的目录约束 Telegram 发任务的项目范围；桥接器也会把这台 Mac 的新 Codex 完成答复推给绑定的私人账号，其他本机会话也可能产生通知。服务随本人登录 macOS 启动，Mac 需要联网、唤醒，续接桌面会话时桌面应用需要运行。

若安装中途退出，可双击同一个入口继续。发现已绑定并运行的桥接服务时先查状态，保留已有 Token、配对、运行数据及服务。这个流程不用改 Codex 全局配置或覆盖用户已有的通知回调。
