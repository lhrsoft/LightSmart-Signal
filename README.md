# LightSmart Signal · 轻智能开放灯

**看一眼灯色，就知道 AI 的工作状态。**

开放灯采用通用 ESP32 开发板，固件和外壳开源，无需二次开发。电脑和灯不必连接同一个 Wi-Fi。

**开放灯 LS-SG01 · 用灯色显示 AI 工作状态**

[![Codex 等待选择，开放灯 LS-SG01 亮橙灯，iPhone 收到问题](https://cdn.jsdelivr.net/gh/lhrsoft/LightSmart-Signal@f8eaf456807078fb588c9c81d7cd104e9fe366c6/docs/images/ls-sg01.svg)](https://smart.c2345.com/developers/signal/)

**开放灯 Ring 24 LS-SG02 · 同时查看多个 AI，最多 24 个任务**

[![Windows 配置器显示 Ring 24 的任务灯色和本机灯位](https://cdn.jsdelivr.net/gh/lhrsoft/LightSmart-Signal@4175105169ce53e592e1bbe0cd06055f16b8347b/docs/ring24/windows.png)](https://smart.c2345.com/developers/ring24/)

## 获取设备 ID 与密钥

- **设备 ID**　轻智能 App → 选灯 → 右上角 ⓘ → 点「设备 ID」复制
- **开发者 Key**　轻智能 App → 设置 → 开放 API → 创建或复制开发者 Key

请将密钥保存在安全设置中，勿粘贴至对话。

## AI 接入

在[单灯指南](https://smart.c2345.com/developers/signal/)或[Ring 24 指南](https://smart.c2345.com/developers/ring24/)点「复制接入指令」，粘贴到 Codex。逐台勾选开放灯 01 和 Ring 24。可同时使用两款灯，01 汇总显示，Ring 24 每项任务一颗灯。确认连接 Ring 24 后，灯环切回 AI 状态。点配置器里的状态，可用一个空闲灯位试灯 8 秒。

**iPhone 提醒。** Windows 配置器连接后，在轻智能「设置」里打开「允许推送通知」，并允许系统通知。Codex 的每张待答选择卡只提醒一次，双灯也一样。

**先选灯，再推送。** Codex 和 Gemini 在推送前会请你确认目标。可选一盏或每种型号各一盏，重名时核对尾号。仅暂停离线灯，不自动换灯。要切换设备，打开配置器，点「更换设备」。

| 工作中 · 蓝色呼吸 | 等待选择 · 橙色呼吸 | 已完成 · 绿色常亮 | 已中断 · 红色常亮 |
| --- | --- | --- | --- |
| `#298BFF` | `#FF8600` | `#00DA58` | `#FF2828` |

[单灯接入文件](https://smart.c2345.com/developers/signal/ai.json) · [灯环接入文件](https://smart.c2345.com/developers/ring24/ai.json) · [Windows 配置器源码](windows/README.md)
