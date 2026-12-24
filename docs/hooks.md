# LightSmart Signal · 可选的 Codex 状态灯插件

开放灯可以由脚本、自动化程序或 AI 工具[直接控制](https://smart.c2345.com/developers/signal/#direct)。需要能安全保管密钥并主动发送带身份验证的 HTTPS POST 请求，只有浏览网页的权限无法控制灯光。例如，使用 Codex、Gemini 或 Muse 完成任务时，可通过有权限的脚本发送提醒。这些仅为场景示例，实际可用性取决于环境和授权。

本插件适用于本机运行的 Codex。它使用 [Codex 生命周期钩子](https://learn.chatgpt.com/docs/hooks)，在你信任相应事件后自动发出颜色指令。无需每次在对话里提到插件，也无需提供 OpenAI API Key。

| 什么时候亮 | 颜色 | 触发事件 |
| --- | --- | --- |
| 开始处理新消息 | 蓝色 | UserPromptSubmit |
| 工具请求授权 | 橙色 | PermissionRequest |
| 请求授权的工具返回 | 蓝色 | 同一轮、同名工具的 PostToolUse |
| 本轮回复结束 | 绿色 | Stop |
| 用户中断本轮 | 红色 | Interrupt |

绿色表示回复结束，执行结果请在 Codex 中查看。橙灯提醒你回到 Codex 处理授权，按配网键不会批准请求。轻按配网键再松开，只熄灭当前提醒。没有新状态时，普通工具调用不会重新点亮它。

## 1. 选择要接收提醒的设备

- 已配对的灯可直接使用。首次添加时，松开配网键再通电。新灯启动后以柔白色缓慢呼吸。长按配网键 5 秒再松开，灯光变蓝。打开手机蓝牙，3 分钟内在轻智能「添加设备」中核对尾号，选择「开放灯 LS-SG01」。
- 按图示选择开发板，App 会自动匹配灯珠引脚。使用其他引脚的板子可能这时才亮起蓝灯。确认自己的灯在缓慢呼吸蓝光后，点「已看到蓝灯，继续」，连接 2.4 GHz WPA2 Wi-Fi。看不到蓝光时，请先[核对板型和引脚](setup.md)。
- 打开这盏灯，选择蓝色，拖动滑块调整亮度，再点「应用」。电源开关立即生效。手机与灯在同一 Wi-Fi 下时，App 优先本地控制，异地通过云端控制。电脑插件需要联网。
- 新灯默认保持亮灯，已配对的灯沿用原设置。平时短按配网键熄灭当前提醒，换网时长按 5 秒后松开，再用 App 配网。
- 点右上角 ⓘ 打开「设备信息」，点「设备 ID」复制以 `sg-` 开头的完整编号。请勿用蓝牙名称或登记号代替设备 ID。这里可以调整「自动熄灯」，手动亮度在控制页调节。
- 回到 App「设置」查看「地区」，中国大陆填 `cn`，美国填 `us`。在「开放 API」取得本人开发者密钥。密钥可操作本账户授权的设备，请妥善保管。不要发送到聊天、粘贴到项目文件或填进板子。

## 2. 在电脑上安装

在[开放灯接入教程](https://smart.c2345.com/developers/signal/#plugin)下载 LightSmart Signal 插件 ZIP。直接调用 API 无需安装插件。解压整个压缩包并保留隐藏的 `.agents` 文件夹。把文件夹放到固定位置。在含有 `plugins` 和 `.agents` 的目录打开终端。需要 Codex CLI 支持 `plugin` 命令，且 Codex 启动的终端可直接运行 `python`（3.10 或更新版本）。先做离线预览，无需密钥。

```sh
python -I -B plugins/lightsmart-signal --demo
codex plugin marketplace add .
codex plugin add lightsmart-signal@lightsmart
```

Windows 的 PowerShell 若限制 `codex` 脚本，可将命令中的 `codex` 改为 `codex.cmd`。macOS 只有 `python3` 时，可先执行 `python3 -m venv "$HOME/.venvs/lightsmart"` 和 `source "$HOME/.venvs/lightsmart/bin/activate"`，然后在同一终端继续操作并启动 Codex CLI。桌面端还需要在启动环境的 PATH 中找到该 `python`，只设置别名无效。已有其他提醒脚本时请只启用一份。

## 3. 配置一盏灯

**Windows 或 macOS 推荐使用系统凭据管理器。** 在与 Codex 相同的 Python 环境中安装可选的 keyring。使用能让 `python -I` 找到该包的解释器，例如放在 Codex 的 PATH 中的虚拟环境。

```sh
python -I -m pip install keyring
python -I -B plugins/lightsmart-signal --configure
python -I -B plugins/lightsmart-signal --check
```

根据提示依次输入地区、设备 ID、开发者密钥。密钥隐藏输入，凭据保存在 Windows 凭据管理器或 macOS 钥匙串，条目为 LightSmart.Signal。配置仅在本机生效。`--check` 只读设备列表，不改变灯光。

**也可以使用环境变量。** 给启动 Codex 的进程同时设置 `LIGHTSMART_REGION`、`LIGHTSMART_DEVICE_ID`、`LIGHTSMART_KEY`，然后完全退出并重新打开 Codex。不要把密钥直接写在终端命令行中。环境变量配置优先，有任意一项就必须齐全。该方式无需 keyring，但子进程可能继承密钥，请只在可信环境使用。

| 检查结果 | 处理 |
| --- | --- |
| ready | 可以发送提醒 |
| not_found | 核对地区、账号和完整设备 ID |
| unsupported | 确认目标是开放灯，且所在地区已启用开放灯的颜色指令 |
| offline | 查看供电、网络、开发板校时和 App 的在线状态 |
| pending | 等待开发板确认引脚等设置，稍后重新检查 |
| 无法读取配置或请求失败 | 检查 Python 环境、系统凭据、密钥是否已吊销和网络连接 |

## 4. 启用自动提醒

1. 重启本地 Codex。桌面端在「设置 → Hooks」或输入框旁的「Review hooks」中，核对 LightSmart Signal 的五个事件、执行脚本和路径，信任要使用的事件。CLI 可用 `/hooks` 检查。更新插件后可能需要重新核对。
2. 在终端执行下列命令，观察蓝灯，再轻按配网键。等灯灭后发送下一条，确认绿灯能点亮。每一条命令都等待软件回执。执行前确认你希望改变这盏灯的颜色。

```sh
python -I -B plugins/lightsmart-signal --show working
python -I -B plugins/lightsmart-signal --show done
python -I -B plugins/lightsmart-signal --show off
```

3. 新开本地会话，正常提交一个问题。能收到钩子时开始为蓝色，回复结束为绿色。中断时为红色。询问模型、普通弹窗或聊天里的提问不一定触发授权事件。未公开的消息源和云端编排不在插件读取范围内。

## 数据流及限制

- [开放灯接入教程](https://smart.c2345.com/developers/signal/)是说明页面。插件按地区通过 HTTPS 调用 `POST /api/v1/devices/{deviceID}/actions`。请求正文只包含 kind、color、brightness、ttlSeconds 和随机 requestID。开发者密钥只发给对应的轻智能服务，放在 Authorization 请求头。只接受开放灯 ID 和指定的两个官方主机，不跟随重定向。
- 插件从标准输入解析事件，在本地用轮次与工具名的摘要关联等待和恢复。不会把提示词、回答、目录、会话号、工具参数、命令或运行结果发给轻智能，也不读取会话记录。插件数据目录内的状态库只保留摘要、状态和时间，下次有事件时清理一天前的记录。
- 事件异步、尽力送达。自动提醒只等待队列受理，不改变任务或授权。无有效配置、断网或服务拒绝时静默跳过。不会自动重试。手动 `--show` 的 device_applied 表示设备软件确认，实际亮度、颜色和按键手感需现场核实。
- 队列有效期 15 秒，与亮灯时长无关。开发板约每 2 秒查询一次，连续短事件可能只显示最后一种颜色。多会话共用一盏灯时按送达顺序显示。仅有匹配的工具返回才能自动从等待切回处理。用作日常提醒，不应用于紧急报警。
- [OpenAI 插件文档](https://developers.openai.com/plugins/build/plugins#bundled-mcp-servers-and-lifecycle-hooks)将带生命周期钩子的插件限定为手动安装。请按上文从本地目录安装。

## 停用与清理

可以在 Hooks 页面逐项停用。要删除本机保存的配置和插件，可在原目录执行以下命令。如用环境变量，也请从启动环境移除。要让已复制的密钥失效，在轻智能「设置 → 开放 API」将其撤销，其他使用同一密钥的工具也会停止工作。

```sh
python -I -B plugins/lightsmart-signal --forget
codex plugin remove lightsmart-signal@lightsmart
codex plugin marketplace remove lightsmart
```
