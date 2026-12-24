# LightSmart Signal · 轻智能开放灯

**电脑在公司，家里的灯也能告诉你 AI 忙到哪一步。** 让 Codex 改网页，或让 Gemini、Muse 整理报告。工作时亮蓝灯，等你确认时变橙，本轮结束变绿，中断变红。电脑和灯各自联网即可，**无需连接同一个 Wi-Fi**，也不用自己开发 App。

*Follow AI tasks across networks. Blue means working, amber needs your approval, green marks the end of a reply, and red means interrupted.* [English guide](https://smart.c2345.com/en/developers/signal/)

[![Codex 等待授权，开放灯亮橙色，iPhone 显示设备名和是否允许运行测试的消息。Codex needs approval, the lamp turns amber and the iPhone previews the question.](docs/images/codex-approval.png)](https://smart.c2345.com/#signal-light)

**iPhone 消息预览**　灯色告诉你什么时候需要回来，手机消息说明要确认什么。文字推送暂未向公众开放，现有 Codex 插件只发送灯色。

## 把这盏灯交给 AI

1. **配对。** 在轻智能「添加设备」中选「开放灯」，按提示连接 Wi-Fi，等首页显示在线。
2. **复制 Key。** 打开「设置 → 开放 API → 创建开发者 Key」，确认后点「复制」。已有 Key 直接复制。剪贴板仅限这台 iPhone，2 分钟后失效。跨设备可用自己的加密密码管理器转存。
3. **安全配置。** 在可信工具的「密钥 / Secrets」中把 Key 保存为 `LIGHTSMART_KEY`。将 `LIGHTSMART_REGION` 设为轻智能「设置 → 地区」对应的值，中国大陆填 `cn`，美国填 `us`。Key 可以控制账号下的设备，**不要粘贴到聊天框**。

把下面这段话和任务一起发给能联网调用工具的 AI。

> 请按 https://smart.c2345.com/developers/signal/ai.json 把本次任务的状态显示在我的开放灯上。开始工作亮蓝灯，需要我确认亮橙灯，回复结束亮绿灯，中断亮红灯。如果有多盏灯，先让我按名称选择。只从安全配置读取密钥，不要在聊天中索要或显示它。

自动跟随每个状态需要工具提供相应事件。使用本机 Codex 时可[安装插件](docs/hooks.md)。

[AI 接入文件](docs/ai.json) · [固件与外壳下载](https://github.com/lhrsoft/LightSmart-Signal/releases/latest) · [组装和配对](docs/setup.md) · [技术资料](docs/README.md) · [MIT](LICENSE) · [第三方许可](NOTICE.md)
