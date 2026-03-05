import logging
import socket
import subprocess
import time
import json
import struct
import copy
import traceback
from .adapter import Adapter
from ..constants import COMMAND_TIMEOUT_SEC

DROIDBOT_APP_REMOTE_ADDR = "tcp:7336"
DROIDBOT_APP_PACKAGE = "io.github.ylimit.droidbotapp"
DROIDBOT_APP_PACKET_HEAD_LEN = 6
ACCESSIBILITY_SERVICE = DROIDBOT_APP_PACKAGE + "/io.github.privacystreams.accessibility.PSAccessibilityService"
MAX_NUM_GET_VIEWS = 5
GET_VIEW_WAIT_TIME = 1


class DroidBotAppConnException(Exception):
    pass


class EOF(Exception):
    pass


def _get_resource_path(filename):
    from importlib.resources import files
    return str(files("droidmcp") / "resources" / filename)


class DroidBotAppConn(Adapter):
    """
    A connection with droidbot app for accessibility service.
    """

    def __init__(self, device=None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.host = "localhost"
        self.device = device
        self.port = self.device.get_random_port()
        self.connected = False
        self.__can_wait = True
        self.sock = None
        self.last_acc_event = None
        self.enable_accessibility_hard = device.enable_accessibility_hard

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
            except Exception:
                self.logger.warning("Failed to install DroidBotApp.")
                traceback.print_exc()

        device.adb.enable_accessibility_service(ACCESSIBILITY_SERVICE)

        if ACCESSIBILITY_SERVICE not in device.get_service_names() \
                and self.device.get_sdk_version() < 23 and self.enable_accessibility_hard:
            device.adb.enable_accessibility_service_db(ACCESSIBILITY_SERVICE)
            while ACCESSIBILITY_SERVICE not in device.get_service_names():
                self.logger.info("Restarting device...")
                time.sleep(1)

        while ACCESSIBILITY_SERVICE not in device.get_service_names() and self.__can_wait:
            self.logger.info("Please enable accessibility for DroidBot app manually.")
            time.sleep(1)

    def tear_down(self):
        self.device.uninstall_app(DROIDBOT_APP_PACKAGE)

    def connect(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            serial_cmd = "" if self.device is None else "-s " + self.device.serial
            forward_cmd = "adb %s forward tcp:%d %s" % (serial_cmd, self.port, DROIDBOT_APP_REMOTE_ADDR)
            subprocess.check_call(forward_cmd.split(), timeout=COMMAND_TIMEOUT_SEC)
            self.sock.connect((self.host, self.port))
            import threading
            listen_thread = threading.Thread(target=self.listen_messages)
            listen_thread.start()
        except socket.error:
            self.connected = False
            traceback.print_exc()
            raise DroidBotAppConnException()

    def sock_read(self, rest_len):
        buf = None
        while rest_len:
            pkt = self.sock.recv(rest_len)
            if not pkt:
                raise EOF()
            if not buf:
                buf = pkt
            else:
                buf += pkt
            rest_len -= len(pkt)
        return buf

    def read_head(self):
        header = self.sock_read(DROIDBOT_APP_PACKET_HEAD_LEN)
        data = struct.unpack(">BBI", header)
        return data

    def listen_messages(self):
        self.logger.debug("start listening messages")
        self.connected = True
        try:
            while self.connected:
                _, _, message_len = self.read_head()
                message = self.sock_read(message_len)
                if not isinstance(message, str):
                    message = message.decode()
                self.handle_message(message)
            self.logger.info("DroidBotAppConn disconnected")
        except Exception:
            if self.check_connectivity():
                traceback.print_exc()
                self.last_acc_event = None
                self.logger.warning("Restarting droidbot app")
                self.disconnect()
                self.connect()

    def handle_message(self, message):
        acc_event_idx = message.find("AccEvent >>> ")
        if acc_event_idx >= 0:
            if acc_event_idx > 0:
                self.logger.warning("Invalid data before packet head: " + message[:acc_event_idx])
            body = json.loads(message[acc_event_idx + len("AccEvent >>> "):])
            self.last_acc_event = body
            return

        rotation_idx = message.find("rotation >>> ")
        if rotation_idx >= 0:
            if rotation_idx > 0:
                self.logger.warning("Invalid data before packet head: " + message[:rotation_idx])
            self.device.handle_rotation()
            return

        self.logger.warning("Unhandled message from droidbot app: " + message)
        raise DroidBotAppConnException()

    def check_connectivity(self):
        return self.connected

    def disconnect(self):
        self.connected = False
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception as e:
                self.logger.debug("Error closing socket: %s", e)
        try:
            forward_remove_cmd = "adb -s %s forward --remove tcp:%d" % (self.device.serial, self.port)
            p = subprocess.Popen(forward_remove_cmd.split(), stderr=subprocess.PIPE, stdout=subprocess.PIPE)
            try:
                p.communicate(timeout=COMMAND_TIMEOUT_SEC)
            except subprocess.TimeoutExpired:
                p.kill()
                p.communicate()
        except Exception as e:
            self.logger.debug("Error removing forward: %s", e)
        self.__can_wait = False

    def __view_tree_to_list(self, view_tree, view_list):
        tree_id = len(view_list)
        view_tree['temp_id'] = tree_id

        bounds = [[-1, -1], [-1, -1]]
        bounds[0][0] = view_tree['bounds'][0]
        bounds[0][1] = view_tree['bounds'][1]
        bounds[1][0] = view_tree['bounds'][2]
        bounds[1][1] = view_tree['bounds'][3]
        width = bounds[1][0] - bounds[0][0]
        height = bounds[1][1] - bounds[0][1]
        view_tree['size'] = "%d*%d" % (width, height)
        view_tree['bounds'] = bounds

        view_list.append(view_tree)
        children_ids = []
        for child_tree in view_tree['children']:
            child_tree['parent'] = tree_id
            self.__view_tree_to_list(child_tree, view_list)
            children_ids.append(child_tree['temp_id'])
        view_tree['children'] = children_ids

    def get_views(self):
        get_views_times = 0
        while not self.last_acc_event:
            self.logger.warning("last_acc_event is None, waiting")
            get_views_times += 1
            if get_views_times > MAX_NUM_GET_VIEWS:
                self.logger.warning("cannot get non-None last_acc_event")
                return None
            time.sleep(GET_VIEW_WAIT_TIME)

        if 'view_list' in self.last_acc_event:
            return self.last_acc_event['view_list']

        view_tree = copy.deepcopy(self.last_acc_event['root_node'])
        if not view_tree:
            return None
        view_tree['parent'] = -1
        view_list = []
        self.__view_tree_to_list(view_tree, view_list)
        self.last_acc_event['view_list'] = view_list
        return view_list
