"""
DroidMCP - MCP server exposing Android device interaction via droidbot adapters.
"""
import base64
import logging

from mcp.server.fastmcp import FastMCP

from . import device_manager as dm
from .utils import get_available_devices

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("droidmcp")

mcp = FastMCP("DroidMCP")


# ---------------------------------------------------------------------------
# Device Connection (3)
# ---------------------------------------------------------------------------

@mcp.tool()
def list_devices() -> dict:
    """List all connected Android devices visible to ADB."""
    devices = get_available_devices()
    return {"status": "ok", "devices": [{"serial": d, "state": "device"} for d in devices]}


@mcp.tool()
def connect_device(device_serial: str | None = None, is_emulator: bool = False,
                   grant_perm: bool = True) -> dict:
    """
    Connect to an Android device. Initializes all adapters (ADB, accessibility
    service, minicap, IME, logcat, process monitor). Takes 5-15 seconds.
    If device_serial is omitted, the first available device is used.
    """
    device = dm.connect(device_serial=device_serial, is_emulator=is_emulator,
                        grant_perm=grant_perm)
    display = device.get_display_info()
    return {
        "status": "ok",
        "serial": device.serial,
        "model": device.get_model_number(),
        "sdk_version": device.get_sdk_version(),
        "release_version": device.get_release_version(),
        "display": display,
    }


@mcp.tool()
def disconnect_device() -> dict:
    """Disconnect from the current device and clean up all adapters."""
    dm.disconnect()
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Device Info (1)
# ---------------------------------------------------------------------------

@mcp.tool()
@dm.require_device
def get_device_info() -> dict:
    """Get information about the connected device."""
    device = dm.get_device()
    display = device.get_display_info()
    return {
        "status": "ok",
        "serial": device.serial,
        "model": device.get_model_number(),
        "sdk_version": device.get_sdk_version(),
        "release_version": device.get_release_version(),
        "display": display,
    }


# ---------------------------------------------------------------------------
# App Management (6)
# ---------------------------------------------------------------------------

@mcp.tool()
@dm.require_device
def install_app(apk_path: str, grant_perm: bool = True) -> dict:
    """Install an APK file to the connected device."""
    device = dm.get_device()
    device.install_app(apk_path, grant_perm=grant_perm)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def uninstall_app(package_name: str) -> dict:
    """Uninstall an app from the device by package name."""
    device = dm.get_device()
    device.uninstall_app(package_name)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def start_app(package_name: str) -> dict:
    """Start an app on the device by package name."""
    device = dm.get_device()
    device.start_app(package_name)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def stop_app(package_name: str) -> dict:
    """Force-stop an app on the device."""
    device = dm.get_device()
    device.stop_app(package_name)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def is_app_foreground(package_name: str) -> dict:
    """Check if a given app is currently in the foreground."""
    device = dm.get_device()
    top = device.get_top_activity_name()
    foreground = top is not None and top.startswith(package_name)
    return {"status": "ok", "foreground": foreground, "top_activity": top}


@mcp.tool()
@dm.require_device
def list_installed_apps() -> dict:
    """List all installed apps (package name -> install path)."""
    device = dm.get_device()
    apps = device.get_installed_apps()
    return {"status": "ok", "apps": apps}


# ---------------------------------------------------------------------------
# UI State Capture (5)
# ---------------------------------------------------------------------------

@mcp.tool()
@dm.require_device
def take_screenshot() -> dict:
    """
    Take a screenshot of the device screen.
    Returns base64-encoded image data with its format (jpg or png).
    """
    device = dm.get_device()
    image_bytes, fmt = device.take_screenshot()
    if image_bytes is None:
        raise dm.ADBCommandFailed("Failed to take screenshot")
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return {
        "status": "ok",
        "format": fmt,
        "image_base64": encoded,
    }


