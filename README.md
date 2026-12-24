# LightSmart Signal · 轻智能开放灯

**离开电脑，也能看见 AI 的工作状态。** 桌上的灯亮蓝色，Codex 还在工作。变成橙色，就该回来确认授权了。用轻智能配对即可，无需自己开发 iPhone App。Muse、Gemini 和其他工具也可以通过开放 API 接入。

**See what your AI is doing without watching a screen.** Pair the light in the LightSmart iPhone app. Use the Codex plugin, or connect Muse, Gemini or any workflow that can send authenticated HTTPS requests. No iOS development required.

[接入指南 / Quick start](https://smart.c2345.com/developers/signal/) · [Codex 插件](docs/hooks.md) · [固件与外壳 / Downloads](https://github.com/lhrsoft/LightSmart-Signal/releases/latest)

[![Codex 正在等待运行测试的授权，旁边的开放灯亮起橙光。An amber light means Codex is waiting for approval.](docs/images/codex-approval.png)](https://smart.c2345.com/#signal-light)

*联动示意图 · [查看动态演示](https://smart.c2345.com/#signal-light)*

## Codex 的四种灯色

| 🔵 蓝色 | 🟠 橙色 | 🟢 绿色 | 🔴 红色 |
| --- | --- | --- | --- |
| 正在处理 | 等你授权 | 本轮回复结束 | 你中断了本轮 |
| Working | Waiting for approval | Reply finished | Interrupted |

轻按灯上的圆键可以熄灭当前提醒，下一条状态仍会点亮。授权需要回到 Codex 操作。绿灯只表示回复结束，任务结果请在原工具中查看。

## 选择你的接入方式

- **使用 Codex**　[安装插件并启用 Hooks](docs/hooks.md)，灯色就会随本机 Codex 的状态自动变化。插件只发颜色，无需 OpenAI API Key。
- **使用 Muse、Gemini 或其他工具**　让工具或它调用的自动化流程在状态变化时[发送一次 HTTPS 请求](https://smart.c2345.com/developers/signal/#direct)。例如报告生成后点亮绿灯。工具需要能触发事件、妥善保管密钥并主动发出请求。无需安装 Codex 插件。
- **自己组装**　用一块带可编程全彩灯的 ESP32 开发板，配上[开源固件](firmware/README.md)和[可打印外壳](hardware/PRINT.md)。也可以[自定义灯光](firmware/main/user_light.h)。

**iPhone 文字提醒（尚未开放）**　开放后，工具可以在点亮橙灯的同时，给你的 iPhone 发一句“请确认是否运行测试”。需要你在轻智能里主动开启通知。[查看文字提醒的接入条件](#颜色和文字提醒)

*iPhone text alerts are not live yet. The published Codex plugin sends colors only.*

## 第一次做开放灯

[Download firmware](https://smart.c2345.com/en/developers/signal/#downloads) for a blank ESP32-S3, C3, C5 or C6 board with an addressable RGB LED and at least 4 MB of flash. Follow the included README and the [pairing guide](firmware/README.md). The R4 enclosure fits the dual USB-C S3 board only.

1. 查看[板型表](docs/README.md#板型核对)，确认板上有可寻址全彩灯和至少 4 MB Flash。如果已经装好固件，直接看下一节。
2. 在[下载页](https://smart.c2345.com/developers/signal/#downloads)按芯片型号选择固件，核对 SHA-256，解压并按包内 `README.txt` 操作。完整镜像从 `0x0` 写入，会覆盖原分区和设置。**只能用于空白板，不要给已绑定的灯或窗帘灯控制器升级。**
3. 先在手机上配对并验证灯色。使用双 Type-C 无排针 S3 N16R8 的用户可以按[打印说明](hardware/PRINT.md)制作外壳。首次打印选 `Full.3mf` 结尾的文件，含底座、上盖、按键和挡片。

![S3 R4](print/preview.png)

## 通电后用手机添加

使用开放灯固件 **0.4.0** 和支持「开放灯」的轻智能 iOS App。开始前请确认 App 的「添加设备」里有「开放灯」选项。

1. **通电。** 打开 iPhone 蓝牙，允许轻智能使用蓝牙。未配对的灯通电后会开放 5 分钟配对。把手机放在灯旁边，在「添加设备」中核对蓝牙名称末六位，选择「开放灯」`LS-SG01`。
2. **核对开发板。** 按图示选择开发板，App 会自动匹配灯珠引脚。如果与板卡说明不符，点「灯珠引脚」，选常用 GPIO 或在[允许的范围](docs/README.md#灯珠引脚)内自定义。请勿逐个试遍引脚。
3. **确认蓝光。** 看到自己的灯闪蓝光后，在 60 秒内点手机上的「正在闪蓝光，继续」。无需按灯上的按钮。只有旧固件 0.2.0 需要按 App 提示轻按圆键并松开。
4. **连接 Wi-Fi。** 选择使用 WPA2 密码的 2.4 GHz 网络，核对灯和网络，再确认连接。App 自动处理配对凭据。保持供电，等灯重启并在首页显示在线。

只给自己信任的固件配网。原版固件通过加密蓝牙从手机接收 Wi-Fi 密码，密码不发给轻智能服务。蓝牙名称和闪光可以帮你找灯，无法验证第三方固件的来源。默认开发板的本地存储未加密，请勿交付仍保留网络信息的板子。

## 控制、换网与转让

- **试亮。** 在首页打开这盏灯，选择「常亮」或「呼吸」，设置颜色，在控制页拖动亮度滑杆，再点「应用」。初始亮度 60%，最高 100%，呼吸周期约 4 秒。电源开关立即生效。
- **连接。** 允许轻智能访问 iPhone 的本地网络。首次联网授权后，手机和灯在同一局域网时，App 优先直连，控制页显示「Wi-Fi 在线」。离家或无法直连时，若云端可用，会自动切换为「云端在线」。无需手动选择模式。首次绑定、同步设置和使用电脑插件都需要联网。
- **地区。** 只在 App「设置 → 地区」中更改。0.3.1 起，开放灯会随 App 切换，保持通电和联网，等设备确认即可。
- **提醒。** 新灯默认保持亮灯，已配对的灯沿用原设置。点右上角 ⓘ 打开「设备信息」，可调整「自动熄灯」。平时轻按圆键只会熄灭当前提醒。
- **换网。** 搜不到灯或要更换 Wi-Fi 时，等灯启动后长按圆键 5 秒再松开，从「添加设备」重新选择它。换网保留原账号、地区和灯光设置。裸板使用 BOOT 键，请勿在上电时按住。

转让前，保持灯联网，在原账号的 App 中解绑。等待设备收到撤销确认并重新进入配对状态。断网时可先长按换网，让设备恢复联网。重新绑定会分配新的设备 ID。仅在本地清除数据无法撤销账号上的绑定。

## 空白开发板首次烧录与可选诊断

已装好固件的灯配对只需供电。空白开发板首次使用需刷入固件。0.1.0 不支持蓝牙配网，0.2.0 支持按键确认，0.3.0 起支持手机确认和同网直连。0.3.1 增加跟随 App 地区切换，并改进低亮度下的颜色输出。0.4.0 支持常亮与呼吸、全范围亮度及灯效回读。

只使用空闲开发板，不能覆盖在用的窗帘灯或其他控制器。先核对型号、板载 RGB 引脚和串口。烧录时只接一根能传数据的 USB 线。下方可选的串口诊断使用 UART0，双口 S3 请接 USB 转串口下载口。

1. 在 ESP-IDF 5.5.2 的终端进入 `firmware`，按实际芯片运行一次 `idf.py set-target esp32s3`、`idf.py build`。可选目标为 `esp32s3`、`esp32c3`、`esp32c6`、`esp32c5`。首次构建需能取得 `espressif/mdns` 1.8.2 组件。板载 Flash 至少 4 MB，固件按 4 MB 布局构建。换目标前请备份自己的配置。
2. 确认端口正确并且可以覆盖这块板的固件，再运行 `idf.py -p COM5 flash`。文中的 COM5 是示例。macOS/Linux 用实际串口路径。此操作会改写固件和分区表，设备将重启。
3. 烧录后可直接按上面的步骤配对。若要先离线试灯，请在未配网时返回本目录，用 Python 3.10 以上的环境执行下列命令。示例为 GPIO 48 双口 S3。先退出其他串口监视器。

```sh
python -m pip install pyserial
python tools/signal_usb.py ports
python tools/signal_usb.py --port COM5 info
python tools/signal_usb.py --port COM5 preview --pin 48 --color amber --limit 3
```

等待灯亮后轻按 BOOT 再松手。灯应熄灭。再发一次 `preview`，把颜色换成 `blue`，应再次亮起。支持 red、green、blue、white、amber、off 和六位十六进制颜色。每次试灯最长 60 秒，无需账号或网络。回复 OK 代表固件接受了命令，是否真正发光需目视检查。试完再按[打印说明](hardware/PRINT.md)装壳。

## 自己编写灯光

改 `firmware/main/user_light.h` 的 `user_light`，输入输出均为 sRGB 格式的 0xRRGGBB。驱动会在最后一步转换灯珠输出并应用亮度上限，无需在脚本或自定义函数中重复校色。不要在此函数内等待、访问网络或记录敏感信息。黑场熄灯和按键由底层处理。改动后重新编译烧录。按键识别在 `firmware/main/button.h`，短按动作在 `firmware/main/main.c`。更改接线定义前请逐项核对开发板原理图。

## 用脚本、自动化流程或 AI 工具控制

接入[开放 API](https://smart.c2345.com/developers/signal/#direct)需要在可信环境中安全保存密钥，并能主动发送带身份验证的 HTTPS POST 请求。只有浏览网页的权限无法控制灯光。例如，用 Codex、Gemini 或 Muse 处理报告时，可由有权限的脚本在报告生成后点亮绿灯。这些仅是场景示例，实际可用性取决于所用工具、版本和权限。

在灯的控制页点右上角 ⓘ 打开「设备信息」，点「设备 ID」复制以 `sg-` 开头的完整编号。回到 App「设置」查看「地区」，在「开放 API」获取开发者密钥。

| 变量 | 填写内容 |
| --- | --- |
| `LIGHTSMART_REGION` | App「设置 → 地区」中的中国大陆填 `cn`，美国填 `us` |
| `LIGHTSMART_DEVICE_ID` | 完整设备 ID，请勿填写蓝牙名称或登记号 |
| `LIGHTSMART_KEY` | 开发者密钥，设为保密，勿写入固件、Hook 配置、截图或仓库 |

将变量配置在本机安全环境中，运行 [Python 示例](examples/signal_light.py)。也可以在自动化工具中按[请求示例](https://smart.c2345.com/developers/signal/green.json)设置地区地址、Bearer 认证和 JSON 正文。只向所选地区的轻智能接口发送密钥，禁止跟随重定向。每次事件都要由你的程序主动发出请求。

### 不想写脚本？把这段话交给 AI

先完成上面的配对和本机密钥配置。下面以“报告写完后亮绿灯”为例，适用于能在你的授权下读取本机配置并发送请求的工具。

> 本次报告生成后，请按 https://smart.c2345.com/developers/signal/green.json 的示例，让我的开放灯亮绿灯。只用本机已配置的地区、设备 ID 和开发者密钥。确认是我的开放灯后再发送。支持灯效时用 effectBody，否则用 body。查询回执，告诉我设备是否确认。只向所选地区的轻智能接口发送密钥，不跟随重定向，不显示密钥。缺少配置时请停下，告诉我缺哪一项。

### 在终端里发送颜色

```sh
python examples/signal_light.py 00FFCC --wait
python examples/signal_light.py message
python examples/signal_light.py off
```

支持模式的设备可使用[状态配色和灯效请求](docs/README.md#让程序发送提醒)。上述命令行示例和 0.1.0 插件保留旧版低亮行为。

只发送 `kind=color`，RGB 分量范围 0–1，黑色表示关灯。接口收到请求时返回 queued，加 --wait 可等待 device_applied 软件回执。队列有效期与亮灯时长分别设置。设备约每 2 秒取一次事件，同一时刻只保留一条待处理指令。事件适合日常提醒，不要用于生命安全、门禁或可靠报警。

## 颜色和文字提醒

**公开版本目前请只发送颜色。** [开放 API](https://smart.c2345.com/developers/#signal-message) 已支持可选的 `message` 字段。iPhone 推送正式开放后，在轻智能「设置 → 允许推送通知」打开开关，并允许 iPhone 显示通知。该开关适用于整个 App，关闭不影响灯光。

发送前检查两项条件。只有 `GET /api/v1/server` 返回 `phonePush: true`，且 `GET /api/v1/devices` 中目标开放灯的 `api.signalMessageVersion` 为 1，才在颜色请求中附加 `message`。任一条件不满足或无法确认，就省略这个字段。以下是两项条件都满足时的请求示例。

```json
{
  "kind": "color",
  "color": {"red": 1, "green": 0.52549, "blue": 0},
  "message": "报告已生成，请确认是否发送。"
}
```

通知标题取自这台 iPhone 上的设备名称。正文直接显示 `message`，无需加设备名或前缀，也不能传 `title`。例如手机会显示以下内容。

> **书桌提醒灯**<br>
> 报告已生成，请确认是否发送。

正文限一行，长度为 1–120 个 Unicode 码点。标题和正文都可能出现在锁屏上，请勿包含对话、口令或敏感信息。

手机和灯分别接收提醒。灯的 `device_applied` 回执只代表设备已执行指令。手机请另看 `channels.phonePush`，`not_enabled` 表示通知未启用，`accepted` 表示 Apple 已受理，不能证明手机已显示或用户已读。

## 可选示例 · Codex 插件

希望灯色跟随本机 Codex 的任务状态时，可按[插件说明](docs/hooks.md)选择和启用 Hooks。插件会在开始工作、需要授权、恢复工作、回复结束或中断时自动发送颜色。直接调用 API 无需安装插件。首次查看颜色映射无需设备或密钥。

```sh
python -I -B plugins/lightsmart-signal --demo
```

## 许可与验证

本目录自有代码、示例与外壳设计采用 [MIT](LICENSE)。不含轻智能 App、服务端源码或账号凭据。ESP-IDF 以及其第三方组件、工具和依赖各自保留原许可，见 [NOTICE](NOTICE.md)。未验证的项目和板型见[文档](docs/README.md)。
