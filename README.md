# LightSmart Signal · 轻智能开放灯

**看一眼灯色，就知道 AI 的工作状态。**

开放灯采用通用 ESP32 开发板，固件和外壳开源，无需二次开发。电脑和灯不必连接同一个 Wi-Fi。

**开放灯 LS-SG01 · 用灯色显示 AI 工作状态**

[![Codex 等待选择，开放灯 LS-SG01 亮橙灯，iPhone 收到问题](https://cdn.jsdelivr.net/gh/lhrsoft/LightSmart-Signal@f8eaf456807078fb588c9c81d7cd104e9fe366c6/docs/images/ls-sg01.svg)](https://smart.c2345.com/developers/signal/)

**开放灯 Ring 24 LS-SG02 · 同时查看多个 AI，最多 24 个任务**

[![Windows 配置器显示 Ring 24 的任务灯色和本机灯位](https://cdn.jsdelivr.net/gh/lhrsoft/LightSmart-Signal@19ea8d797e2dfe4f91182bab02df5f44d2977595/docs/ring24/windows.png)](https://smart.c2345.com/developers/ring24/)

## 获取设备 ID 与密钥

- **设备 ID**　轻智能 App → 选灯 → 右上角 ⓘ → 点「设备 ID」复制
- **开发者 Key**　轻智能 App → 设置 → 开放 API → 创建或复制开发者 Key

请将密钥保存在安全设置中，勿粘贴至对话。

## AI 接入

在[单灯指南](https://smart.c2345.com/developers/signal/)或[Ring 24 指南](https://smart.c2345.com/developers/ring24/)点「复制接入指令」，粘贴到 Codex。Windows 配置器支持两种设备。确认连接 Ring 24 后，灯环切回 AI 状态。点配置器里的状态，可用一个空闲灯位试灯 8 秒。

**先选灯，再推送。** Codex 主动推送前会请你确认目标。账号有多盏灯时，按名称和型号选一盏，重名再核对尾号。离线时暂停，不会改发到另一盏。要切换设备，打开配置器，点「更换设备」。

[单灯接入文件](https://smart.c2345.com/developers/signal/ai.json) · [灯环接入文件](https://smart.c2345.com/developers/ring24/ai.json) · [Windows 配置器源码](windows/README.md)
