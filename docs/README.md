# 开放灯技术资料

| 用途 | 资料 |
| --- | --- |
| 查看 AI 状态 | [单灯](../README.md) · [Ring 24](ring24/README.md) |
| Windows 连接与换灯 | [选择接收 Codex 状态的灯](../windows/README.md) |
| AI 接入 | [单灯接口](ai.json) · [灯环接口](ring24/ai.json) |
| 制作单灯 | [烧录与配对](setup.md) · [外壳打印与装配](../hardware/PRINT.md) |
| 维护 | [单灯固件](../firmware/README.md) · [Codex 事件](hooks.md) |

以下硬件资料仅适用于单灯 LS-SG01。**请勿向灯环或窗帘灯控制器写入单灯固件。**

## 板型核对

芯片型号只能决定固件目标。能否控制取决于开发板上是否焊有可寻址全彩灯、供电及引脚是否与图纸一致。普通电源灯、单色灯和三通道模拟灯不能用此固件。默认驱动单颗兼容 WS2812 的 GRB 彩灯。第三方同名板请核对原理图。

| 开发板 | RGB GPIO | 配网键 GPIO |
| --- | --- | --- |
| 本项目双 Type-C S3 N16R8，无排针 | 48 | 0 |
| [S3-DevKitC-1 初版 / v1.1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide_v1.1.html) | 48 / 38 | 0 |
| [S3-DevKitM-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitm-1/user_guide.html) | 48 | 0 |
| [C3-DevKitM-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c3/esp32-c3-devkitm-1/user_guide.html) / [C3-DevKitC-02](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c3/esp32-c3-devkitc-02/user_guide.html) | 8 | 9 |
| [C6-DevKitC-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c6/esp32-c6-devkitc-1/user_guide.html) / [C6-DevKitM-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c6/esp32-c6-devkitm-1/user_guide.html) | 8 | 9 |
| [C5-DevKitC-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c5/esp32-c5-devkitc-1/user_guide.html) | 27 | 28 |

配网键在开发板上的丝印通常为 BOOT。引脚默认按 [ESP-IDF 5.5.2 的开发板定义](https://github.com/espressif/esp-idf/blob/v5.5.2/examples/system/light_sleep/main/gpio_wakeup.c)。部分 GPIO 同时承担启动配置。禁止外加强拉或在上电时压住按键。运行后只将配网键引脚用作上拉输入。

## 灯珠引脚

按图示选择开发板，App 会自动填入灯珠引脚。核对板卡型号和版本，例如 S3-DevKitC-1 初版用 GPIO 48，v1.1 用 GPIO 38。实际接线不同时，点「灯珠引脚」选择常用 GPIO 或自定义。固件不会扫描或逐个尝试引脚。

| 芯片 | 常用 GPIO | 其他可选 GPIO |
| --- | --- | --- |
| S3 | 48、38、21、47 | 1、2、5–12、14–18 |
| C3 | 8、7、10 | 1、3–6 |
| C6 | 8 | 2、3、10、11、18–23 |
| C5 | 27 | 3、4 |

范围包含两端。表中列出的是[固件允许的输出](../firmware/main/protocol.h)。同一芯片的不同开发板可能占用不同引脚，请只选择原理图确认连接到可编程灯珠且没有其他用途的脚。窗帘灯的 GPIO 4 或 13 接线规则不适用于开放灯。

## R10 两款上盖

适配 1.5 mm 厚、双 Type-C、无排针的 S3 N16R8 开发板。金属口应伸出板边约 2 mm。一个底盒可换装 0.40 mm 环形上盖或整面透光上盖。两款均已在样板上试装，请按自己的主板和耗材核对卡扣、回弹、遮光和温升。

## 验证范围

S3 样板已验证配对和按键熄灭、恢复。C3、C6、C5 已检查构建和镜像，仍需核对实板。

本地检查可在含 `tests` 的项目根目录执行 `python -m unittest discover -s tests`。用 C11 编译器定义目标后执行主机测试，例如 `cc -std=c11 -DCONFIG_IDF_TARGET_ESP32S3=1 tests/test_button.c -lm -o test_button`，再运行生成的程序。其他芯片替换宏后缀。`tests/test_lan.c` 和 `tests/test_region.c` 还需要 ESP-IDF 中的 `cJSON.h` 与 `cJSON.c`。模拟串口、HTTP 与按键检查不能验证真实发光和无线连接。
