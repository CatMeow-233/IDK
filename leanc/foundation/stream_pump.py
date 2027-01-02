from __future__ import annotations

import math
import os
import re
import selectors
import subprocess
import threading
import time
from collections.abc import Callable
from enum import Enum

from leanc.foundation.cpu_meter import CpuMeter

__all__ = ["STDERR", "STDOUT", "PumpEnd", "StopRule", "ThreadedStreamPump", "stream_pump"]

PIPE_CHUNK_BYTES = 64 * 1024
INDENTATION_RE = re.compile(rb"\n +")
SELECT_POLL_INTERVAL_S = 0.25
STDOUT, STDERR, STDIN, ABANDONED = "stdout", "stderr", "stdin", "abandoned"

StopRule = Callable[[bytearray, CpuMeter], bool]


class PumpEnd(Enum):
    OUTPUTS_CLOSED = "outputs-closed"
    DEADLINE_PASSED = "deadline-passed"
    OUTPUT_CAP_EXCEEDED = "output-cap-exceeded"
    ABANDONED = "abandoned"
    STOPPED = "stopped"


class StreamPump:
    def __init__(
        self,
        proc: subprocess.Popen,
        stdin_data: bytes | None,
        max_output_bytes: int,
        abandoned: int | None,
        cpu: CpuMeter,
        *,
        drops_indentation: bool,
    ):
        assert proc.stdout is not None and proc.stderr is not None
        self._proc = proc
        self._cpu = cpu
        self.stop: StopRule | None = None
        self.deadline = math.inf
        self._max_output_bytes = max_output_bytes
        self._drops_indentation = drops_indentation
        self._selector = selectors.DefaultSelector()
        self._selector.register(proc.stdout, selectors.EVENT_READ, STDOUT)
        self._selector.register(proc.stderr, selectors.EVENT_READ, STDERR)
        if abandoned is not None:
            self._selector.register(abandoned, selectors.EVENT_READ, ABANDONED)
        self._open_outputs = 2
        self._stdin = memoryview(stdin_data if stdin_data is not None else b"")
        self._stdin_pos = 0
        self.output: dict[str, bytearray] = {STDOUT: bytearray(), STDERR: bytearray()}
        self.truncated = False
        self._feed_stdin_from_the_select_loop_without_blocking()

    def _feed_stdin_from_the_select_loop_without_blocking(self) -> None:
        stdin = self._proc.stdin
        if stdin is None:
            return
        if len(self._stdin) > 0:
            os.set_blocking(stdin.fileno(), False)
            self._selector.register(stdin, selectors.EVENT_WRITE, STDIN)
        else:
            stdin.close()

    def run_until(self, deadline: float) -> PumpEnd:
        self.deadline = deadline
        while self._open_outputs:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                return PumpEnd.DEADLINE_PASSED
            self._cpu.sample()
            if self.stop is not None:
                asked_at = time.monotonic()
                is_stopped = self.stop(self.output[STDOUT], self._cpu)
                self.deadline += time.monotonic() - asked_at
                if is_stopped:
                    return PumpEnd.STOPPED
            for key, _ in self._selector.select(timeout=min(remaining, SELECT_POLL_INTERVAL_S)):
                if key.data == ABANDONED:
                    return PumpEnd.ABANDONED
                if key.data == STDIN:
                    self._write_stdin_chunk(key.fd)
                else:
                    self._read_output_chunk(key)
            if self.truncated:
                return PumpEnd.OUTPUT_CAP_EXCEEDED
        return PumpEnd.OUTPUTS_CLOSED

    def _write_stdin_chunk(self, fd: int) -> None:
        chunk = self._stdin[self._stdin_pos : self._stdin_pos + PIPE_CHUNK_BYTES]
        try:
            self._stdin_pos += os.write(fd, chunk)
        except BlockingIOError:
            return
        except BrokenPipeError:
            self._stdin_pos = len(self._stdin)
        if self._stdin_pos >= len(self._stdin):
            self.close_stdin()

    def _read_output_chunk(self, key: selectors.SelectorKey) -> None:
        chunk = os.read(key.fd, PIPE_CHUNK_BYTES)
        if not chunk:
            self._selector.unregister(key.fileobj)
            self._open_outputs -= 1
            return
        captured = self.output[key.data]
        if self._drops_indentation:
            chunk = INDENTATION_RE.sub(b"\n", chunk.lstrip(b" ") if captured.endswith(b"\n") else chunk)
        room = self._max_output_bytes - len(captured)
        if room > 0:
            captured.extend(chunk[:room])
        if len(chunk) > room:
            self.truncated = True

    def close_stdin(self) -> None:
        stdin = self._proc.stdin
        if stdin is None or stdin.closed:
            return
        if stdin in self._selector.get_map():
            self._selector.unregister(stdin)
        try:
            stdin.close()
        except BrokenPipeError:
            pass

    def close(self) -> None:
        self.close_stdin()
        self._selector.close()


