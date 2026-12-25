# Changelog

## 1.1.0

### Security

- **ESP32 access points with a password are now encrypted.** Earlier versions started an open network if the
  config set a `password` without an `authmode`, as the README sample and the built-in recovery access point did.
  A password now means WPA2 unless you set `authmode` or `security` yourself. If you use the access point on an
  ESP32, please upgrade.

### Before you upgrade

- **Check that your access point password has 8 to 63 characters.** If the board rejects it, the access point now
  stays off instead of starting with default settings.
- Saving in the web config page now replies first and reconnects afterwards.
- A failed network scan now also sends `connection_failed` to your callbacks.

### Added

- Install with `mpremote mip install github:mitchins/micropython-wifimanager`.
- A compiled package for the ESP8266, which runs out of memory loading the source file. See the README.
- `"hidden": true` on a network, to join one that doesn't broadcast its name.
- `setup_network_async()`, to connect from your own async code without blocking other tasks.

### Fixed

- Background management and the web config page no longer block other asyncio tasks. A network scan still pauses
  them for 2 to 3 seconds, as MicroPython has no asynchronous scan.
- The fallback access point now starts even if the network scan fails.
- The web config page keeps running if the settings you save can't be applied.

### Tested on

ESP32-C3 (MicroPython 1.25.0) and a D1 mini (ESP8266, MicroPython 1.29.0). Not tested on a Pico W. The failed scan
fix was tested with a simulated failure only.
