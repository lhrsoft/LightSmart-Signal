# 单灯 Codex 插件 · 维护说明

适用于 LS-SG01。单个任务可直接使用 [AI 接口文件](ai.json)。只有需要自动跟踪本机 Codex 会话时才考虑安装插件。插件仅改变灯色，iPhone 文字提醒通过直接调用发送。

## 启用前

让 Codex 主动推送前，先确认使用哪盏灯。单灯和灯环一起列出，包含离线设备。重名时按型号和尾号区分。未确认、离线或目标不匹配时停止发送。选择 Ring 24 时改用[双型号 Windows 配置器](../windows/README.md)或[灯环接口](ring24/ai.json)，不要使用单灯插件。

1. 核对是否已有联动，避免重复注册。获得用户明确授权后，从 `ai.json` 的 `codexPlugin.url` 下载，核对 `sha256`，再解压到固定目录并保留 `.agents`。具体安装命令见压缩包中的 `README.md`。
2. 确认 Codex CLI 支持插件，且运行环境可通过 `python` 启动 Python 3.10 或更高版本。在解压目录运行 `python -I -B plugins/lightsmart-signal --demo` 做离线检查。
3. 已配置时先运行 `python -I -B plugins/lightsmart-signal --check`。首次配置由用户在本机通过 `--configure` 输入[设备 ID 和开发者 Key](https://smart.c2345.com/developers/signal/#developer-key)。地区以轻智能「设置 → 地区」为准。Windows 和 macOS 可用 Python 的 `keyring` 将凭据保存在系统凭据管理器。不要在聊天、命令行、代码或日志中传递密钥。
4. `--check` 返回 `ready` 仅表示设备检查通过。重启 Codex 后，由用户在「设置 → Hooks」或 `/hooks` 核对并批准[六个事件](../plugins/lightsmart-signal/hooks/hooks.json)的执行路径。自动联动需用真实事件另行验证。

## 事件与隐私

- `UserPromptSubmit` 和 `PreModelRequest` 跟踪当前任务。`PostToolUse` 只在带选项的问题卡等待作答时触发橙色。权限审查、进度更新和普通提问均不触发。
- 多个会话共用单灯时，等待选择优先。全部答完后，仍有任务运行则恢复蓝色。`Stop`、`Interrupt` 和 `SessionEnd` 更新任务状态。
- 事件在本机处理。仅向所选地区发送灯光指令，不上传问题、回复、文件路径或工具参数。服务受理不代表实灯已亮。手动试灯需先征得同意。

## 停用

在 Hooks 页面停用联动。卸载按压缩包说明操作。仅在用户要求删除本机凭据时使用 `--forget`。在 App 撤销开发者 Key 会影响所有使用该密钥的工具。