class ThreadedStreamPump:
    def __init__(self, proc: subprocess.Popen, stdin_data: bytes | None, max_output_bytes: int):
        assert proc.stdout is not None and proc.stderr is not None
        self._proc = proc
        self._max_output_bytes = max_output_bytes
        self.output: dict[str, bytearray] = {STDOUT: bytearray(), STDERR: bytearray()}
        self.truncated = False
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._open_outputs = 2
        self._readers = [
            threading.Thread(target=self._read_stream, args=(proc.stdout, STDOUT), daemon=True),
            threading.Thread(target=self._read_stream, args=(proc.stderr, STDERR), daemon=True),
        ]
        for reader in self._readers:
            reader.start()
        self._writer: threading.Thread | None = None
        if proc.stdin is not None:
            if stdin_data:
                self._writer = threading.Thread(target=self._write_stdin, args=(proc.stdin, stdin_data), daemon=True)
                self._writer.start()
            else:
                proc.stdin.close()

    def _read_stream(self, stream, name: str) -> None:
        try:
            while True:
                chunk = stream.read1(PIPE_CHUNK_BYTES) if hasattr(stream, "read1") else stream.read(PIPE_CHUNK_BYTES)
                if not chunk:
                    return
                with self._lock:
                    captured = self.output[name]
                    room = self._max_output_bytes - len(captured)
                    if room > 0:
                        captured.extend(chunk[:room])
                    if len(chunk) > room:
                        self.truncated = True
                        self._done.set()
                        return
        except (OSError, ValueError):
            self._done.set()
        finally:
            with self._lock:
                self._open_outputs -= 1
                if self._open_outputs <= 0:
                    self._done.set()

    def _write_stdin(self, stdin, data: bytes) -> None:
        pos = 0
        view = memoryview(data)
        try:
            while pos < len(view) and not self._done.is_set():
                written = stdin.write(view[pos : pos + PIPE_CHUNK_BYTES])
                if not written:
                    break
                stdin.flush()
                pos += written
        except (BrokenPipeError, OSError, ValueError):
            pos = len(view)
        finally:
            try:
                stdin.close()
            except (BrokenPipeError, OSError):
                self._stdin_closed = True

    def run_until(self, deadline: float) -> PumpEnd:
        self.deadline = deadline
        while True:
            with self._lock:
                if self.truncated:
                    return PumpEnd.OUTPUT_CAP_EXCEEDED
                if self._open_outputs <= 0:
                    return PumpEnd.OUTPUTS_CLOSED
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return PumpEnd.DEADLINE_PASSED
            self._done.wait(timeout=min(remaining, SELECT_POLL_INTERVAL_S))

    def close(self) -> None:
        self._done.set()
        stdin = self._proc.stdin
        if stdin is not None and not stdin.closed:
            try:
                stdin.close()
            except (BrokenPipeError, OSError):
                self._stdin_closed = True


def stream_pump(
    proc: subprocess.Popen,
    stdin_data: bytes | None,
    max_output_bytes: int,
    abandoned: int | None,
    cpu: CpuMeter,
    *,
    drops_indentation: bool = False,
) -> StreamPump | ThreadedStreamPump:
    if os.name == "nt":
        return ThreadedStreamPump(proc, stdin_data, max_output_bytes)
    return StreamPump(proc, stdin_data, max_output_bytes, abandoned, cpu, drops_indentation=drops_indentation)
