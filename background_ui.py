"""Non-persistent background game controls for the desktop launcher."""
import subprocess
from threading import Thread
import tkinter as tk
from tkinter import ttk

from localization import tr
from desktop_environment import background_server
from nested_display import GameWindow, SIZES
from performance_mode import FPS


class Background:
    def __init__(self, owner, bar):
        self.owner = owner
        self.dialog = self.host = None
        self.busy = False
        self.size = tk.StringVar(value=SIZES[0])
        self.private = tk.BooleanVar(value=False)
        self.button = ttk.Button(bar, text=tr("Фоновое окно"), command=self.show)
        self.button.pack(side="right")
        self.direct = (owner.nightcap_button, owner.proxy_button)

    def show(self):
        if self.dialog and self.dialog.winfo_exists():
            self.dialog.lift()
            return
        dialog = self.dialog = tk.Toplevel(self.owner.root)
        dialog.title(tr("Фоновое окно"))
        dialog.transient(self.owner.root)
        dialog.resizable(False, False)
        panel = ttk.Frame(dialog, padding=16)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=tr("Игра в отдельном окне"), style="Title.TLabel").pack(anchor="w")
        ttk.Label(panel, style="Version.TLabel", wraplength=480, justify="left",
                  text=tr("Открой игру, войди в Sol’s RNG и запусти макрос в главном окне. "
                          "Можно переключаться на другие приложения.")).pack(anchor="w", pady=(5, 14))
        settings = ttk.Frame(panel, style="Card.TFrame", padding=(12, 10))
        settings.pack(fill="x")
        ttk.Label(settings, text=tr("Клиент"), style="Card.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(settings, text=tr("Размер окна"), style="Card.TLabel").grid(row=0, column=1, sticky="w")
        ttk.Label(settings, text="Nightcap", style="Card.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 10), pady=(4, 8))
        self.pick_size = ttk.Combobox(settings, textvariable=self.size, values=SIZES, width=18)
        self.pick_size.grid(row=1, column=1, sticky="ew", pady=(4, 8))
        settings.columnconfigure((0, 1), weight=1)
        self.use_link = ttk.Checkbutton(settings, text=tr("Войти по ссылке из «Уведомлений»"), variable=self.private)
        self.use_link.grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Label(panel, text=tr("«Стоп» остановит макрос. При закрытии фонового окна или NLMacro игра завершится."),
                  style="Status.TLabel", justify="left", wraplength=480).pack(anchor="w", pady=12)
        self.message = tk.StringVar(value=tr("Нужны {server} и Flatpak. Запуск без SOCKS5.", server=background_server()))
        ttk.Label(panel, textvariable=self.message, justify="left", wraplength=480).pack(anchor="w", pady=(0, 12))
        actions = ttk.Frame(panel)
        actions.pack(fill="x")
        self.action = ttk.Button(actions, command=self.toggle)
        self.action.pack(side="left")
        ttk.Button(actions, text=tr("Готово"), command=dialog.destroy).pack(side="right")
        self.refresh()

    def refresh(self):
        disabled = self.busy or self.owner.child is not None
        self.button.configure(text=tr("Фон · {client}", client="Nightcap") if self.host else tr("Фоновое окно"),
                              state="disabled" if self.busy else "normal")
        if self.dialog and self.dialog.winfo_exists():
            self.pick_size.configure(state="disabled" if disabled or self.host else "readonly")
            self.use_link.configure(state="disabled" if disabled or self.host else "normal")
            label = tr("Закрыть игру") if self.host else tr("Открыть игру")
            self.action.configure(state="disabled" if disabled else "normal", text=label)
            if self.owner.child is not None:
                self.message.set(tr("Сначала останови макрос."))
            elif self.message.get() == tr("Сначала останови макрос."):
                self.message.set(tr("Фоновое окно открыто. Запусти макрос после входа в Sol’s RNG.") if self.host
                                 else tr("Нужны {server} и Flatpak. Запуск без SOCKS5.", server=background_server()))

    def status(self, text):
        self.owner.feedback.set(text)
        if self.dialog and self.dialog.winfo_exists():
            self.message.set(text)

    def toggle(self):
        if self.busy or self.owner.child or self.owner.closing:
            return
        if self.host:
            self.finish()
            return
        if any(control.instate(["disabled"]) for control in self.direct):
            self.status(tr("Дождись завершения другого запуска."))
            return
        link = self.owner.fields["private_server"].get() if self.private.get() else None
        size = self.size.get()
        setting = self.owner.fields.get("background_fps")
        cap = setting.get() if setting is not None else "0"
        if str(cap) not in tuple(map(str, FPS)):
            self.status("FPS · 0 / 30 / 45 / 60")
            return
        self.pending(tr("Открываю фоновое окно…"))

        def launch():
            window = GameWindow(fps=int(cap))
            try:
                window.launch("nightcap", size, link)
            except (ValueError, RuntimeError) as exc:
                result = None, str(exc)
            except Exception:
                # Exceptions raised by a launcher may contain a private URI.
                result = None, tr("Не удалось запустить игру в фоновом окне.")
            else:
                result = window, tr("Фоновое окно открыто. Запусти макрос после входа в Sol’s RNG.")
            self.owner.messages.put(("background", result))

        Thread(target=launch).start()

    def pending(self, text):
        self.busy = True
        self.status(text)
        self.owner.start_button.configure(state="disabled")
        for control in self.direct:
            control.configure(state="disabled")
        self.refresh()

    def finish(self):
        host = self.host
        self.pending(tr("Закрываю фоновое окно…"))

        def close():
            try:
                host.close()
                message = tr("Фоновое окно закрыто. Доступен обычный запуск.")
            except (OSError, subprocess.SubprocessError):
                message = tr("Не удалось закрыть фоновое окно. Проверь игру.")
            self.owner.messages.put(("background", (None, message)))

        Thread(target=close).start()

    def result(self, host, text):
        self.host = host
        self.busy = False
        if not host:
            for control in self.direct:
                control.configure(state="normal")
        if self.owner.child is None:
            self.owner.start_button.configure(state="normal")
        self.status(text)
        self.refresh()

    def environment(self):
        if not self.host:
            return self.owner.launch_env
        env = self.host.environment
        if not env:
            raise RuntimeError(tr("Потеряно соединение с игровым окном."))
        return {**env, "NLMACRO_LANG": self.owner.launch_env["NLMACRO_LANG"]}

    def tick(self):
        if self.host and not self.busy and (self.owner.closing or not self.host.running()):
            if self.owner.child is not None:
                if not self.owner.stop_requested:
                    self.owner.stop()
            else:
                self.finish()