@mcp.tool()
@dm.require_device
def start_recording(time_limit: int = 180) -> dict:
    """
    Start recording the device screen. Max time_limit is 180 seconds.
    Only one recording can be active at a time.
    """
    device = dm.get_device()
    device.start_recording(time_limit=time_limit)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def stop_recording() -> dict:
    """
    Stop the current screen recording. Pulls the video to /tmp/ and
    saves logcat output from the recording period alongside it.
    Returns paths to both files.
    """
    device = dm.get_device()
    video_path, log_path = device.stop_recording()
    return {"status": "ok", "video_path": video_path, "log_path": log_path}


@mcp.tool()
@dm.require_device
def get_ui_description() -> dict:
    """
    Get a semantic HTML description of the current screen.
    Each interactive element has a sequential id that can be used with
    tap_element and set_text. This is the primary tool for understanding
    what's on screen.

    Example output:
      <button id=0 text='Settings'>Settings</button>
      <input id=1 text='Search'>Type here</input>
    """
    device = dm.get_device()
    state = device.get_current_state()
    if state is None:
        raise dm.ADBCommandFailed("Failed to get device state")
    dm.set_last_state(state)
    desc, actions, _, _ = state.get_described_actions()
    return {
        "status": "ok",
        "activity": state.foreground_activity,
        "description": desc,
        "element_count": len(actions),
    }


@mcp.tool()
@dm.require_device
def get_ui_hierarchy() -> dict:
    """
    Get the raw view hierarchy, activity stack, and background services.
    Returns the full view dicts for programmatic analysis.
    """
    device = dm.get_device()
    state = device.get_current_state()
    if state is None:
        raise dm.ADBCommandFailed("Failed to get device state")
    dm.set_last_state(state)
    return {
        "status": "ok",
        "activity": state.foreground_activity,
        "activity_stack": state.activity_stack,
        "views": state.views,
        "services": state.background_services,
    }


@mcp.tool()
@dm.require_device
def get_current_activity() -> dict:
    """Get the name of the current foreground activity."""
    device = dm.get_device()
    activity = device.get_top_activity_name()
    return {"status": "ok", "activity": activity}


@mcp.tool()
@dm.require_device
def get_activity_stack() -> dict:
    """Get the current activity stack (top activity first)."""
    device = dm.get_device()
    stack = device.get_current_activity_stack()
    return {"status": "ok", "stack": stack}


# ---------------------------------------------------------------------------
# Input Actions (8)
# ---------------------------------------------------------------------------

@mcp.tool()
@dm.require_device
def tap(x: int, y: int) -> dict:
    """Tap at absolute screen coordinates (x, y)."""
    device = dm.get_device()
    device.view_touch(x, y)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def tap_element(element_id: int) -> dict:
    """
    Tap on an element by its id from the last get_ui_description call.
    You must call get_ui_description before using this tool.
    """
    state = dm.get_last_state()
    if state is None:
        raise dm.StaleState("No UI state cached. Call get_ui_description first.")
    _, actions, _, _ = state.get_described_actions()
    if element_id < 0 or element_id >= len(actions):
        raise dm.ElementNotFound(
            "Element id %d out of range (0-%d)" % (element_id, len(actions) - 1))
    action = actions[element_id]
    if action["type"] == "key":
        dm.get_device().key_press(action["key"])
        return {"status": "ok", "element_desc": "key: %s" % action["key"]}
    view = action["view"]
    bounds = view.get("bounds") if view else None
    if bounds:
        cx = (bounds[0][0] + bounds[1][0]) // 2
        cy = (bounds[0][1] + bounds[1][1]) // 2
    else:
        cx, cy = state.get_view_center(view)
    dm.get_device().view_touch(cx, cy)
    desc = view.get("text", "") or view.get("content_description", "") or "element %d" % element_id
    return {"status": "ok", "element_desc": desc}


