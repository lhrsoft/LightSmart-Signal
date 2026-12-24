# Dependencies

This source kit contains original firmware application sources, examples, tests and CAD for LightSmart Signal. It does not include the mobile app, server, production configuration, Espressif SDK, vendor drawings or binary firmware.

- [ESP-IDF v5.5.2](https://github.com/espressif/esp-idf/tree/v5.5.2) is a separate installation. Its Apache-2.0 license and the individual licenses of SDK components and binary libraries apply.
- [esptool](https://github.com/espressif/esptool) and [pySerial](https://github.com/pyserial/pyserial) are external programs or libraries. The optional image merger targets esptool 4.x.
- [keyring](https://github.com/jaraco/keyring) is optional for access to native Windows and macOS credential stores. It is not bundled with the plugin.
- [CadQuery](https://github.com/CadQuery/cadquery), [trimesh](https://github.com/mikedh/trimesh), VTK and Pillow are external dependencies for CAD regeneration or illustration.

When distributing compiled firmware, review the licenses and notices for the exact SDK components and libraries linked into the image. This source kit does not grant rights to third-party brands or services.
