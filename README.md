# LightSmart Signal · 轻智能开放灯

**看一眼灯色，就知道 AI 的工作状态。**

开放灯采用通用 ESP32 开发板，固件和外壳开源，无需二次开发。电脑和灯不必连接同一个 Wi-Fi。

**单灯**　蓝灯表示工作中，橙灯表示等待选择。Codex 还可以把问题发到 iPhone。

[![Codex 等待选择，开放灯亮橙色，iPhone 收到问题](docs/images/codex-approval.png)](https://smart.c2345.com/developers/signal/)

**Ring 24**　一个灯环，同时显示多个 AI 的工作状态，最多 24 项任务。

[![Ring 24 同时显示多项任务的状态](docs/ring24/modes.svg)](https://smart.c2345.com/developers/ring24/)

## 获取设备 ID 与密钥

- **设备 ID**　轻智能 App → 选灯 → 右上角 ⓘ → 点「设备 ID」复制
- **开发者 Key**　轻智能 App → 设置 → 开放 API → 创建或复制开发者 Key

请将密钥保存在安全设置中，勿粘贴至对话。

## AI 接入

Codex 可按接入文件为单灯烧录固件、安装 Windows 配置器。

[单灯](https://smart.c2345.com/developers/signal/ai.json) · [Ring 24](https://smart.c2345.com/developers/ring24/ai.json) · [Windows 配置器源码](windows/README.md)
