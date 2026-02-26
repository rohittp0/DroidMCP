import logging
from .adapter import Adapter

DROIDBOT_APP_PACKAGE = "io.github.ylimit.droidbotapp"
IME_SERVICE = DROIDBOT_APP_PACKAGE + "/.DroidBotIME"


class DroidBotImeException(Exception):
    pass


def _get_resource_path(filename):
    from importlib.resources import files
    return str(files("droidmcp") / "resources" / filename)


class DroidBotIme(Adapter):
    """
    A connection with droidbot IME for text input.
    """
    def __init__(self, device=None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.device = device
        self.connected = False

    def set_up(self):
        device = self.device
        if DROIDBOT_APP_PACKAGE in device.adb.get_installed_apps():
            self.logger.debug("DroidBot app was already installed.")
        else:
            try:
                droidbot_app_path = _get_resource_path("droidbotApp.apk")
                install_cmd = ["install", droidbot_app_path]
                self.device.adb.run_cmd(install_cmd)
                self.logger.debug("DroidBot app installed.")
            except Exception as e:
                self.logger.warning("Failed to install DroidBotApp: %s", e)

    def tear_down(self):
        self.device.uninstall_app(DROIDBOT_APP_PACKAGE)

    def connect(self):
        r_enable = self.device.adb.shell("ime enable %s" % IME_SERVICE)
        if "now enabled" in r_enable or "already enabled" in r_enable:
            r_set = self.device.adb.shell("ime set %s" % IME_SERVICE)
            if f"{IME_SERVICE} selected" in r_set:
                self.connected = True
                return
        self.logger.warning("Failed to connect DroidBotIME!")

    def check_connectivity(self):
        return self.connected

    def disconnect(self):
        self.connected = False
        r_disable = self.device.adb.shell("ime disable %s" % IME_SERVICE)
        if r_disable.endswith("now disabled"):
            self.connected = False
            self.logger.info("DroidBotIME disconnected")
            return
        self.logger.warning("Failed to disconnect DroidBotIME!")

    def input_text(self, text, mode=0):
        """
        Input text to target device.
        :param text: text to input, can be unicode
        :param mode: 0 - set text; 1 - append text.
        """
        input_cmd = "am broadcast -a DROIDBOT_INPUT_TEXT --es text %s --ei mode %d" % (text, mode)
        self.device.adb.shell(str(input_cmd))
