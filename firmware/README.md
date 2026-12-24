# LightSmart Signal firmware 0.4.3

Choose the [release for your chip](https://github.com/lhrsoft/LightSmart-Signal/releases/tag/v0.4.3) or build with ESP-IDF 5.5.2 and the mDNS component specified in `main/idf_component.yml`. Install only firmware you trust. Use a full image only on a blank board. It overwrites existing partitions and pairing data.

1. Starting with firmware 0.4.1, power on with the Pair button released. Once the light starts, **hold the Pair button for five seconds and release it**. Bluetooth pairing opens for three minutes. Repeat the long press if the window closes. Holding the Pair button during power-up can start download mode.
2. The blue LED slowly brightens and dims. If your board uses a different LED pin, you can still find it over Bluetooth before the LED lights up. Open **Add Device** in LightSmart, select the nearby Signal Light and choose your development board. If no preset fits, check the RGB LED data pin in the board's schematic before entering a supported GPIO number. The firmware never scans pins.
3. Once you see the blue light on the selected board, confirm it in the app within 60 seconds and choose your 2.4 GHz Wi-Fi network. Only firmware 0.2.0 requires a short press of the Pair button to confirm the light.

After initial registration, the lamp reconnects to the saved network on startup. To change Wi-Fi, hold the Pair button for five seconds and release it. The existing account stays linked. After unlinking a lamp, wait for it to restart and use the same long press to pair it again.

The app can use the same Wi-Fi network for local control. A new light stays on until dismissed, switched off or replaced by another signal unless you set a timer.

## Recall the current signal in 0.4.3

Press the Pair button briefly to turn off an active signal. Press it again to restore its color, brightness and effect. A breathing signal resumes at peak brightness. A configured timer starts a new interval. This works offline and does not send another phone notification.

A new command takes over immediately. The button can only recall a signal hidden by the button during the current boot. Remote off, timer expiry and restart clear recall. A short press during the startup animation still skips it.

Choose **Settings → Region** in the app to change the service region on a supported server. The lamp tries the new endpoint for up to 30 seconds and saves the change only after a signed acknowledgement. An interrupted or failed switch keeps the last confirmed region.

## Startup and registration since 0.4.2

On power-up, a low-brightness color cycle runs for up to one minute. The final ten seconds fade to black on a paired board or to a soft white pulse on an unpaired board. A brief Pair press dismisses the animation. A light command, including off, takes priority. You can enter pairing without waiting. A routine configuration sync or Wi-Fi reconnect does not restart the animation.

After Wi-Fi setup the light pulses cyan until it receives a valid service response or the registration indicator times out after about 45 seconds. A software restart during setup may briefly pause the pulse. Check the app for the final registration result. These indicators leave the logical power state and any user timer unchanged.

## Color and effects

Firmware 0.4.0 and later support steady light and a four-second breathing cycle for notifications. The lamp runs the effect locally, even without internet access. Press the Pair button once to dismiss either effect. Animation frames never restart the timer.

For a nonzero sRGB color, set `effect` to `steady` or `breathe` and include the desired brightness in the color. For example, red at 60% has an sRGB value of `0x990000` (10027008 in JSON). Explicit effects use the full 0–255 range. A color without `effect` uses steady light with the existing low brightness limit of 1–32.

For power commands, send only `rgb` with the usual request metadata. Use `0` to turn off and `-1` to restore the previous color, effect and limit. The first power-on after a restart uses steady amber at 60%.

Local responses include `rgb` (the selected sRGB color while on, zero while off), `effect`, the effective `ceiling` and `frameRGB` (the current LED output in 0xRRGGBB order). During a breathing cycle, `frameRGB` can reach zero while `on` stays true. The driver converts the color once after `user_light`. Do not pre-correct the RGB channels.

See [the board list](../docs/README.md) and [initial flashing guide](../docs/setup.md). UART0 (115200 baud) is optional for diagnostics. On firmware 0.4.1 and later, the `info` command reports whether provisioning is active. Never flash a Signal image over a curtain controller.
