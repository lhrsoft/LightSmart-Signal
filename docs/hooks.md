# LightSmart Signal 0.1.1 · Codex 状态灯

[下载 0.1.1 插件 ZIP](https://smart.c2345.com/downloads/LightSmart_Signal_0.1.1_Codex.zip) · [官网图文教程](https://smart.c2345.com/developers/signal/#plugin) · [开发板配对](setup.md)

把一盏已配对的开放灯放在桌上，就能看到本机 Codex 的工作状态。插件通过 [Codex 生命周期钩子](https://learn.chatgpt.com/docs/hooks)接收事件，向轻智能发送颜色指令。无需 OpenAI API Key。插件自动联动只发灯光指令。如需在换色时同时给 iPhone 发送文字，可选用[直接调用 API](https://smart.c2345.com/developers/signal/#direct)。

| 灯光 | 什么时候亮 |
| --- | --- |
| 蓝色呼吸 | Codex 正在处理任务，或你已答完所有选择题，任务继续进行 |
| 橙色呼吸 | 等待选择，Codex 已发出带选项的问题卡 |
| 绿色常亮 | 最后一项任务结束，执行结果请在 Codex 中查看 |
| 红色常亮 | 最后一项任务被中断，或工作中的会话被关闭 |

**从 0.1.0 升级后，工具授权和普通后台操作不会触发橙色提醒。** 只有客户端确认接收的 `request_user_input_async` 选择题才会触发。请在 Codex 的问题卡上作答。聊天中的普通文字、自由输入题和授权弹窗不会被当成选项或答案。插件不代你作答或批准请求。

同一台电脑上的多个会话共用一盏灯时，等待选择优先。答完或结束相关任务后，只要还有其他任务在运行，就恢复蓝色。多道题可以分次回答。普通工具返回不会重复点亮手动熄灭的提醒。

## 准备设备

已配对的开放灯可以直接使用。首次配对请让灯通电，长按配网键 5 秒后松开，在蓝灯呼吸时打开轻智能 App，按[开放灯接入教程](https://smart.c2345.com/developers/signal/)添加设备，连接 2.4 GHz Wi-Fi。

1. 在 App 中打开这盏灯，点右上角 ⓘ 进入「设备信息」，复制以 `sg-` 开头的完整设备 ID。
2. 在 App「设置」中查看地区。中国大陆使用 `cn`，美国使用 `us`。
3. 在「开放 API」中取得本人的开发者密钥。密钥能控制你授权的设备，请勿发进聊天、写进项目文件或粘贴到命令行。

## 安装和升级

解压整个 ZIP 并保留隐藏的 `.agents` 目录。把解压后的文件夹放在固定位置，在含 `plugins` 和 `.agents` 的目录打开终端。需要支持 `plugin` 的 Codex CLI，以及能通过 `python` 命令启动的 Python 3.10 或更高版本。

**从 0.1.0 升级**时，先移除旧插件和它的本地插件目录登记。使用同一盏灯可保留系统凭据。首次安装请跳过这两条命令。

```sh
codex plugin remove lightsmart-signal@lightsmart
codex plugin marketplace remove lightsmart
```

在刚解压的 0.1.1 目录中做离线预览，再从该目录安装。

```sh
python -I -B plugins/lightsmart-signal --demo
codex plugin marketplace add .
codex plugin add lightsmart-signal@lightsmart
```

Windows 的 PowerShell 若限制脚本执行，可以把 `codex` 换成 `codex.cmd`。macOS 只有 `python3` 时，可执行 `python3 -m venv "$HOME/.venvs/lightsmart"` 和 `source "$HOME/.venvs/lightsmart/bin/activate"`，再从同一终端启动 CLI。桌面端还需要在启动环境的 PATH 中找到 `python`。

只启用一套提醒脚本，避免旧钩子重复发灯。

## 保管配置

已保存有效凭据的用户只需运行下方最后一条检查命令。首次配置时，Windows 和 macOS 推荐使用系统凭据管理器。在 Codex 使用的 Python 环境中执行下列命令。

```sh
python -I -m pip install keyring
python -I -B plugins/lightsmart-signal --configure
python -I -B plugins/lightsmart-signal --check
```

根据提示输入地区、设备 ID 和开发者密钥。密钥输入时隐藏，凭据保存在 Windows 凭据管理器或 macOS 钥匙串的 LightSmart.Signal 条目中。`--check` 只查询设备列表，不改变灯光。

也可在可信环境中为启动 Codex 的进程同时设置 `LIGHTSMART_REGION`、`LIGHTSMART_DEVICE_ID`、`LIGHTSMART_KEY`，然后完全退出并重新打开 Codex。使用环境变量无需安装 keyring。只要存在其中一项，就必须设置全部三项。子进程也可能继承密钥。

| 检查结果 | 下一步 |
| --- | --- |
| ready | 可启用自动提醒 |
| not_found | 核对账号、地区和完整设备 ID |
| unsupported | 确认设备为开放灯且支持颜色指令 |
| offline | 检查供电、网络和 App 中显示的设备状态 |
| pending | 等待设备确认灯珠引脚等设置后重试 |
| 无法读取配置或请求失败 | 核对 Python 环境、系统凭据、密钥状态和网络 |

## 启用和试灯

重启本机 Codex。在桌面端「设置 → Hooks」或「Review hooks」中核对执行路径和以下六个事件。CLI 可使用 `/hooks`。更新插件后请重新核对。

| 事件 | 用途 |
| --- | --- |
| UserPromptSubmit | 接收任务或匹配问题卡回复 |
| PreModelRequest | 识别正在处理的主任务 |
| PostToolUse | 识别已发出的选择题 |
| Stop、Interrupt、SessionEnd | 更新任务和会话的结束状态 |

**验证自动联动**时，观察 Codex 发出带可选答案的问题卡。到 Codex 里完成选择。跳过时，若客户端没有回传答题事件，提醒可能保持到该轮结束、中断或关闭会话。插件不读取屏幕。

**手动试灯**不需要出现问题卡。确认可以改变灯光后，在终端逐条试灯。每条命令都会等待设备软件回执。

```sh
python -I -B plugins/lightsmart-signal --show working
python -I -B plugins/lightsmart-signal --show waiting
python -I -B plugins/lightsmart-signal --show done
python -I -B plugins/lightsmart-signal --show interrupted
python -I -B plugins/lightsmart-signal --show off
```

也可以用 `--show message` 手动显示紫色，不会发送文字或手机通知。在固件 0.4.3 及以上，轻按配网键可熄灭当前提醒，再按一次恢复。

## 传输和隐私

- 插件按地区通过 HTTPS 访问 `smart.c2345.com` 或 `smart-us.c2345.com`。自动提醒调用 `POST /api/v1/devices/{deviceID}/actions`，只发送颜色、灯效、亮度、15 秒投递有效期和随机请求编号。密钥放在 Authorization 请求头，不跟随重定向。
- 四种状态的亮度为 60%，呼吸灯以此为峰值。旧固件若拒绝灯效参数，插件会沿用原版颜色指令，由开发板限制亮度。断网或超时时不会改用其他主机。
- 插件在本机处理钩子事件，不读取聊天记录。它不向轻智能发送题目、选项、回复、路径、工具参数或运行结果。本地状态库仅保存摘要、题号、状态和时间，有新事件时清理超过一天的记录。升级后会清除旧版的授权等待状态。
- 自动提醒按事件异步处理，只等待服务受理。未配置、断网或服务拒绝时，Codex 可继续工作。开发板通常每 2 秒轮询一次，连续短事件可能只显示最后一种颜色。15 秒有效期控制投递，与亮灯时长无关。手动命令返回 `device_applied` 表示设备软件已确认。

## 停用和卸载

可以在 Hooks 页面停用钩子。卸载时执行以下命令。

```sh
codex plugin remove lightsmart-signal@lightsmart
codex plugin marketplace remove lightsmart
```

如需删除系统凭据，在原解压目录执行 `python -I -B plugins/lightsmart-signal --forget`。使用环境变量时另行移除这三个变量。若要让密钥失效，请在轻智能 App「设置 → 开放 API」中撤销它，其他使用同一密钥的工具也会停止工作。
