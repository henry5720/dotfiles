#!/usr/bin/env python3
"""只供 process-group 測試的 TTS：回報開始／完成，第 0 則等 test 放行才輸出。"""
import os
from pathlib import Path
import select
import sys

root = Path(sys.argv[1])
text = sys.stdin.read()
index = int(text[1:-1])  # 測試固定輸入「第 N 則」，不讀任何真實設定或服務
fd = os.open(root / 'events', os.O_WRONLY | os.O_NONBLOCK)
try:
    os.write(fd, f'S {index} {os.getpid()} {os.getpgrp()}\n'.encode())
    if index == 0:
        gate = os.open(root / 'gate', os.O_RDONLY | os.O_NONBLOCK)
        try:
            if not select.select([gate], [], [], 5)[0] or os.read(gate, 1) != b'G':
                raise RuntimeError('test did not release first fake TTS')
        finally:
            os.close(gate)
    sys.stdout.write(text)
    sys.stdout.flush()
    os.write(fd, f'D {index}\n'.encode())
finally:
    os.close(fd)
