# LightSmart Signal · 轻智能开放灯

**看一眼灯色，就知道 AI 还在工作，还是在等你选择。**

开放灯采用通用 ESP32 开发板，固件和外壳开源，无需二次开发。电脑和灯不必连接同一个 Wi-Fi。

## 单灯 · 关注当前任务

Codex 写代码时，蓝灯呼吸。需要你选择时，灯变成橙色。AI 还可以把具体问题发到 iPhone。

[![Codex 等待选择，开放灯亮橙色，iPhone 显示文字提醒](docs/images/codex-approval.png)](https://smart.c2345.com/developers/signal/)

## Ring 24 · 同时关注多个 AI

Codex 在跑测试，Gemini 在整理资料，Muse 已经写完初稿。三项任务各自显示，不用来回切换窗口。**一台设备，最多同时显示 24 个 AI 任务的状态。**

[![Ring 24 用不同灯位同时显示多个任务的状态](docs/ring24/modes.svg)](https://smart.c2345.com/developers/ring24/)

## 让 AI 接入

把对应的接口文件链接交给能发送 HTTPS 请求的 AI，告诉它你想收到什么提醒。开发者 Key 只保存在可信工具的安全设置中，别发到聊天里。

| 设备 | 给 AI 的接口文件 | 使用指南 |
| --- | --- | --- |
| 单灯 LS-SG01 | [ai.json](docs/ai.json) | [中文](https://smart.c2345.com/developers/signal/) · [English](https://smart.c2345.com/en/developers/signal/) |
| Ring 24 LS-SG02 | [ai.json](docs/ring24/ai.json) | [中文](https://smart.c2345.com/developers/ring24/) · [English](https://smart.c2345.com/en/developers/ring24/) |

[单灯固件与外壳](https://smart.c2345.com/developers/signal/#downloads) · [技术资料](docs/README.md) · [MIT](LICENSE) · [第三方许可](NOTICE.md)
