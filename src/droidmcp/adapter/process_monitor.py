import threading
import logging
import time
import subprocess
from .adapter import Adapter
from ..constants import COMMAND_TIMEOUT_SEC


class ProcessMonitor(Adapter):
    """
    Monitoring the state of processes on the device.
    """

    def __init__(self, device=None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.enabled = True
        self.device = device
        self.pid2user = {}
        self.pid2ppid = {}
        self.pid2name = {}
        self.lock = threading.Lock()

    def connect(self):
        self.enabled = True
        monitor_thread = threading.Thread(target=self.maintain_process_mapping)
        monitor_thread.start()
        return True

    def disconnect(self):
        self.enabled = False

    def check_connectivity(self):
        return self.enabled

    def maintain_process_mapping(self):
        while self.enabled:
            if self.device is not None:
                ps_cmd = ["adb", "-s", self.device.serial, "shell", "ps"]
            else:
                ps_cmd = ["adb", "shell", "ps"]

            try:
                ps_out = subprocess.check_output(ps_cmd, timeout=COMMAND_TIMEOUT_SEC)
                if not isinstance(ps_out, str):
                    ps_out = ps_out.decode()
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                time.sleep(1)
                continue

            ps_out_lines = ps_out.splitlines()
            if not ps_out_lines:
                time.sleep(1)
                continue

            ps_out_head = ps_out_lines[0].split()
            if len(ps_out_head) < 4 or ps_out_head[0] != "USER" or ps_out_head[1] != "PID":
                self.logger.warning("ps command output format error: %s" % ps_out_head)

            with self.lock:
                for ps_out_line in ps_out_lines[1:]:
                    segs = ps_out_line.split()
                    if len(segs) < 4:
                        continue
                    user = segs[0]
                    pid = segs[1]
                    ppid = segs[2]
                    name = segs[-1]
                    self.pid2name[pid] = name
                    self.pid2ppid[pid] = ppid
                    self.pid2user[pid] = user

            time.sleep(2)
        self.logger.info("ProcessMonitor disconnected")

    def get_process_list(self):
        with self.lock:
            processes = []
            for pid in self.pid2name:
                processes.append({
                    "pid": pid,
                    "ppid": self.pid2ppid.get(pid, ""),
                    "user": self.pid2user.get(pid, ""),
                    "name": self.pid2name[pid],
                })
            return processes
