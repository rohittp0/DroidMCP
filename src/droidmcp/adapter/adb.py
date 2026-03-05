import subprocess
import logging
import re
import time
from shlex import quote
from .adapter import Adapter
from ..constants import COMMAND_TIMEOUT_SEC


class ADBException(Exception):
    pass


class ADB(Adapter):
    """
    Interface to ADB (Android Debug Bridge).
    """
    UP = 0
    DOWN = 1
    DOWN_AND_UP = 2
    MODEL_PROPERTY = "ro.product.model"
    VERSION_SDK_PROPERTY = 'ro.build.version.sdk'
    VERSION_RELEASE_PROPERTY = 'ro.build.version.release'
    RO_SECURE_PROPERTY = 'ro.secure'
    RO_DEBUGGABLE_PROPERTY = 'ro.debuggable'

    def __init__(self, device=None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.device = device
        self.cmd_prefix = ['adb', "-s", device.serial]

    def run_cmd(self, extra_args):
        if isinstance(extra_args, str):
            extra_args = extra_args.split()
        if not isinstance(extra_args, list):
            msg = "invalid arguments: %s\nshould be list or str, %s given" % (extra_args, type(extra_args))
            self.logger.warning(msg)
            raise ADBException(msg)

        args = [] + self.cmd_prefix
        args += extra_args

        self.logger.debug('command: %s', args)
        r = subprocess.check_output(args, timeout=COMMAND_TIMEOUT_SEC).strip()
        if not isinstance(r, str):
            r = r.decode()
        self.logger.debug('return: %s', r)
        return r

    def shell(self, extra_args):
        if isinstance(extra_args, str):
            extra_args = extra_args.split()
        if not isinstance(extra_args, list):
            msg = "invalid arguments: %s\nshould be list or str, %s given" % (extra_args, type(extra_args))
            self.logger.warning(msg)
            raise ADBException(msg)

        shell_extra_args = ['shell'] + [quote(arg) for arg in extra_args]
        return self.run_cmd(shell_extra_args)

    def check_connectivity(self):
        r = self.run_cmd("get-state")
        return r.startswith("device")

    def connect(self):
        self.logger.debug("connected")

    def disconnect(self):
        self.logger.info("ADB disconnected")

    def get_property(self, property_name):
        return self.shell(["getprop", property_name])

    def get_model_number(self):
        return self.get_property(ADB.MODEL_PROPERTY)

    def get_sdk_version(self):
        return int(self.get_property(ADB.VERSION_SDK_PROPERTY))

    def get_release_version(self):
        return self.get_property(ADB.VERSION_RELEASE_PROPERTY)

    def get_ro_secure(self):
        return int(self.get_property(ADB.RO_SECURE_PROPERTY))

    def get_ro_debuggable(self):
        return int(self.get_property(ADB.RO_DEBUGGABLE_PROPERTY))

    def get_display_info(self):
        display_info = {}
        logical_display_re = re.compile(r".*DisplayViewport{valid=true, .*orientation=(?P<orientation>\d+),"
                                        r" .*deviceWidth=(?P<width>\d+), deviceHeight=(?P<height>\d+).*")
        dumpsys_display_result = self.shell("dumpsys display")
        if dumpsys_display_result is not None:
            for line in dumpsys_display_result.splitlines():
                m = logical_display_re.search(line, 0)
                if m:
                    for prop in ['width', 'height', 'orientation']:
                        display_info[prop] = int(m.group(prop))

        if 'width' not in display_info or 'height' not in display_info:
            physical_display_re = re.compile(r'Physical size: (?P<width>\d+)x(?P<height>\d+)')
            m = physical_display_re.search(self.shell('wm size'))
            if m:
                for prop in ['width', 'height']:
                    display_info[prop] = int(m.group(prop))

        if 'width' not in display_info or 'height' not in display_info:
            display_re = re.compile(r'\s*mUnrestrictedScreen=\((?P<x>\d+),(?P<y>\d+)\) (?P<width>\d+)x(?P<height>\d+)')
            display_width_height_re = re.compile(r'\s*DisplayWidth=(?P<width>\d+) *DisplayHeight=(?P<height>\d+)')
            for line in self.shell('dumpsys window').splitlines():
                m = display_re.search(line, 0)
                if not m:
                    m = display_width_height_re.search(line, 0)
                if m:
                    for prop in ['width', 'height']:
                        display_info[prop] = int(m.group(prop))

        if 'orientation' not in display_info:
            surface_orientation_re = re.compile(r"SurfaceOrientation:\s+(\d+)")
            output = self.shell("dumpsys input")
            m = surface_orientation_re.search(output)
            if m:
                display_info['orientation'] = int(m.group(1))

        density = None
        float_re = re.compile(r"[-+]?\d*\.\d+|\d+")
        d = self.get_property('ro.sf.lcd_density')
        if float_re.match(d):
            density = float(d)
        else:
            d = self.get_property('qemu.sf.lcd_density')
            if float_re.match(d):
                density = float(d)
            else:
                physical_density_re = re.compile(r'Physical density: (?P<density>[\d.]+)', re.MULTILINE)
                m = physical_density_re.search(self.shell('wm density'))
                if m:
                    density = float(m.group('density'))
        if density is not None:
            display_info['density'] = density

        return display_info

    def get_enabled_accessibility_services(self):
        r = self.shell("settings get secure enabled_accessibility_services")
        r = re.sub(r'(?m)^WARNING:.*\n?', '', r)
        return r.strip().split(":") if r.strip() != '' else []

    def disable_accessibility_service(self, service_name):
        service_names = self.get_enabled_accessibility_services()
        if service_name in service_names:
            service_names.remove(service_name)
            self.shell("settings put secure enabled_accessibility_services %s" % ":".join(service_names))

    def enable_accessibility_service(self, service_name):
        service_names = self.get_enabled_accessibility_services()
        if service_name not in service_names:
            service_names.append(service_name)
            self.shell("settings put secure enabled_accessibility_services %s" % ":".join(service_names))
        self.shell("settings put secure accessibility_enabled 1")

    def enable_accessibility_service_db(self, service_name):
        subprocess.check_call(
            "adb shell \""
            "sqlite3 -batch /data/data/com.android.providers.settings/databases/settings.db \\\""
            "DELETE FROM secure WHERE name='enabled_accessibility_services' OR name='accessibility_enabled' "
            "OR name='touch_exploration_granted_accessibility_services' OR name='touch_exploration_enabled';"
            "INSERT INTO secure (name, value) VALUES "
            "('enabled_accessibility_services','" + service_name + "'), "
            "('accessibility_enabled','1'), "
            "('touch_exploration_granted_accessibility_services','" + service_name + "'), "
            "('touch_exploration_enabled','1')\\\";\"", shell=True,
            timeout=COMMAND_TIMEOUT_SEC)
        self.shell("stop")
        time.sleep(1)
        self.shell("start")

    def get_installed_apps(self):
        app_lines = self.shell("pm list packages -f").splitlines()
        app_line_re = re.compile("package:(?P<apk_path>.+)=(?P<package>[^=]+)")
        package_to_path = {}
        for app_line in app_lines:
            m = app_line_re.match(app_line)
            if m:
                package_to_path[m.group('package')] = m.group('apk_path')
        return package_to_path

    def get_orientation(self):
        display_info = self.get_display_info()
        if 'orientation' in display_info:
            return display_info['orientation']
        return -1

    def __transform_point_by_orientation(self, xy, orientation_orig, orientation_dest):
        (x, y) = xy
        if orientation_orig != orientation_dest:
            if orientation_dest == 1:
                _x = x
                x = self.get_display_info()['width'] - y
                y = _x
            elif orientation_dest == 3:
                _x = x
                x = y
                y = self.get_display_info()['height'] - _x
        return x, y

    def unlock(self):
        self.shell("input keyevent MENU")
        self.shell("input keyevent BACK")

    def press(self, key_code):
        self.shell("input keyevent %s" % key_code)

    def touch(self, x, y, orientation=-1, event_type=DOWN_AND_UP):
        if orientation == -1:
            orientation = self.get_orientation()
        self.shell("input tap %d %d" %
                   self.__transform_point_by_orientation((x, y), orientation, self.get_orientation()))

    def long_touch(self, x, y, duration=2000, orientation=-1):
        self.drag((x, y), (x, y), duration, orientation)

    def drag(self, start_xy, end_xy, duration, orientation=-1):
        (x0, y0) = start_xy
        (x1, y1) = end_xy
        if orientation == -1:
            orientation = self.get_orientation()
        (x0, y0) = self.__transform_point_by_orientation((x0, y0), orientation, self.get_orientation())
        (x1, y1) = self.__transform_point_by_orientation((x1, y1), orientation, self.get_orientation())

        version = self.get_sdk_version()
        if version <= 15:
            self.logger.error("drag: API <= 15 not supported (version=%d)" % version)
        elif version <= 17:
            self.shell("input swipe %d %d %d %d" % (x0, y0, x1, y1))
        else:
            self.shell("input touchscreen swipe %d %d %d %d %d" % (x0, y0, x1, y1, duration))

    def type(self, text):
        if isinstance(text, str):
            escaped = text.replace("%s", "\\%s")
            encoded = escaped.replace(" ", "%s")
        else:
            encoded = str(text)
        self.shell("input text %s" % encoded)
