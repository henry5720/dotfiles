"""Process-group 測試專用：單核有界負載、fake TTS 握手與可通知的 FIFO reader。"""
from contextlib import contextmanager
import os
from pathlib import Path
import select
import subprocess
import sys
import threading
import time


# ===============================================================
# 單核有界負載與量測
# ===============================================================
def cpu_ticks(cpu):
    if cpu is None:
        return None
    try:
        line = next(line for line in Path('/proc/stat').read_text().splitlines()
                    if line.startswith(f'cpu{cpu} '))
        return [int(n) for n in line.split()[1:9]]
    except (OSError, StopIteration):
        return None


@contextmanager
def one_cpu(pressure):
    """只改本測試的 affinity，結束還原；至多一個負載子行程，25 秒自行退出。"""
    affinity = os.sched_getaffinity(0) if hasattr(os, 'sched_getaffinity') else None
    cpu = max(affinity) if affinity else None
    busy = None
    before = cpu_ticks(cpu)
    metrics = {'mode': 'pressure' if pressure else 'normal', 'cpu': cpu,
               'nice': os.nice(0), 'load_before': os.getloadavg(),
               'pressure_max_seconds': 25 if pressure else 0, 'active_pressure_hooks': 0}
    started = time.monotonic()
    try:
        if affinity:
            os.sched_setaffinity(0, {cpu})
        if pressure:
            code = 'import os,time\nend=time.monotonic()+25\nos.write(1,b"R")\nwhile time.monotonic()<end: pass'
            busy = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, start_new_session=True)
            if not select.select([busy.stdout], [], [], 5)[0] or busy.stdout.read(1) != b'R':
                raise AssertionError('bounded CPU competitor did not become ready')
        yield busy, metrics
    finally:
        if busy:
            if busy.poll() is None:
                busy.kill()
            busy.wait()
            busy.stdout.close()
        if affinity:
            os.sched_setaffinity(0, affinity)
            metrics['affinity_restored'] = os.sched_getaffinity(0) == affinity
        metrics['elapsed'] = time.monotonic() - started
        metrics['load_after'] = os.getloadavg()
        after = cpu_ticks(cpu)
        if before and after:
            delta = [b - a for a, b in zip(before, after)]
            metrics['cpu_busy_fraction'] = 1 - (delta[3] + delta[4]) / max(1, sum(delta))


# ===============================================================
# 有握手的 fake TTS 與 reader
# ===============================================================
class GroupFixture:
    """只假冒朗讀服務：S/D 事件代表 TTS 開始／寫完；第 0 則由 test 放行。"""

    def __init__(self, directory, fifo):
        self.directory = directory
        directory.mkdir()
        self.events_path = directory / 'events'
        self.gate_path = directory / 'gate'
        os.mkfifo(self.events_path)
        os.mkfifo(self.gate_path)
        self.events_fd = os.open(self.events_path, os.O_RDWR | os.O_NONBLOCK)
        self.gate_fd = os.open(self.gate_path, os.O_RDWR | os.O_NONBLOCK)
        self.reader_fd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        # 保留一個無資料的 writer，reader 不會因暫時 EOF 忙轉；等價於服務持續開著。
        self.keep_fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        self.wake_read, self.wake_write = os.pipe()
        self.condition = threading.Condition()
        self.data = b''
        self.started, self.done = {}, set()
        self.buffer = b''
        self.released = False
        self.thread = threading.Thread(target=self.read, daemon=True)
        self.thread.start()

    def read(self):
        while True:
            ready = select.select([self.reader_fd, self.wake_read], [], [])[0]
            if self.wake_read in ready:
                return
            chunk = os.read(self.reader_fd, 65536)
            if chunk:
                with self.condition:
                    self.data += chunk
                    self.condition.notify_all()

    def drain(self):
        while select.select([self.events_fd], [], [], 0)[0]:
            self.buffer += os.read(self.events_fd, 4096)
        while b'\n' in self.buffer:
            line, self.buffer = self.buffer.split(b'\n', 1)
            fields = line.split()
            index = int(fields[1])
            if fields[0] == b'S':
                self.started[index] = {'pid': int(fields[2]), 'pgid': int(fields[3])}
            elif fields[0] == b'D':
                self.done.add(index)
            else:
                raise AssertionError(f'unknown fake TTS event: {line!r}')

    def wait_started(self, index):
        deadline = time.monotonic() + 5
        while index not in self.started:
            self.drain()
            if index in self.started:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.events_fd], [], [], remaining)[0]:
                raise AssertionError(f'fake TTS {index} did not start after hook group was killed')
        return self.started[index]

    def release_first(self):
        if not self.released:
            os.write(self.gate_fd, b'G')
            self.released = True

    def missing(self, messages):
        # 沿用原測試的 10 秒收尾上限，但由收到資料的通知喚醒，不猜 sleep。
        with self.condition:
            self.condition.wait_for(lambda: all(message in self.data for message in messages), timeout=10)
            return [i for i, message in enumerate(messages) if message not in self.data]

    def close(self):
        self.release_first()
        os.write(self.wake_write, b'X')
        self.thread.join()
        for fd in (self.reader_fd, self.keep_fd, self.events_fd, self.gate_fd, self.wake_read, self.wake_write):
            os.close(fd)
