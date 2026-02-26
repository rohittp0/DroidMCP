import subprocess
import logging
import threading
from .adapter import Adapter


class Logcat(Adapter):
    """
    A connection with the target device through logcat.
    """

    def __init__(self, device=None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.device = device
        self.connected = False
        self.process = None
        self.recent_lines = []
        self._lock = threading.Lock()

    def connect(self):
        self.device.adb.run_cmd("logcat -c")
        self.process = subprocess.Popen(
            ["adb", "-s", self.device.serial, "logcat", "-v", "threadtime", "*:I"],
            stdin=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdout=subprocess.PIPE
        )
        listen_thread = threading.Thread(target=self.handle_output)
        listen_thread.start()

    def disconnect(self):
        self.connected = False
        if self.process is not None:
            self.process.terminate()

    def check_connectivity(self):
        return self.connected

    def get_recent_lines(self, max_lines=100):
        with self._lock:
            lines = self.recent_lines[-max_lines:]
            self.recent_lines = []
        return lines

    def handle_output(self):
        self.connected = True
        while self.connected:
            if self.process is None:
                continue
            line = self.process.stdout.readline()
            if not isinstance(line, str):
                line = line.decode(errors='replace')
            with self._lock:
                self.recent_lines.append(line)
                # Keep buffer bounded
                if len(self.recent_lines) > 5000:
                    self.recent_lines = self.recent_lines[-2500:]
        self.logger.info("Logcat disconnected")