@mcp.tool()
@dm.require_device
def long_tap(x: int, y: int, duration: int = 2000) -> dict:
    """Long-press at absolute screen coordinates. Duration in milliseconds."""
    device = dm.get_device()
    device.view_long_touch(x, y, duration)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def swipe(start_x: int, start_y: int, end_x: int, end_y: int,
          duration: int = 500) -> dict:
    """Swipe from (start_x, start_y) to (end_x, end_y). Duration in ms."""
    device = dm.get_device()
    device.view_drag((start_x, start_y), (end_x, end_y), duration)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def scroll(direction: str, element_id: int | None = None) -> dict:
    """
    Scroll the screen or a specific element.
    direction: UP, DOWN, LEFT, RIGHT
    element_id: optional element id from get_ui_description to scroll within
    """
    direction = direction.upper()
    if direction not in ("UP", "DOWN", "LEFT", "RIGHT"):
        raise dm.InvalidParameter(
            "Invalid direction '%s'. Must be UP, DOWN, LEFT, or RIGHT." % direction)

    device = dm.get_device()
    w = device.get_width()
    h = device.get_height()

    if element_id is not None:
        state = dm.get_last_state()
        if state is None:
            raise dm.StaleState("No UI state cached. Call get_ui_description first.")
        _, actions, _, _ = state.get_described_actions()
        if element_id < 0 or element_id >= len(actions):
            raise dm.ElementNotFound(
                "Element id %d out of range (0-%d)" % (element_id, len(actions) - 1))
        view = actions[element_id].get("view")
        if view and view.get("bounds"):
            bounds = view["bounds"]
            cx = (bounds[0][0] + bounds[1][0]) // 2
            cy = (bounds[0][1] + bounds[1][1]) // 2
        else:
            cx, cy = w // 2, h // 2
    else:
        cx, cy = w // 2, h // 2

    scroll_dist = min(w, h) // 3
    if direction == "UP":
        sx, sy, ex, ey = cx, cy + scroll_dist, cx, cy - scroll_dist
    elif direction == "DOWN":
        sx, sy, ex, ey = cx, cy - scroll_dist, cx, cy + scroll_dist
    elif direction == "LEFT":
        sx, sy, ex, ey = cx + scroll_dist, cy, cx - scroll_dist, cy
    else:  # RIGHT
        sx, sy, ex, ey = cx - scroll_dist, cy, cx + scroll_dist, cy

    device.view_drag((sx, sy), (ex, ey), 500)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def set_text(text: str, element_id: int | None = None) -> dict:
    """
    Type text into a field. If element_id is given, tap that element first
    to focus it (requires prior get_ui_description call).
    """
    device = dm.get_device()
    if element_id is not None:
        state = dm.get_last_state()
        if state is None:
            raise dm.StaleState("No UI state cached. Call get_ui_description first.")
        _, actions, _, _ = state.get_described_actions()
        if element_id < 0 or element_id >= len(actions):
            raise dm.ElementNotFound(
                "Element id %d out of range (0-%d)" % (element_id, len(actions) - 1))
        view = actions[element_id].get("view")
        if view and view.get("bounds"):
            bounds = view["bounds"]
            cx = (bounds[0][0] + bounds[1][0]) // 2
            cy = (bounds[0][1] + bounds[1][1]) // 2
            device.view_touch(cx, cy)
            import time
            time.sleep(1.0)  # Compose TextFields need longer to settle focus
    device.view_set_text(text)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def press_key(key: str) -> dict:
    """
    Press a device key. Supported: BACK, HOME, MENU, ENTER, POWER,
    VOLUME_UP, VOLUME_DOWN, or any Android keycode number.
    """
    device = dm.get_device()
    key_map = {
        "BACK": "KEYCODE_BACK",
        "HOME": "KEYCODE_HOME",
        "MENU": "KEYCODE_MENU",
        "ENTER": "KEYCODE_ENTER",
        "POWER": "KEYCODE_POWER",
        "VOLUME_UP": "KEYCODE_VOLUME_UP",
        "VOLUME_DOWN": "KEYCODE_VOLUME_DOWN",
    }
    key_upper = key.upper()
    code = key_map.get(key_upper, key)
    device.key_press(code)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def send_intent(action: str | None = None, data_uri: str | None = None,
                component: str | None = None, prefix: str = "start",
                extras: dict | None = None) -> dict:
    """
    Send an Android intent via am (Activity Manager).
    prefix: start, startservice, or broadcast.
    extras: dict of extra key-value pairs (string extras).
    """
    from .intent import Intent
    intent = Intent(
        prefix=prefix,
        action=action,
        data_uri=data_uri,
        category=None,
        component=component,
        extra_string=extras)
    device = dm.get_device()
    output = device.send_intent(intent)
    return {"status": "ok", "output": output}


