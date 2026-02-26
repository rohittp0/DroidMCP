import logging
import threading
from .adapter import Adapter


class TelnetException(Exception):
    pass


class TelnetConsole(Adapter):
    """
    Interface to emulator telnet console.
    """
    def __init__(self, device=None, auth_token=None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.device = device
        self.auth_token = auth_token
        self.console = None
        self.__lock__ = threading.Lock()

    def connect(self):
        if self.device.serial and self.device.serial.startswith("emulator-"):
            host = "localhost"
            port = int(self.device.serial[9:])
            from telnetlib import Telnet
            self.console = Telnet(host, port)
            if self.auth_token is not None:
                self.run_cmd("auth %s" % self.auth_token)
            if self.check_connectivity():
                self.logger.debug("telnet successfully initiated, the port is %d" % port)
                return
        raise TelnetException()

    def run_cmd(self, args):
        if self.console is None:
            self.logger.warning("telnet is not connected!")
            return None
        if isinstance(args, list):
            cmd_line = " ".join(args)
        elif isinstance(args, str):
            cmd_line = args
        else:
            self.logger.warning("unsupported command format:" + args)
            return None

        self.logger.debug('command: %s', cmd_line)
        cmd_line += '\n'

        self.__lock__.acquire()
        self.console.write(cmd_line.encode())
        r = self.console.read_until(b'OK', 5)
        self.console.read_until(b'NEVER MATCH', 1)
        self.__lock__.release()

        if isinstance(r, bytes):
            r = r.decode()
        self.logger.debug('return: %s', r)
        return r

    def check_connectivity(self):
        if self.console is None:
            return False
        try:
            self.run_cmd("help")
        except Exception:
            return False
        return True

    def disconnect(self):
        if self.console is not None:
            self.console.close()
        self.logger.info("TelnetConsole disconnected")
