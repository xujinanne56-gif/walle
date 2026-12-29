"""One private socket per lease. A child inherits the kernel lock until it exits."""

import json
import os
import socket
import subprocess
import threading
from pathlib import Path

from .leases import Fault

ROOT = Path(__file__).resolve().parents[1]


class Worker:
    def __init__(self, lease, entry):
        self.s = lease
        self.lock = threading.Lock()
        self.ready = threading.Event()
        self.answer = None
        self.sock, other = socket.socketpair()
        env = dict(
            os.environ,
            PYTHONUNBUFFERED="1",
            LOGURU_LEVEL="CRITICAL",
            PIPECAT_SMART_TURN_LOG_DATA="false",
            CONTENT_LOGGING="false",
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
        )
        try:
            self.child = subprocess.Popen(
                [
                    str(ROOT / "stacks" / lease.options["framework"] / ".venv/bin/python"),
                    "-B",
                    "-m",
                    entry,
                    str(other.fileno()),
                ],
                cwd=ROOT,
                env=env,
                pass_fds=(other.fileno(), lease.guard.fileno()),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            self.sock.close()
            raise Fault(503, "WORKER_FAILED")
        finally:
            other.close()
        threading.Thread(target=self._read, daemon=True).start()

    def alive(self):
        return self.child.poll() is None

    def send(self, data):
        try:
            with self.lock:
                self.sock.sendall(json.dumps(data, ensure_ascii=False).encode() + b"\n")
        except OSError:
            raise Fault(503, "WORKER_FAILED")

    def _read(self):
        try:
            with self.sock.makefile("rb") as stream:
                while raw := stream.readline(524288):
                    msg = json.loads(raw)
                    op = msg["op"]
                    if op == "answer":
                        self.answer = msg["answer"]
                        self.ready.set()
                    elif op == "ready" and self.s.state == "opening":
                        self.s.state = "ready"
                    elif op in ("user", "segment", "ack", "cancel", "clear", "history"):
                        with self.s.mutex:
                            if self.s.state == "closing":
                                continue
                            h = self.s.history
                            if op == "history":
                                self.send(
                                    dict(
                                        op="history",
                                        messages=h.messages,
                                        revision=h.revision,
                                        ref=msg["ref"],
                                    )
                                )
                            else:
                                getattr(h, op)(*msg["args"])
                    else:
                        break
        except (ValueError, OSError, KeyError, TypeError, Fault):
            pass
        finally:
            self.ready.set()
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()

    def stop(self):
        if self.alive():
            try:
                self.send({"op": "close"})
            except Fault:
                pass
            try:
                self.child.wait(timeout=2.4)
            except subprocess.TimeoutExpired:
                self.child.terminate()
                try:
                    self.child.wait(timeout=0.45)
                except subprocess.TimeoutExpired:
                    return False
        return not self.alive()


# Added only after a stack has a real signaling adapter.
ADAPTERS = {}