# ---------------------------------------------------------------------------
# File Operations (2)
# ---------------------------------------------------------------------------

@mcp.tool()
@dm.require_device
def push_file(local_path: str, remote_path: str = "/sdcard/") -> dict:
    """Push a file from the host machine to the device."""
    device = dm.get_device()
    device.push_file(local_path, remote_path)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def pull_file(remote_path: str, local_path: str) -> dict:
    """Pull a file from the device to the host machine."""
    device = dm.get_device()
    device.pull_file(remote_path, local_path)
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Observability (3)
# ---------------------------------------------------------------------------

@mcp.tool()
@dm.require_device
def get_running_services() -> dict:
    """Get currently running Android services."""
    device = dm.get_device()
    services = device.get_service_names()
    return {"status": "ok", "services": services}


@mcp.tool()
@dm.require_device
def get_logcat(lines: int = 100, filter_tag: str | None = None) -> dict:
    """
    Get recent logcat output. lines: max number of lines to return.
    filter_tag: optional string to filter log lines (case-insensitive substring match).
    """
    device = dm.get_device()
    recent = device.logcat.get_recent_lines(max_lines=lines)
    if filter_tag:
        tag_lower = filter_tag.lower()
        recent = [l for l in recent if tag_lower in l.lower()]
    return {"status": "ok", "logs": recent}


@mcp.tool()
@dm.require_device
def get_processes() -> dict:
    """Get list of running processes on the device."""
    device = dm.get_device()
    processes = device.process_monitor.get_process_list()
    return {"status": "ok", "processes": processes}


# ---------------------------------------------------------------------------
# Emulator-Specific (4)
# ---------------------------------------------------------------------------

def _require_telnet():
    device = dm.get_device()
    if not device.is_emulator:
        raise dm.AdapterUnavailable("Emulator tools are only available on emulator devices.")
    if not device.telnet.check_connectivity():
        raise dm.AdapterUnavailable("Telnet console is not connected.")
    return device


@mcp.tool()
@dm.require_device
def emulator_call(phone_number: str, action: str) -> dict:
    """
    Simulate a phone call on emulator. action: receive, cancel, or accept.
    """
    device = _require_telnet()
    action = action.lower()
    if action == "receive":
        device.receive_call(phone_number)
    elif action == "cancel":
        device.cancel_call(phone_number)
    elif action == "accept":
        device.accept_call(phone_number)
    else:
        raise dm.InvalidParameter("Invalid action '%s'. Use receive, cancel, or accept." % action)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def emulator_sms(phone_number: str, content: str, action: str) -> dict:
    """
    Simulate SMS on emulator. action: send (outgoing) or receive (incoming).
    """
    device = _require_telnet()
    action = action.lower()
    if action == "send":
        device.send_sms(phone_number, content)
    elif action == "receive":
        device.receive_sms(phone_number, content)
    else:
        raise dm.InvalidParameter("Invalid action '%s'. Use send or receive." % action)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def emulator_set_gps(longitude: float, latitude: float) -> dict:
    """Set GPS coordinates on emulator."""
    device = _require_telnet()
    device.set_gps(longitude, latitude)
    return {"status": "ok"}


@mcp.tool()
@dm.require_device
def emulator_shake() -> dict:
    """Simulate a shake gesture on emulator."""
    device = _require_telnet()
    device.shake()
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Utility (2)
# ---------------------------------------------------------------------------

@mcp.tool()
@dm.require_device
def shell_command(command: str) -> dict:
    """Run an arbitrary ADB shell command on the device."""
    device = dm.get_device()
    output = device.adb.shell(command)
    return {"status": "ok", "output": output}


@mcp.tool()
@dm.require_device
def get_app_pid(package_name: str) -> dict:
    """Get the PID of a running app by package name."""
    device = dm.get_device()
    pid = device.get_app_pid(package_name)
    return {"status": "ok", "pid": pid}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
