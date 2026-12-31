"""Read-only measurements for the calibration dialog inside the main window."""
import json
from queue import Empty, Queue
import subprocess
from threading import Thread

import calibration
from localization import language
from runtime_paths import launcher_command


def text(ru, en):
    return en if language() == "en" else ru


def describe(value):
    client, width, height, x, y = value
    return f"{client.title()} · {width}×{height} · X {x} · Y {y}"


def capture(key, env):
    command = launcher_command("calibrate", "--point", key, "--wait", "0")
    try:
        process = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, check=True, timeout=8)
        return json.loads(process.stdout)
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        return None


class CalibrationSession:
    """The renderer never supplies coordinates. Only a fresh measurement may be saved."""

    def __init__(self, owner, send):
        self.owner, self.send = owner, send
        self.timer = self.key = self.pending = self.dialog = None
        self.entries = []

    def close(self):
        if self.timer is not None:
            self.owner.root.after_cancel(self.timer)
        self.timer = self.key = self.pending = self.dialog = None
        self.entries = []

    def display(self, message):
        self.send(calibration=dict(dialog=self.dialog, buttons=calibration.BUTTONS, key=self.key,
                                   entries=[describe(v) for v in self.entries], message=message,
                                   measuring=self.timer is not None, measured=self.pending is not None))

    def blocked(self):
        if self.owner.child is None and not self.owner.background.busy and not self.owner.closing:
            return False
        self.pending = None
        self.display(text("Останови макрос перед калибровкой.", "Stop the macro before calibrating."))
        return True

    def request(self, req):
        op, dialog = req.get("op"), req.get("dialog")
        if type(dialog) is not int:
            return
        if op == "open":
            self.close()
            self.dialog, self.key = dialog, next(iter(calibration.BUTTONS))
        elif self.dialog != dialog:
            return
        if op == "close":
            self.close()
            return
        if self.timer is not None or self.blocked():
            return
        if op in ("open", "choose"):
            key = req.get("key", self.key)
            if key not in calibration.BUTTONS:
                return
            self.key, self.pending = key, None
            self.entries = calibration.load().get(self.key, [])
            self.display(text("Точка сохраняется для клиента и размера игрового окна.",
                              "Points are saved for the game client and window size."))
        elif op == "measure":
            self.pending = None
            self.count(5)
        elif op == "save" and self.pending is not None:
            self.store(self.pending)
        elif op == "reset":
            index = req.get("index")
            if type(index) is int and 0 <= index < len(self.entries):
                self.store(None, reset=self.entries[index])

    def count(self, seconds):
        self.timer = None
        if self.key is None or self.blocked():
            return
        if seconds:
            button = calibration.BUTTONS[self.key]
            self.timer = self.owner.root.after(1000, self.count, seconds - 1)
            self.display(text(f"Наведи курсор на {button}. Осталось {seconds} с.",
                              f"Point at {button}. {seconds}s left."))
            return
        try:
            env = self.owner.background.environment()
        except RuntimeError:
            self.finish(None)
            return
        # A closed dialog drops this queue and cancels its polling callback.
        result = Queue()
        key = self.key
        Thread(target=lambda: result.put(capture(key, env)), daemon=True).start()
        self.timer = self.owner.root.after(100, self.poll, result)
        self.display(text("Проверяю положение курсора…", "Checking pointer position…"))

    def poll(self, result):
        self.timer = None
        try:
            point = result.get_nowait()
        except Empty:
            self.timer = self.owner.root.after(100, self.poll, result)
            return
        self.finish(point)

    def finish(self, point):
        if self.key is None or self.blocked():
            return
        if calibration.valid(point):
            self.pending = point
            self.display(text("Новая точка · ", "New point · ") + describe(point))
        else:
            self.display(text("Не удалось подтвердить кнопку. Проверь окно игры и положение курсора.",
                              "Could not confirm the button. Check the game window and pointer position."))

    def store(self, point, *, reset=None):
        try:
            calibration.save(self.key, point, reset=reset)
        except (OSError, ValueError):
            self.display(text("Не удалось сохранить калибровку.", "Could not save calibration."))
            return
        self.entries = calibration.load().get(self.key, [])
        self.pending = None
        self.display(text("Точка сохранена.", "Point saved.") if point else text("Точка сброшена.", "Point reset."))
