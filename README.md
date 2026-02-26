# DroidMCP

An MCP (Model Context Protocol) server that gives AI agents full control over Android devices. DroidMCP exposes 34 tools over stdio transport, letting any MCP-compatible client (Claude Code, Claude Desktop, custom agents) interact with physical devices and emulators through ADB, accessibility services, and low-level adapters.

Built on the device interaction layer from [DroidBot](https://github.com/nicehash/droidbot), stripped of heavy dependencies (~2GB of torch, numpy, etc.) down to a single dependency: `mcp[cli]`.

## Features

- **Semantic UI descriptions** -- converts the Android view hierarchy into HTML-like markup with sequential element IDs, so an AI agent can understand and interact with any screen
- **34 tools** covering device connection, app management, UI inspection, input actions, file operations, observability, and emulator control
- **Fast screenshots** via minicap (real devices) with ADB screencap fallback
- **Text input** via custom DroidBot IME for reliable Unicode text entry
- **Process and log monitoring** with in-memory buffers for real-time observability
- **Emulator extras** -- simulate calls, SMS, GPS, and shake gestures via telnet console
- **Zero heavy dependencies** -- only requires `mcp[cli]` (plus ADB on your PATH)

## Prerequisites

- **Python 3.10+**
- **ADB** installed and on your PATH ([Android SDK Platform Tools](https://developer.android.com/tools/releases/platform-tools))
- **Android device or emulator** connected and visible via `adb devices`
- For physical devices: USB debugging enabled in Developer Options
- For emulators: any standard Android emulator (Android Studio AVD, Genymotion, etc.)

## Installation

```bash
# Clone the repo
git clone https://github.com/nicehash/DroidMCP.git
cd DroidMCP

# Create a virtual environment and install
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -e .
```

## Configuration

### Claude Code

Add to `~/.claude/claude_code_config.json`:

```json
{
  "mcpServers": {
    "droidmcp": {
      "command": "/absolute/path/to/DroidMCP/.venv/bin/python",
      "args": ["-m", "droidmcp"]
    }
  }
}
```

### Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "droidmcp": {
      "command": "/absolute/path/to/DroidMCP/.venv/bin/python",
      "args": ["-m", "droidmcp"]
    }
  }
}
```

### Other MCP Clients

DroidMCP uses stdio transport. Start it with:

```bash
python -m droidmcp
```

Or use the installed entry point:

```bash
droidmcp
```

## Tools Reference

### Device Connection

| Tool | Parameters | Description |
|------|-----------|-------------|
| `list_devices` | -- | List all Android devices visible to ADB |
| `connect_device` | `device_serial?`, `is_emulator?`, `grant_perm?` | Connect to a device and initialize all adapters. Takes 5-15s. If serial is omitted, uses the first available device |
| `disconnect_device` | -- | Disconnect and clean up all adapters |

### Device Info

| Tool | Parameters | Description |
|------|-----------|-------------|
| `get_device_info` | -- | Get device serial, model, SDK version, release version, and display info |

### App Management

| Tool | Parameters | Description |
|------|-----------|-------------|
| `install_app` | `apk_path`, `grant_perm?` | Install an APK to the device |
| `uninstall_app` | `package_name` | Uninstall an app by package name |
| `start_app` | `package_name` | Launch an app |
| `stop_app` | `package_name` | Force-stop an app |
| `is_app_foreground` | `package_name` | Check if an app is in the foreground |
| `list_installed_apps` | -- | List all installed packages |

### UI State Capture

| Tool | Parameters | Description |
|------|-----------|-------------|
| `take_screenshot` | -- | Capture the screen as base64-encoded JPEG/PNG |
| `get_ui_description` | -- | Get semantic HTML of the current screen with element IDs |
| `get_ui_hierarchy` | -- | Get the raw view hierarchy, activity stack, and services |
| `get_current_activity` | -- | Get the current foreground activity name |
| `get_activity_stack` | -- | Get the full activity back stack |

`get_ui_description` is the **core tool for AI agents**. It returns markup like:

```html
<button id=0 text='Settings'>Settings</button>
<input id=1 text='Search'>Type here</input>
<checkbox id=2 checked=False text='Remember me'></checkbox>
<p id=3>Welcome to the app</p>
<button id=4>go back</button>
```

The `id` values are used by `tap_element`, `set_text`, and `scroll` to target specific elements.

### Input Actions

| Tool | Parameters | Description |
|------|-----------|-------------|
| `tap` | `x`, `y` | Tap at absolute screen coordinates |
| `tap_element` | `element_id` | Tap an element by ID from `get_ui_description` |
| `long_tap` | `x`, `y`, `duration?` | Long-press at coordinates (default 2000ms) |
| `swipe` | `start_x`, `start_y`, `end_x`, `end_y`, `duration?` | Swipe between two points |
| `scroll` | `direction`, `element_id?` | Scroll UP/DOWN/LEFT/RIGHT, optionally within an element |
| `set_text` | `text`, `element_id?` | Type text; optionally tap an element first to focus it |
| `press_key` | `key` | Press BACK, HOME, MENU, ENTER, POWER, VOLUME_UP, VOLUME_DOWN |
| `send_intent` | `action?`, `data_uri?`, `component?`, `prefix?`, `extras?` | Send an Android intent via Activity Manager |

### File Operations

| Tool | Parameters | Description |
|------|-----------|-------------|
| `push_file` | `local_path`, `remote_path?` | Push a file to the device (default: /sdcard/) |
| `pull_file` | `remote_path`, `local_path` | Pull a file from the device |

### Observability

| Tool | Parameters | Description |
|------|-----------|-------------|
| `get_running_services` | -- | List running Android services |
| `get_logcat` | `lines?`, `filter_tag?` | Get recent logcat output with optional tag filter |
| `get_processes` | -- | List running processes (pid, ppid, user, name) |

### Emulator-Specific

These tools require an emulator device with telnet console access.

| Tool | Parameters | Description |
|------|-----------|-------------|
| `emulator_call` | `phone_number`, `action` | Simulate phone call (receive/cancel/accept) |
| `emulator_sms` | `phone_number`, `content`, `action` | Simulate SMS (send/receive) |
| `emulator_set_gps` | `longitude`, `latitude` | Set GPS coordinates |
| `emulator_shake` | -- | Simulate a shake gesture |

### Utility

| Tool | Parameters | Description |
|------|-----------|-------------|
| `shell_command` | `command` | Run an arbitrary ADB shell command |
| `get_app_pid` | `package_name` | Get the PID of a running app |

## Typical Usage Flow

Here's how an AI agent would typically use DroidMCP:

```
1. list_devices          -> see what's connected
2. connect_device        -> initialize (takes ~10s)
3. get_ui_description    -> understand the current screen
4. tap_element(id=3)     -> interact with an element
5. get_ui_description    -> see the result
6. set_text("hello", element_id=1)  -> type into an input field
7. press_key("BACK")     -> navigate back
8. take_screenshot       -> visual confirmation
9. disconnect_device     -> clean up
```

## Error Handling

All tools return `{"status": "ok", ...}` on success. On failure, tools raise typed errors:

| Error | When |
|-------|------|
| `DeviceNotConnected` | Any tool called before `connect_device` |
| `DeviceConnectionFailed` | ADB unreachable or adapter setup fails |
| `ElementNotFound` | `element_id` out of range in `tap_element`/`set_text`/`scroll` |
| `StaleState` | Element-based tools called without a prior `get_ui_description` |
| `AdapterUnavailable` | Emulator tools used on a physical device |
| `ADBCommandFailed` | Underlying ADB command returned an error |
| `InvalidParameter` | Invalid direction, action, or missing required parameter |

## Architecture

```
src/droidmcp/
├── server.py            # FastMCP server with all 34 tool definitions
├── device_manager.py    # Global device singleton, error types, require_device decorator
├── device.py            # Device class managing all adapters
├── device_state.py      # UI state representation with semantic HTML generation
├── intent.py            # Android intent builder
├── utils.py             # Helpers (get_available_devices, md5)
├── adapter/
│   ├── adapter.py       # Base adapter class
│   ├── adb.py           # ADB interface (touch, shell, display info, etc.)
│   ├── droidbot_app.py  # Accessibility service connection for view hierarchy
│   ├── droidbot_ime.py  # Custom IME for reliable text input
│   ├── minicap.py       # Fast screenshot capture via minicap binary
│   ├── logcat.py        # Real-time log capture with in-memory buffer
│   ├── process_monitor.py # Process table monitoring
│   └── telnet.py        # Emulator telnet console (calls, SMS, GPS)
└── resources/
    ├── droidbotApp.apk  # Accessibility service APK (auto-installed on connect)
    └── minicap/          # minicap binaries for various ABIs/SDK levels
```

**Key design decisions:**

- **Global device singleton**: Connection persists across tool calls. Adapter initialization (installing APK, starting services) only happens once on `connect_device`.
- **Cached UI state**: `get_ui_description` caches the state so `tap_element`/`set_text` can resolve element IDs without re-fetching.
- **Copied from DroidBot**: The adapter layer is adapted from DroidBot with heavy dependencies removed (networkx, treelib, numpy, PIL, torch, androguard). All functionality uses Python stdlib.

## Acknowledgments

The device interaction layer is adapted from [DroidBot](https://github.com/nicehash/droidbot) by Yuanchun Li. DroidMCP extracts and modernizes the core adapter code for use as a standalone MCP server.

## License

See [LICENSE](LICENSE) for details.
