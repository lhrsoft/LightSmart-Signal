# LightSmart Signal · 轻智能开放灯

**看一眼灯色，就知道 AI 的工作状态。**

开放灯采用通用 ESP32 开发板，固件和外壳开源，无需二次开发。电脑和灯不必连接同一个 Wi-Fi。

**开放灯 LS-SG01 · 用灯色显示 AI 工作状态**

[![Codex 等待选择，开放灯 LS-SG01 亮橙灯，iPhone 收到问题](https://cdn.jsdelivr.net/gh/lhrsoft/LightSmart-Signal@f8eaf456807078fb588c9c81d7cd104e9fe366c6/docs/images/ls-sg01.svg)](https://smart.c2345.com/developers/signal/)

**开放灯 Ring 24 LS-SG02 · 同时查看多个 AI，最多 24 个任务**

[![Ring 24 桌面小组件示例，两台主机共 4 项进行中、1 项已完成](https://cdn.jsdelivr.net/gh/lhrsoft/LightSmart-Signal@5ce8aa05f6416ffbc597be9526f3128c3c4fc32d/docs/ring24/windows.png)](https://smart.c2345.com/developers/ring24/)

## 获取设备 ID 与密钥

- **设备 ID**　轻智能 App → 选灯 → 右上角 ⓘ → 点「设备 ID」复制
- **开发者 Key**　轻智能 App → 设置 → 开放 API → 创建或复制开发者 Key

请将密钥保存在安全设置中，勿粘贴至对话。

## AI 接入

在[单灯指南](https://smart.c2345.com/developers/signal/)或[Ring 24 指南](https://smart.c2345.com/developers/ring24/)点「复制接入指令」，粘贴到 Codex。确认使用哪盏灯，也可两款同时用。离线时不会自动换灯。

**等待选择时亮橙灯。** 收到答复或取消信号后，继续工作的任务恢复蓝灯。单灯优先提示等待选择，灯环分别显示各项任务。保留的绿灯只占灯位。

**Ring 24 任务概览。** Windows 桌面小组件和轻智能「AI 任务」可查看各台主机的任务、进度和待答问题。默认同步详情，在「通知与同步」选择「通用提醒」可仅共享状态。

**iPhone 提醒。** 在轻智能「设置」中开启「允许推送通知」。问题可能显示在锁屏上。

| 工作中 · 蓝色呼吸 | 等待选择 · 橙色呼吸 | 已完成 · 绿色常亮 | 已中断 · 红色常亮 |
| --- | --- | --- | --- |
| `#298BFF` | `#FF8600` | `#00DA58` | `#FF2828` |

[单灯接入文件](https://smart.c2345.com/developers/signal/ai.json) · [灯环接入文件](https://smart.c2345.com/developers/ring24/ai.json) · [Windows 配置器源码](windows/README.md)
