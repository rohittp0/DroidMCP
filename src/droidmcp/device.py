"""
Device connection and interaction - adapted from droidbot/device.py.
Removed: App class, cv_mode, humanoid, ignore_ad, output_dir file I/O,
         user_input_monitor.
Changed: take_screenshot returns bytes, install_app takes apk_path string.
"""
import logging
import os
import re
import subprocess
import socket
import time

from .constants import COMMAND_TIMEOUT_SEC
from .adapter.adb import ADB
from .adapter.droidbot_app import DroidBotAppConn
from .adapter.logcat import Logcat
from .adapter.minicap import Minicap
from .adapter.process_monitor import ProcessMonitor
from .adapter.telnet import TelnetConsole
from .adapter.droidbot_ime import DroidBotIme
from .intent import Intent

DEFAULT_NUM = '1234567890'
DEFAULT_CONTENT = 'Hello world!'


class Device(object):
    """
    Represents a connected Android device.
    """

    def __init__(self, device_serial, is_emulator=False, grant_perm=False,
                 telnet_auth_token=None, enable_accessibility_hard=False):
        self.logger = logging.getLogger(self.__class__.__name__)

        self.serial = device_serial
        self.is_emulator = is_emulator
        self.grant_perm = grant_perm
        self.enable_accessibility_hard = enable_accessibility_hard

        # basic device information
        self.settings = {}
        self.display_info = None
        self.model_number = None
        self.sdk_version = None
        self.release_version = None
        self.ro_debuggable = None
        self.ro_secure = None
        self.connected = False
        self.last_know_state = None
        self.__used_ports = []
        self.pause_sending_event = False

        # screen recording state
        self._recording_process = None
        self._recording_remote_path = None
        self._recording_start_time = None

        # adapters
        self.adb = ADB(device=self)
        self.telnet = TelnetConsole(device=self, auth_token=telnet_auth_token)
        self.droidbot_app = DroidBotAppConn(device=self)
        self.minicap = Minicap(device=self)
        self.logcat = Logcat(device=self)
        self.process_monitor = ProcessMonitor(device=self)
        self.droidbot_ime = DroidBotIme(device=self)

        self.adapters = {
            self.adb: True,
            self.telnet: False,
            self.droidbot_app: True,
            self.minicap: True,
            self.logcat: True,
            self.process_monitor: True,
            self.droidbot_ime: True
        }

        # minicap currently not working on emulators
        if self.is_emulator:
            self.logger.info("disable minicap on emulator")
            self.adapters[self.minicap] = False

    def check_connectivity(self):
        status = {}
        for adapter in self.adapters:
            adapter_name = adapter.__class__.__name__
            adapter_enabled = self.adapters[adapter]
            if not adapter_enabled:
                status[adapter_name] = "disabled"
            elif adapter.check_connectivity():
                status[adapter_name] = "connected"
            else:
                status[adapter_name] = "disconnected"
        return status

    def wait_for_device(self):
        self.logger.info("waiting for device")
        try:
            subprocess.check_call(["adb", "-s", self.serial, "wait-for-device"],
                                  timeout=COMMAND_TIMEOUT_SEC)
        except Exception:
            self.logger.warning("error waiting for device")

    def set_up(self):
        self.wait_for_device()
        for adapter in self.adapters:
            if not self.adapters[adapter]:
                continue
            adapter.set_up()

    def connect(self):
        for adapter in self.adapters:
            if not self.adapters[adapter]:
                continue
            try:
                adapter.connect()
            except Exception as e:
                adapter_name = adapter.__class__.__name__
                self.logger.warning("Failed to connect %s: %s" % (adapter_name, e))
                # Telnet failure is expected on physical devices
                if adapter is not self.telnet:
                    raise

        self.get_sdk_version()
        self.get_release_version()
        self.get_ro_secure()
        self.get_ro_debuggable()
        self.get_display_info()

        self.unlock()
        self.connected = True

    def disconnect(self):
        self.connected = False
        # Clean up any active recording
        if self._recording_process is not None:
            try:
                self._recording_process.terminate()
                self._recording_process.wait(timeout=5)
            except Exception:
                pass
            self._recording_process = None
        for adapter in self.adapters:
            if not self.adapters[adapter]:
                continue
            try:
                adapter.disconnect()
            except Exception as e:
                self.logger.warning("Error disconnecting %s: %s"
                                    % (adapter.__class__.__name__, e))

    def tear_down(self):
        for adapter in self.adapters:
            if not self.adapters[adapter]:
                continue
            try:
                adapter.tear_down()
            except Exception as e:
                self.logger.warning("Error tearing down %s: %s"
                                    % (adapter.__class__.__name__, e))

    def is_foreground(self, package_name):
        top_activity_name = self.get_top_activity_name()
        if top_activity_name is None:
            return False
        return top_activity_name.startswith(package_name)

    def get_model_number(self):
        if self.model_number is None:
            self.model_number = self.adb.get_model_number()
        return self.model_number

    def get_sdk_version(self):
        if self.sdk_version is None:
            self.sdk_version = self.adb.get_sdk_version()
        return self.sdk_version

    def get_release_version(self):
        if self.release_version is None:
            self.release_version = self.adb.get_release_version()
        return self.release_version

    def get_ro_secure(self):
        if self.ro_secure is None:
            self.ro_secure = self.adb.get_ro_secure()
        return self.ro_secure

    def get_ro_debuggable(self):
        if self.ro_debuggable is None:
            self.ro_debuggable = self.adb.get_ro_debuggable()
        return self.ro_debuggable

    def get_display_info(self, refresh=True):
        if self.display_info is None or refresh:
            self.display_info = self.adb.get_display_info()
        return self.display_info

    def get_width(self, refresh=False):
        display_info = self.get_display_info(refresh=refresh)
        width = 0
        if "width" in display_info:
            width = display_info["width"]
        elif not refresh:
            width = self.get_width(refresh=True)
        else:
            self.logger.warning("get_width: width not in display_info")
        return width

    def get_height(self, refresh=False):
        display_info = self.get_display_info(refresh=refresh)
        height = 0
        if "height" in display_info:
            height = display_info["height"]
        elif not refresh:
            height = self.get_height(refresh=True)
        else:
            self.logger.warning("get_height: height not in display_info")
        return height

    def unlock(self):
        self.adb.unlock()

    def shake(self):
        telnet = self.telnet
        if telnet is None:
            self.logger.warning("Telnet not connected, so can't shake the device.")
            return
        sensor_xyz = [(-float(v * 10) + 1, float(v) + 9.8, float(v * 2) + 0.5)
                      for v in [1, -1, 1, -1, 1, -1, 0]]
        for (x, y, z) in sensor_xyz:
            telnet.run_cmd("sensor set acceleration %f:%f:%f" % (x, y, z))

    def receive_call(self, phone=DEFAULT_NUM):
        assert self.telnet is not None
        return self.telnet.run_cmd("gsm call %s" % phone)

    def cancel_call(self, phone=DEFAULT_NUM):
        assert self.telnet is not None
        return self.telnet.run_cmd("gsm cancel %s" % phone)

    def accept_call(self, phone=DEFAULT_NUM):
        assert self.telnet is not None
        return self.telnet.run_cmd("gsm accept %s" % phone)

    def send_sms(self, phone=DEFAULT_NUM, content=DEFAULT_CONTENT):
        send_sms_intent = Intent(prefix='start',
                                 action="android.intent.action.SENDTO",
                                 data_uri="sms:%s" % phone,
                                 extra_string={'sms_body': content},
                                 extra_boolean={'exit_on_sent': 'true'})
        self.send_intent(intent=send_sms_intent)
        time.sleep(2)
        self.adb.press('66')
        return True

    def receive_sms(self, phone=DEFAULT_NUM, content=DEFAULT_CONTENT):
        assert self.telnet is not None
        return self.telnet.run_cmd("sms send %s '%s'" % (phone, content))

    def set_gps(self, longitude, latitude):
        return self.telnet.run_cmd("geo fix %s %s" % (longitude, latitude))

    def send_intent(self, intent):
        assert self.adb is not None
        assert intent is not None
        if isinstance(intent, Intent):
            cmd = intent.get_cmd()
        else:
            cmd = intent
        return self.adb.shell(cmd)

    def start_app(self, package_name):
        self.adb.shell("monkey -p %s -c android.intent.category.LAUNCHER 1" % package_name)

    def stop_app(self, package_name):
        self.adb.shell("am force-stop %s" % package_name)

    def get_top_activity_name(self):
        r = self.adb.shell("dumpsys window")
        # mCurrentFocus=Window{abc1234 u0 com.example.app/com.example.app.MainActivity}
        m = re.search(r'mCurrentFocus=Window\{[^ ]+ [^ ]+ ([^ }]+)\}', r)
        if m:
            return m.group(1)
        self.logger.warning("Unable to get top activity name.")
        return None

    def get_current_activity_stack(self):
        task_to_activities = self.get_task_activities()
        top_activity = self.get_top_activity_name()
        if top_activity:
            for task_id in task_to_activities:
                activities = task_to_activities[task_id]
                if len(activities) > 0 and activities[0] == top_activity:
                    return activities
            self.logger.warning("Unable to get current activity stack.")
            return [top_activity]
        return None

    def get_task_activities(self):
        task_to_activities = {}
        lines = self.adb.shell("dumpsys activity activities").splitlines()
        activity_line_re = re.compile(r'\* Hist #\d+: ActivityRecord{[^ ]+ [^ ]+ ([^ ]+) t(\d+)}')

        for line in lines:
            line = line.strip()
            if line.startswith("Task id #"):
                task_id = line[9:]
                task_to_activities[task_id] = []
            elif line.startswith("* Hist #"):
                m = activity_line_re.match(line)
                if m:
                    activity = m.group(1)
                    task_id = m.group(2)
                    if task_id not in task_to_activities:
                        task_to_activities[task_id] = []
                    task_to_activities[task_id].append(activity)
        return task_to_activities

    def get_service_names(self):
        services = []
        dat = self.adb.shell('dumpsys activity services')
        lines = dat.splitlines()
        service_re = re.compile(r'^.+ServiceRecord{.+ ([A-Za-z0-9_.]+)/([A-Za-z0-9_.]+)')

        for line in lines:
            m = service_re.search(line)
            if m:
                package = m.group(1)
                service = m.group(2)
                services.append("%s/%s" % (package, service))
        return services

    def get_package_path(self, package_name):
        dat = self.adb.shell('pm path %s' % package_name)
        package_path_re = re.compile(r'^package:(.+)$')
        m = package_path_re.match(dat)
        if m:
            return m.group(1).strip()
        return None

    def install_app(self, apk_path, grant_perm=None):
        """
        Install an APK to device.
        :param apk_path: path to APK file on host
        :param grant_perm: whether to grant runtime permissions (defaults to self.grant_perm)
        """
        if grant_perm is None:
            grant_perm = self.grant_perm
        if not os.path.exists(apk_path):
            raise FileNotFoundError("APK not found: %s" % apk_path)

        install_cmd = ["adb", "-s", self.serial, "install", "-r"]
        if grant_perm and self.get_sdk_version() >= 23:
            install_cmd.append("-g")
        install_cmd.append(apk_path)
        result = subprocess.run(
            install_cmd, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SEC)
        if result.returncode != 0:
            raise RuntimeError("Install failed: %s" % result.stderr)
        self.logger.info("App installed from: %s" % apk_path)

    def uninstall_app(self, package_name):
        if package_name in self.adb.get_installed_apps():
            result = subprocess.run(
                ["adb", "-s", self.serial, "uninstall", package_name],
                capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SEC)
            if result.returncode != 0:
                raise RuntimeError("Uninstall failed: %s" % result.stderr)

    def get_installed_apps(self):
        return self.adb.get_installed_apps()

    def get_app_pid(self, package_name):
        name2pid = {}
        ps_out = self.adb.shell("ps")
        ps_out_lines = ps_out.splitlines()
        if not ps_out_lines:
            return None
        for ps_out_line in ps_out_lines[1:]:
            segs = ps_out_line.split()
            if len(segs) < 4:
                continue
            pid = int(segs[1])
            name = segs[-1]
            name2pid[name] = pid

        if package_name in name2pid:
            return name2pid[package_name]

        possible_pids = []
        for name in name2pid:
            if name.startswith(package_name):
                possible_pids.append(name2pid[name])
        if len(possible_pids) > 0:
            return min(possible_pids)
        return None

    def push_file(self, local_file, remote_dir="/sdcard/"):
        if not os.path.exists(local_file):
            raise FileNotFoundError("File does not exist: %s" % local_file)
        self.adb.run_cmd(["push", local_file, remote_dir])

    def pull_file(self, remote_file, local_file):
        self.adb.run_cmd(["pull", remote_file, local_file])

    def take_screenshot(self):
        """
        Take a screenshot and return as bytes.
        Returns (image_bytes, format) where format is 'jpg' or 'png'.
        """
        if self.adapters[self.minicap] and self.minicap.check_connectivity() and self.minicap.last_screen:
            return self.minicap.last_screen, "jpg"

        # Fallback: use adb screencap
        try:
            result = subprocess.run(
                ["adb", "-s", self.serial, "exec-out", "screencap", "-p"],
                capture_output=True, timeout=COMMAND_TIMEOUT_SEC)
            if result.returncode == 0 and len(result.stdout) > 0:
                return result.stdout, "png"
        except Exception as e:
            self.logger.warning("screencap failed: %s" % e)
        return None, None

    def start_recording(self, time_limit=180):
        if self._recording_process is not None:
            raise RuntimeError("Recording already in progress")
        self._recording_remote_path = "/sdcard/droidmcp_recording.mp4"
        # Remove old recording if present
        try:
            self.adb.shell("rm %s" % self._recording_remote_path)
        except Exception:
            pass
        self._recording_start_time = time.time()
        cmd = ["adb", "-s", self.serial, "shell", "screenrecord",
               "--time-limit", str(time_limit), self._recording_remote_path]
        self._recording_process = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def stop_recording(self):
        if self._recording_process is None:
            raise RuntimeError("No recording in progress")
        self._recording_process.terminate()
        try:
            self._recording_process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._recording_process.kill()
            self._recording_process.wait(timeout=5)
        self._recording_process = None

        # Brief pause for device to finalize the mp4
        time.sleep(1)

        # Timestamped local paths
        from datetime import datetime
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")

        video_local = "/tmp/droidmcp_recording_%s.mp4" % ts
        self.pull_file(self._recording_remote_path, video_local)

        log_local = "/tmp/droidmcp_recording_%s.log" % ts
        recent_logs = self.logcat.get_recent_lines(max_lines=5000)
        with open(log_local, "w") as f:
            f.write("\n".join(recent_logs))

        return video_local, log_local

    def get_current_state(self):
        self.logger.debug("getting current device state...")
        current_state = None
        try:
            views = self.get_views()
            foreground_activity = self.get_top_activity_name()
            activity_stack = self.get_current_activity_stack()
            background_services = self.get_service_names()
            from .device_state import DeviceState
            current_state = DeviceState(
                self,
                views=views,
                foreground_activity=foreground_activity,
                activity_stack=activity_stack,
                background_services=background_services)
        except Exception as e:
            self.logger.warning("exception in get_current_state: %s" % e)
            import traceback
            traceback.print_exc()
        self.last_know_state = current_state
        if not current_state:
            self.logger.warning("Failed to get current state!")
        return current_state

    def get_last_known_state(self):
        return self.last_know_state

    def view_touch(self, x, y):
        self.adb.touch(x, y)

    def view_long_touch(self, x, y, duration=2000):
        self.adb.long_touch(x, y, duration)

    def view_drag(self, start_xy, end_xy, duration):
        self.adb.drag(start_xy, end_xy, duration)

    def view_append_text(self, text):
        if self.droidbot_ime.connected:
            self.droidbot_ime.input_text(text=text, mode=1)
        else:
            self.adb.type(text)

    def view_set_text(self, text):
        # Step 1: Clear existing text (select all + delete)
        # Uses OS-level key events which work with both View and Compose TextFields
        self.adb.shell("input keycombination 113 29")  # Ctrl+A (select all)
        self.adb.press("KEYCODE_DEL")                  # delete selection

        # Step 2: Input new text
        # adb shell input text works reliably across View/Compose (OS-level injection)
        # DroidBotIME handles Unicode but fails on Compose (needs View-level InputConnection)
        # Strategy: use IME only for non-ASCII text, otherwise use adb input text
        needs_ime = any(ord(c) > 127 for c in text)
        if needs_ime and self.droidbot_ime.connected:
            self.droidbot_ime.input_text(text=text, mode=1)  # append (field already cleared)
        else:
            self.adb.type(text)

    def key_press(self, key_code):
        self.adb.press(key_code)

    def get_views(self):
        if self.droidbot_app and self.adapters[self.droidbot_app]:
            views = self.droidbot_app.get_views()
            if views:
                return views
            else:
                self.logger.warning("Failed to get views using Accessibility.")
        self.logger.warning("Failed to get current views!")
        return None

    def get_random_port(self):
        temp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        temp_sock.bind(("", 0))
        port = temp_sock.getsockname()[1]
        temp_sock.close()
        if port in self.__used_ports:
            return self.get_random_port()
        self.__used_ports.append(port)
        return port

    def handle_rotation(self):
        if not self.adapters[self.minicap]:
            return
        self.pause_sending_event = True
        if self.minicap.check_connectivity():
            self.minicap.disconnect()
            self.minicap.connect()
        if self.minicap.check_connectivity():
            self.logger.info("%s is reconnected." % self.minicap.__class__.__name__)
        self.pause_sending_event = False
