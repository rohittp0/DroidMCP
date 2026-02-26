"""
Global device lifecycle manager and error types for MCP tools.
"""
import atexit
import logging
import functools
from .utils import get_available_devices

logger = logging.getLogger(__name__)

# Global state
_active_device = None
_last_state = None


class DeviceNotConnected(Exception):
    pass


class DeviceConnectionFailed(Exception):
    pass


class ElementNotFound(Exception):
    pass


class StaleState(Exception):
    pass


class AdapterUnavailable(Exception):
    pass


class ADBCommandFailed(Exception):
    pass


class InvalidParameter(Exception):
    pass


def get_device():
    """Get the active device, or None."""
    return _active_device


def get_last_state():
    """Get the last cached DeviceState."""
    return _last_state


def set_last_state(state):
    """Cache a DeviceState."""
    global _last_state
    _last_state = state


def connect(device_serial=None, is_emulator=False, grant_perm=True):
    """
    Connect to a device. If device_serial is None, use the first available.
    Returns the Device instance.
    """
    global _active_device, _last_state

    if _active_device is not None:
        disconnect()

    if device_serial is None:
        all_devices = get_available_devices()
        if len(all_devices) == 0:
            raise DeviceConnectionFailed("No device connected.")
        device_serial = all_devices[0]

    if "emulator" in device_serial and not is_emulator:
        is_emulator = True

    from .device import Device
    try:
        device = Device(
            device_serial=device_serial,
            is_emulator=is_emulator,
            grant_perm=grant_perm)
        device.set_up()
        device.connect()
    except Exception as e:
        raise DeviceConnectionFailed("Failed to connect to %s: %s" % (device_serial, e))

    _active_device = device
    _last_state = None
    return device


def disconnect():
    """Disconnect the active device."""
    global _active_device, _last_state
    if _active_device is not None:
        try:
            _active_device.disconnect()
            _active_device.tear_down()
        except Exception as e:
            logger.warning("Error during disconnect: %s" % e)
        _active_device = None
        _last_state = None


def require_device(fn):
    """Decorator that ensures a device is connected before calling the tool."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if _active_device is None:
            raise DeviceNotConnected("No device connected. Call connect_device first.")
        return fn(*args, **kwargs)
    return wrapper


def _cleanup():
    """atexit handler to clean up device connection."""
    try:
        disconnect()
    except Exception:
        pass


atexit.register(_cleanup)
