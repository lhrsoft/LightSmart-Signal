# 开放灯单灯 · 烧录与配对

已装好固件，可直接按[官网配网提示](https://smart.c2345.com/developers/signal/#setup)添加设备。

## 空白开发板

1. 核对[板型和灯珠引脚](README.md#板型核对)。板上须有可寻址全彩灯及至少 4 MB Flash。烧录时只接一根数据 USB 线，断开外部供电和灯串。
2. 在[下载页](https://github.com/lhrsoft/LightSmart-Signal/releases/tag/v0.4.3)按芯片选择单灯固件，核对 SHA-256，按包内说明烧录。**完整镜像从 `0x0` 写入，会覆盖分区和设置。仅限空白板，禁止用于在用设备、灯环或窗帘灯控制器。**
3. 烧录后，松开配网键再通电。长按配网键 **5 秒**后松开。打开轻智能「添加设备」，在 3 分钟内选 LS-SG01 和对应的开发板。部分板子选好后才亮蓝灯，仍未亮请核对[灯珠引脚](README.md#灯珠引脚)。
4. 确认目标灯蓝色呼吸，在 60 秒内点「已看到蓝灯，继续」，选择 2.4 GHz WPA2 网络。登记时青色呼吸，保持供电，等 App 显示在线。
5. 选择颜色并点「应用」试灯。双 Type-C S3 开发板可按[装配说明](../hardware/PRINT.md)打印外壳。

只向可信固件提供网络信息。原版固件通过加密蓝牙接收 Wi-Fi 密码。默认开发板本地存储未加密。转让前，保持设备在线，从原账号解除绑定，确认清除网络信息后再交付。仅清除本地数据无法解除账号绑定。

## 换网

长按配网键 **5 秒**后松开，从「添加设备」重新连接。换网保留原账号和设置。

## 从源码构建与离线诊断

只使用空闲开发板，不能覆盖在用的窗帘灯或其他控制器。先核对型号、板载 RGB 引脚和串口。烧录时只接一根能传数据的 USB 线。下方可选的串口诊断使用 UART0，双口 S3 请接 USB 转串口下载口。

1. 在 ESP-IDF 5.5.2 的终端进入 `firmware`，按实际芯片运行一次 `idf.py set-target esp32s3`、`idf.py build`。可选目标为 `esp32s3`、`esp32c3`、`esp32c6`、`esp32c5`。首次构建需能取得 `espressif/mdns` 1.8.2 组件。板载 Flash 至少 4 MB，固件按 4 MB 布局构建。换目标前请备份自己的配置。
2. 确认端口正确并且可以覆盖这块板的固件，再运行 `idf.py -p COM5 flash`。文中的 COM5 是示例。macOS/Linux 用实际串口路径。此操作会改写固件和分区表，设备将重启。
3. 烧录后可直接按上面的步骤配对。若要先离线试灯，请在未配网时返回项目根目录，用 Python 3.10 以上的环境执行下列命令。示例为 GPIO 48 双口 S3。先退出其他串口监视器。

```sh
python -m pip install pyserial
python tools/signal_usb.py ports
python tools/signal_usb.py --port COM5 info
python tools/signal_usb.py --port COM5 preview --pin 48 --color amber --limit 3
```

`info` 中的 `provisioning` 表示是否处于配网状态。预览最长 60 秒，短按配网键结束。命令返回 OK 代表固件已接受请求，实际发光需目视确认。

## 自己编写灯光

改 `firmware/main/user_light.h` 的 `user_light`，输入输出均为 sRGB 格式的 0xRRGGBB。驱动会在最后一步转换灯珠输出并应用亮度上限，无需在脚本或自定义函数中重复校色。不要在此函数内等待、访问网络或记录敏感信息。黑场熄灯和按键由底层处理。改动后重新编译烧录。按键识别在 `firmware/main/button.h`，短按动作在 `firmware/main/main.c`。更改接线定义前请逐项核对开发板原理图。

## 许可

本项目自有代码、示例和外壳设计采用 [MIT](../LICENSE)。不含轻智能 App、服务端源码或账号凭据。第三方组件保留原许可，见 [NOTICE](../NOTICE.md)。
