# LightSmart Signal · 轻智能开放灯

**电脑在公司，家里的灯也能告诉你 AI 忙到哪一步。** 让 Codex 改网页，或让 Gemini、Muse 整理报告。工作时蓝灯呼吸，Codex 弹出需要你选择的问题卡时橙灯呼吸。本轮结束亮绿灯，中断亮红灯。电脑和灯各自联网即可，**无需连接同一个 Wi-Fi**，也不用自己开发 App。

*Follow Codex, Muse, Gemini or any AI tool that can send HTTPS requests. See progress on a physical light across networks and get optional details on your iPhone without building an app.* [English guide](https://smart.c2345.com/en/developers/signal/)

[![Codex 等待选择深灰或纯黑背景，开放灯亮橙色。使用 API 还可向 iPhone 发送文字提醒。Codex offers two choices. The lamp pulses amber. The iPhone notification is optional.](docs/images/codex-approval.png)](https://smart.c2345.com/#signal-light)

**在 iPhone 上看详情。** 在支持通知的版本中，打开轻智能「设置 → 允许推送通知」，并允许 iPhone 显示通知。自动化工具可在换色时[附上一句提醒](https://smart.c2345.com/developers/signal/#iphone-alerts)。现有 Codex 插件只发送灯色。

## Ring 24 · 一颗灯对应一项任务

开着三个 Codex 对话，一项正在运行，一项等你选择，另一项已经结束。灯环同时亮起蓝、橙、绿三颗灯。最多 4 台主机共用 24 个灯位，不用一直盯着电脑。空闲时，可以在轻智能里按图选灯效，或让一圈灯显示一天的进度。

[![任务四色、五种灯效和 24 小时时钟](docs/ring24/modes.svg)](docs/ring24/README.md)

[查看 iPhone 和 Windows 界面与操作教程](docs/ring24/README.md) · [在网页上试用灯环](https://smart.c2345.com/developers/signal/ring24/) · [English guide](https://smart.c2345.com/en/developers/signal/ring24/)

## 单灯 · 把这盏灯交给 AI

1. **配对。** 新灯通电后，长按配网键 5 秒再松开。看到蓝灯缓慢呼吸后，3 分钟内在轻智能「添加设备」中选「开放灯」，选择开发板，确认蓝灯后连接 Wi-Fi。无需等待开机灯效结束。
2. **复制 Key。** 打开「设置 → 开放 API → 创建开发者 Key」，确认后点「复制」。已有 Key 直接复制。剪贴板仅限这台 iPhone，2 分钟后失效。跨设备可用自己的加密密码管理器转存。
3. **安全配置。** 在可信工具的「密钥 / Secrets」中把 Key 保存为 `LIGHTSMART_KEY`。将 `LIGHTSMART_REGION` 设为轻智能「设置 → 地区」对应的值，中国大陆填 `cn`，美国填 `us`。Key 可以控制账号下的设备，**不要粘贴到聊天框**。

把下面这段话和任务一起发给能联网调用工具的 AI。

> 请按 https://smart.c2345.com/developers/signal/ai.json 把本次任务的状态显示在我的开放灯上。工作时蓝灯呼吸，只有弹出带选项的问题卡等我选择时才让橙灯呼吸。答完后仍有任务就恢复蓝色，全部结束亮绿灯，中断亮红灯。若我已同意接收文字且通知可用，亮橙灯时附上一句不含敏感信息的提醒。如果有多盏灯，先让我按名称选择。只从安全配置读取密钥，不要在聊天中索要或显示它。

本机 Codex 可选用 [LightSmart Signal 0.1.1 插件](docs/hooks.md)。多任务时，**等待选择**优先。权限检查和普通聊天不会触发橙灯。

## 自己做一盏单灯（LS-SG01）

给空白开发板下载[对应芯片的 0.4.3 固件](https://github.com/lhrsoft/LightSmart-Signal/releases/tag/v0.4.3)。收到提醒时，短按配网键熄灯，再按一下恢复刚才的颜色、亮度和灯效。

双 Type-C 的 S3 板可选[两款 R10 外壳](hardware/PRINT.md)，同一底盒可换环形或整面透光上盖。用一卷白色 PETG 即可打印。[下载双盖打印包](https://smart.c2345.com/downloads/signal/v0.4.3/LightSmart_Signal_S3_R10_PETG.zip)

[![R10 同一个底盒可装环形或整面透光上盖。R10 ring and full-window covers share one base.](hardware/preview.png)](hardware/PRINT.md)

[AI 接入文件](docs/ai.json) · [官网镜像](https://smart.c2345.com/developers/signal/#downloads) · [组装和配对](docs/setup.md) · [技术资料](docs/README.md) · [MIT](LICENSE) · [第三方许可](NOTICE.md)
