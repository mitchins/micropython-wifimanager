# Roadmap

Small releases every 6-12 months.

## 1.1: Reliability and install

"Code done" means implemented and tested off-device; the hardware checks are still open.

| Issue | Status |
|---|---|
| #13 Install with `mip` | Code done; needs a board install and a PyPI release |
| #14 Stop blocking other asyncio tasks | Works on ESP32-C3 and ESP8266; needs a Pico W check |
| #15 Hidden networks | ESP8266 joins a hidden ESP32-C3 network; an ESP32-C3 could not reliably join a hidden ESP8266 one, even without this library, so it needs a check against a real router |
| #16 Start the fallback AP when the scan fails | Code done |
| #17 AP is open when only a password is set | Fixed and checked on ESP32-C3; ESP8266 was already encrypted |
| #20 ESP8266 cannot load the source file | Compiled `mip` package added; reducing memory use is left for 1.2 |

## 1.2: Network identity

- [ ] Hostname setting
- [ ] Optional static IP per network
- [ ] WiFi power-saving setting (`pm`)
- [ ] Reduce memory use on the ESP8266, such as an optional config server module

## 1.3: Link health

- [ ] Optional connectivity check that reconnects a dead link
- [ ] Optional move to a stronger access point
- [ ] Callback when the number of devices on the access point changes (an app can forward it to MQTT)

## Every release

- [ ] Run tests on MicroPython in CI, not only CPython
- [ ] Prefer `asyncio` over `uasyncio`
- [ ] Move from `ifconfig()` to `ipconfig()`, with a fallback for older firmware
- [ ] Rebuild the ESP8266 package after changing `wifi_manager.py`, using the version CI pins: `pip install mpy-cross==1.29.0.post2`, then `mpy-cross -s wifi_manager.py -o esp8266/wifi_manager.mpy wifi_manager/wifi_manager.py`
- [ ] Smoke-test an ESP32, an ESP8266 and a Pico W

---

# Archive: 1.0 issue responses and test plan

All issues below are closed. The `upip` steps no longer apply to current MicroPython.

## Ready for Closure (Fixed in develop branch)

### Issue #1: "Can not install by upip" 
- **Creator**: @iBobik (Nov 16, 2018)
- **Status**: ✅ FIXED
- **Fix**: Added fallback handling for missing `sdist_upip` dependency in `setup.py`
- **Response**: "Fixed in develop branch. The setup.py now handles missing sdist_upip gracefully with proper fallback. Please test with `upip.install('micropython-wifimanager')` and confirm this resolves your installation issue."

### Issue #4: "upip install fails"
- **Creator**: @deimi (May 7, 2020) 
- **Status**: ✅ FIXED
- **Fix**: Same as #1 - setup.py packaging improvements + version URL fix
- **Response**: "This should be resolved by the same fix as Issue #1. The packaging has been improved to handle upip installation failures. Please test and let us know if you still encounter issues."

### Issue #3: "WiFiManager Generates a Traceback/OSError: [Errno 5] EIO on TinyPico"
- **Creator**: @wwestrup (Feb 25, 2020)
- **Status**: ✅ LIKELY FIXED  
- **Fix**: Added comprehensive OSError handling in network operations (scan, connect, AP config)
- **Response**: "Added comprehensive error handling for hardware compatibility issues in the develop branch. The code now gracefully handles OSError exceptions during network scanning, connection attempts, and AP configuration. Please test on your TinyPico and confirm if this resolves the EIO errors."

## Feature Requests (IMPLEMENTED in develop branch)

### Issue #6: "Feature Request: Execute callback function when wifi connection state changes"
- **Creator**: @jonathanfoster (May 31, 2021)
- **Status**: ✅ IMPLEMENTED
- **Implementation**: Added complete connection state callback system with 4 event types
- **Features**: 
  - `WifiManager.on_connection_change(callback)` registration
  - Events: connected, disconnected, ap_started, connection_failed
  - Rich event data (SSID, IP, failed networks)
  - Multiple callback support with exception handling
- **Response**: "Implemented! The develop branch now includes a comprehensive connection state callback system. You can register callbacks with `WifiManager.on_connection_change(your_function)` to receive events for 'connected', 'disconnected', 'ap_started', and 'connection_failed'. Each event includes relevant data like SSID, IP address, etc. Perfect for LED indicators, logging, or application logic. Please test and let us know how it works for your use case!"

### Issue #7: "Feature Request: Provide a REST API to interact with config file"  
- **Creator**: @jonathanfoster (May 31, 2021)
- **Status**: ✅ IMPLEMENTED
- **Implementation**: Added lightweight web configuration interface with HTTP server
- **Features**:
  - HTTP server on port 8080 with browser-based JSON editor
  - HTTP Basic Authentication (admin/password)
  - Live JSON validation and auto-restart after changes
  - Zero dependencies - pure socket + asyncio implementation
- **Response**: "Implemented! The develop branch includes a web configuration interface that's much easier than WebREPL file transfers. Add `\"config_server\": {\"enabled\": true, \"password\": \"yourpass\"}` to your config, then browse to `http://[device-ip]:8080` with username 'admin'. You can edit the JSON configuration directly in the browser with live validation. The AP fallback mechanism provides a safety net for bad configs. Please test and let us know what you think!"

## Closed Issues

