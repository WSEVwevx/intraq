"""A real browser for the tests, driven with the standard library: Chrome or Edge without a window, over its own debugging
socket (the DevTools protocol, on this computer only). GitHub's runner has Chrome; this PC has Edge and Chrome."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Optional

from gexsys.providers.lse_stream import WebSocket

NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge")
PLACES = ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")


def find() -> Optional[str]:
    """The browser to use, or None. $INTRAQ_TEST_BROWSER names one."""
    if os.environ.get("INTRAQ_TEST_BROWSER"):
        return os.environ["INTRAQ_TEST_BROWSER"]
    for n in NAMES:
        if shutil.which(n):
            return shutil.which(n)
    for p in PLACES:
        for root in filter(None, (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"))):
            if (Path(root) / p).is_file():
                return str(Path(root) / p)
    return None


class PageError(AssertionError):
    pass


def leash(proc: subprocess.Popen) -> None:
    """Windows ends the browser when this process ends, however it ends: both hang on a job that lives as long as this process. A
    run that was cut off used to leave its browser behind: on 26 Dec 2026 eight of them held 20 GB of this PC's memory. Started
    asleep, so that every process it starts is in the job too. (GitHub throws its whole runner away.)"""
    import ctypes as C
    from ctypes import wintypes as W

    class Basic(C.Structure):
        _fields_ = [("times", C.c_int64 * 2), ("flags", W.DWORD), ("working_set", C.c_size_t * 2), ("processes", W.DWORD),
                    ("affinity", C.c_size_t), ("classes", W.DWORD * 2)]

    class Extended(C.Structure):
        _fields_ = [("basic", Basic), ("io", C.c_uint64 * 6), ("memory", C.c_size_t * 4)]
    k, nt, limits = C.WinDLL("kernel32", use_last_error=True), C.WinDLL("ntdll"), Extended()
    k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = W.HANDLE, [C.c_void_p, W.LPCWSTR]
    k.SetInformationJobObject.argtypes = [W.HANDLE, C.c_int, C.c_void_p, W.DWORD]
    k.AssignProcessToJobObject.argtypes, nt.NtResumeProcess.argtypes = [W.HANDLE, W.HANDLE], [W.HANDLE]
    limits.basic.flags, h = 0x2000, W.HANDLE(int(proc._handle))                 # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    job = k.CreateJobObjectW(None, None)                                        # never closed here: its end is the point
    ok = job and k.SetInformationJobObject(job, 9, C.byref(limits), C.sizeof(limits)) and k.AssignProcessToJobObject(job, h)
    error = C.get_last_error()
    nt.NtResumeProcess(h)
    if not ok:
        raise OSError(f"the test browser is not on its leash: Windows error {error}")


class Browser:
    """One page of its own browser, with its own empty profile. `errors` collects every uncaught script error."""

    def __init__(self, exe: str, width: int = 1366, height: int = 900):
        for old in Path(tempfile.gettempdir()).glob("intraq-browser-*"):         # profiles of runs that were cut off
            with contextlib.suppress(OSError):                                   # another run's browser removes its own at this moment
                if time.time() - old.stat().st_mtime > 86400:
                    shutil.rmtree(old, ignore_errors=True)
        self.dir = tempfile.TemporaryDirectory(prefix="intraq-browser-", ignore_cleanup_errors=True)
        args = [exe, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.dir.name}", "--no-first-run",
                "--no-default-browser-check", "--disable-extensions", "--disable-background-networking", "--disable-sync",
                "--disable-component-update", "--mute-audio", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",      # nothing leaves this computer
                f"--window-size={width},{height}", "about:blank"]
        if os.name != "nt":
            args[1:1] = ["--no-sandbox", "--disable-dev-shm-usage"]        # a runner's container
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=4 if os.name == "nt" else 0)
        try:                                                                    # 4: asleep until it is on the leash
            if os.name == "nt":
                leash(self.proc)
            port = self._port()
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=10) as r:
                target = next(t for t in json.loads(r.read()) if t["type"] == "page")
            self.ws = WebSocket(target["webSocketDebuggerUrl"].replace("localhost", "127.0.0.1"), timeout=30)
            self.n, self.errors = 0, []
            for method in ("Page.enable", "Runtime.enable"):
                self.call(method)
            self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        except BaseException:
            self.close()
            raise

    def _port(self) -> int:
        f, end = Path(self.dir.name) / "DevToolsActivePort", time.monotonic() + 30
        while time.monotonic() < end:
            try:
                return int(f.read_text().splitlines()[0])
            except (OSError, ValueError, IndexError):
                if self.proc.poll() is not None and os.name != "nt":      # (on Windows the first process may hand over)
                    break
                time.sleep(0.05)
        raise RuntimeError("the test browser did not start")

    def send(self, method: str, **params) -> None:
        """Asks and does not wait for the answer: what is sent next follows at once."""
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))

    def call(self, method: str, **params) -> dict:
        self.send(method, **params)
        while True:
            text = self.ws.recv()
            if text is None:
                raise RuntimeError(f"the test browser did not answer {method}")
            m = json.loads(text)
            if m.get("method") == "Runtime.exceptionThrown":
                d = m["params"]["exceptionDetails"]
                self.errors.append((d.get("exception") or {}).get("description") or d.get("text"))
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error'].get('message')}")
                return m["result"]

    def js(self, code: str):
        """The value of an expression in the page (a promise is waited for); a script error raises."""
        r = self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        if r.get("exceptionDetails"):
            d = r["exceptionDetails"]
            raise PageError((d.get("exception") or {}).get("description") or d.get("text"))
        return r["result"].get("value")

    def wait(self, code: str, seconds: float = 10.0, what: str = ""):
        """The first truthy value of `code`, asked again until it comes."""
        end, last = time.monotonic() + seconds, None
        while time.monotonic() < end:
            try:
                last = self.js(code)
                if last:
                    return last
            except (PageError, RuntimeError) as e:         # the page is still loading
                last = e
            time.sleep(0.05)
        raise PageError(f"after {seconds:g} s: {what or code} (last answer: {last!r})")

    def open(self, url: str) -> None:
        self.errors.clear()
        self.call("Page.navigate", url=url)
        self.wait("document.readyState === 'complete'", 20, "the page to load")

    def size(self, width: int, height: int = 900) -> None:
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)

    def shot(self, path: Path) -> None:
        import base64
        Path(path).write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def close(self) -> None:
        try:
            if getattr(self, "ws", None):
                self.call("Browser.close")
        except Exception:                                  # noqa: BLE001 - it is going away either way
            pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.dir.cleanup()
