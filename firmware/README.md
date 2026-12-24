# LightSmart Signal firmware

Build with ESP-IDF 5.5.2 and the mDNS component specified in `main/idf_component.yml`. Install only firmware you trust. Use a full image only on a blank board.

1. Power on a new board running firmware 0.4.0. Bluetooth pairing is available for five minutes.
2. Open **Add Device** in LightSmart, select the nearby Signal Light and choose your development board. If no preset fits, check the RGB LED data pin in the board's schematic before entering a supported GPIO number. The firmware never scans pins.
3. Confirm the flashing blue LED in the app and choose your Wi-Fi network. Firmware 0.2.0 still requires a short button press to confirm the light.

After initial registration, the app can use the same Wi-Fi network for local control. A new light stays on until dismissed, switched off or replaced by another signal unless you set a timer. Press the button briefly to dismiss the current light. To change Wi-Fi, hold the button for five seconds and release it. The existing account stays linked.

Choose **Settings → Region** in the app to change the service region on a supported server. The lamp tries the new endpoint for up to 30 seconds and saves the change only after a signed acknowledgement. An interrupted or failed switch keeps the last confirmed region.

## Color and effects

Firmware 0.4.0 supports steady light and a four-second breathing cycle. The lamp runs the effect locally, even without internet access. Press the button once to dismiss either effect. Animation frames never restart the timer.

For a nonzero sRGB color, set `effect` to `steady` or `breathe` and include the desired brightness in the color. For example, red at 60% has an sRGB value of `0x990000` (10027008 in JSON). Explicit effects use the full 0–255 range. A color without `effect` uses steady light with the existing low brightness limit of 1–32.

For power commands, send only `rgb` with the usual request metadata. Use `0` to turn off and `-1` to restore the previous color, effect and limit. The first power-on after a restart uses steady amber at 60%.

Local responses include `rgb` (the selected sRGB color while on, zero while off), `effect`, the effective `ceiling` and `frameRGB` (the current LED output in 0xRRGGBB order). During a breathing cycle, `frameRGB` can reach zero while `on` stays true. The driver converts the color once after `user_light`. Do not pre-correct the RGB channels.

See [the project guide](../README.md) for supported boards and initial flashing. UART0 (115200 baud) is optional for diagnostics. Never flash a Signal image over a curtain controller.