### Issue #2: "Webrepl is accessible everywhere if used for AP"
- **Creator**: @iBobik (Apr 25, 2019)
- **Status**: ✅ CLOSED - WORKING AS INTENDED
- **Resolution**: This is expected MicroPython WebREPL behavior, not a WiFiManager issue
- **Response**: "This is expected MicroPython WebREPL behavior when you enable it. WebREPL binds to all interfaces by design. If security is a concern: 1) Set `enables_webrepl: false` in your AP config, 2) Configure WebREPL password via `webrepl_cfg.py`, or 3) Use `start_policy: \"never\"` to disable AP entirely. The WiFiManager gives you control over when WebREPL starts - the security model is handled by MicroPython itself."

## Summary

**Ready for Device Testing & Closure:**
- Issues #1, #3, #4: Bug fixes requiring hardware confirmation
- Issues #6, #7: Feature implementations ready for user feedback  
- Issue #2: Already closed as working-as-intended

**Major Improvements in develop branch:**
- ✅ Packaging fixes for upip installation
- ✅ Hardware compatibility error handling  
- ✅ Connection state callback system
- ✅ Web configuration interface
- ✅ Updated system flow diagram
- ✅ Modern Mermaid diagrams

**Next Steps:**
1. Test develop branch on actual hardware
2. Respond to issues with pre-written templates above
3. Merge to master when confirmed working
4. Consider release tag for new features

All responses are ready to copy/paste after hardware testing confirms the fixes work!

## Hardware Testing Plan

### **Pre-Test Setup**
```bash
# 1. Flash latest MicroPython 1.24.0 for ESP32-C6
# 2. Copy develop branch files to device:
#    - wifi_manager/wifi_manager.py → /lib/wifi_manager.py
#    - Create test networks.json
```

### **Core Functionality Tests (30 minutes)**

#### **Test 1: Basic Installation & Import**
```python
# Test the packaging fixes (Issues #1, #4)
import upip
upip.install('micropython-wifimanager')  # Should work without errors

# Or manual test:
from wifi_manager import WifiManager
print("✅ Import successful")
```

#### **Test 2: Hardware Compatibility (Issue #3)**
```python
# Test OSError handling on ESP32-C6
WifiManager.setup_network()  # Should not crash with traceback
# Watch for graceful error messages instead of crashes
```

#### **Test 3: Connection Scenarios**
```json
// Create /networks.json with known good + bad networks
{
  "schema": 2,
  "known_networks": [
    {"ssid": "YourActualWiFi", "password": "realpass", "enables_webrepl": false},
    {"ssid": "NonExistentNetwork", "password": "fake", "enables_webrepl": false}
  ],
  "access_point": {
    "config": {"essid": "ESP32-Test", "password": "testpass123"},
    "enables_webrepl": false,
    "start_policy": "fallback"
  }
}
```

```python
# Test connection flow
result = WifiManager.setup_network()
print(f"Setup result: {result}")
# Verify: connects to real network OR falls back to AP
```

### **New Features Tests (20 minutes)**

#### **Test 4: Connection Callbacks (Issue #6)**
```python
events = []
def test_callback(event, **kwargs):
    events.append(f"{event}: {kwargs}")
    print(f"📡 {event}: {kwargs}")

WifiManager.on_connection_change(test_callback)

# Trigger events by:
# 1. Connecting to WiFi
# 2. Manually disconnect (turn off router briefly)  
# 3. Check events list has 'connected' and 'disconnected'
```

#### **Test 5: Web Config Interface (Issue #7)**
```json
// Add to networks.json
"config_server": {"enabled": true, "password": "testpass"}
```

```python
WifiManager.setup_network()  # Should auto-start web server
# Then browse to http://[esp32-ip]:8080
# Login: admin / testpass
# Verify: can load and save config
```

### **Async Management Test (10 minutes)**

#### **Test 6: Long-running Async Management**
```python
import uasyncio as asyncio
import logging

logging.basicConfig(level=logging.INFO)

# Test callback + web server + async management together
WifiManager.on_connection_change(test_callback)
WifiManager.start_managing()

# Let run for 2-3 minutes, watch for:
# - No crashes or memory leaks
# - Periodic connection checks (every 10s)
# - Web server remains responsive
asyncio.get_event_loop().run_forever()
```

### **Pass/Fail Criteria**

#### **✅ PASS Requirements:**
- [ ] No import/installation errors (fixes #1, #4)
- [ ] No OSError crashes on network operations (fixes #3)
- [ ] Successfully connects to real WiFi OR falls back to AP
- [ ] Callbacks fire for connection state changes (#6)
- [ ] Web interface loads and can edit config (#7)
- [ ] Async management runs without crashes for 3+ minutes

#### **❌ FAIL Conditions:**
- Crashes with unhandled OSError
- Web server returns 500 errors
- Callbacks not firing on state changes
- Memory leaks or hanging in async loop
- Cannot connect to any networks and no AP fallback

### **Quick Validation Commands**
```python
# After each test, run this health check:
import gc
print(f"Free memory: {gc.mem_free()}")
print(f"Connected: {WifiManager.wlan().isconnected()}")
print(f"Callbacks registered: {len(WifiManager._connection_callbacks)}")
print(f"Config server running: {WifiManager._config_server_enabled}")
```

### **Expected Results**
- **Total test time: ~60 minutes**
- **All 6 GitHub issues validated**  
- **New features working on real hardware**
- **Ready to merge develop → master**

If everything passes, you'll have confidence that the **8 commits of improvements** work in the real world! 🚀