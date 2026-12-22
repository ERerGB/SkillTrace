"""Minimal synchronous Codex App Server client for this two-turn experiment."""

import json
import queue
import subprocess
import threading
import time


class AppServer:
    def __init__(self, workspace):
        self.process = subprocess.Popen(
            ["codex", "app-server", "--stdio"], cwd=workspace,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        )
        self.messages = queue.Queue()
        self.events = []
        self.sequence = 0
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self.call("initialize", clientInfo={"name": "skilltrace-manga", "version": "1"},
                      capabilities={"experimentalApi": True})
            self._send({"method": "initialized"})
        except BaseException:
            self.close()
            raise

    def _read(self):
        try:
            for line in self.process.stdout:
                self.messages.put(json.loads(line))
        finally:
            self.messages.put(None)

    def _send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def receive(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Codex App Server timed out")
        try:
            message = self.messages.get(timeout=remaining)
        except queue.Empty as error:
            raise TimeoutError("Codex App Server timed out") from error
        if message is None:
            raise RuntimeError("Codex App Server exited before completing the probe")
        if "method" in message:
            if "id" in message:
                self._send({"id": message["id"], "error": {"code": -32601, "message": "No interactive approvals"}})
            elif message["method"] in {"turn/completed", "item/completed", "model/rerouted"}:
                self.events.append(message)
        return message

    def call(self, method, **params):
        self.sequence += 1
        self._send({"id": self.sequence, "method": method, "params": params})
        deadline = time.monotonic() + 60
        while True:
            response = self.receive(deadline)
            if "method" not in response and response.get("id") == self.sequence:
                if "error" in response:
                    raise RuntimeError(f"{method}: {response['error'].get('message', 'request failed')}")
                return response["result"]

    def close(self):
        try:
            self.process.stdin.close()
        finally:
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()
