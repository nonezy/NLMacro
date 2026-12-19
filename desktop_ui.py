"""Desktop controls for NLMacro."""
import os
from queue import Empty, Queue
import re
import signal
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

import desktop_config
from desktop_environment import DESKTOP_MODES
import discord_notify
from sober_proxy import parse_port
from localization import language, tr
from runtime_paths import VERSION, launcher_command, resource

BG, PANEL, LINE = "#111521", "#191f2d", "#2b354b"
TEXT, MUTED, ACCENT = "#f1f4ff", "#aebad2", "#a9aaff"
FONT = "DejaVu Sans"
DESKTOP_MODE_IDS = tuple(DESKTOP_MODES)
LANGUAGE_IDS = tuple(desktop_config.LANGUAGES)


class Window:
    def __init__(self, root):
        self.root = root
        self.child = None
        self.messages = Queue()
        self.closing = False
        self.stop_requested = False
        self.last_error = None
        self.config = desktop_config.load()
        self.launch_env = {**os.environ, "NLMACRO_LANG": language()}
        self.fields = {
            key: (tk.BooleanVar(value=value) if isinstance(value, bool) else tk.StringVar(value=value))
            for key, value in self.config.items() if key not in ("desktop_mode", "language")
        }
        self.status = tk.StringVar(value=tr("Готов к запуску"))
        self.feedback = tk.StringVar()
        self.biome = tk.StringVar(value="—")
        self.caught = tk.StringVar(value="0")
        self.sold = tk.StringVar(value="0")
        root.title("NLMacro")
        root.geometry("800x830")
        root.minsize(640, 710)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT, font=(FONT, 11))
        style.configure("Card.TFrame", background=PANEL)
        style.configure("Card.TLabel", background=PANEL, foreground=TEXT, font=(FONT, 10))
        style.configure("CardMuted.TLabel", background=PANEL, foreground=MUTED, font=(FONT, 10))
        style.configure("Metric.TLabel", background=PANEL, foreground=TEXT, font=(FONT, 17, "bold"))
        style.configure("Title.TLabel", font=(FONT, 24, "bold"))
        style.configure("Status.TLabel", foreground=ACCENT, font=(FONT, 10, "bold"))
        style.configure("Version.TLabel", foreground=MUTED, font=(FONT, 10))
        style.configure("Section.TLabel", background=PANEL, foreground=TEXT, font=(FONT, 13, "bold"))
        style.configure("TCheckbutton", background=PANEL, foreground=TEXT, font=(FONT, 10), padding=(0, 3))
        style.map("TCheckbutton", background=[("active", PANEL)], indicatorcolor=[("selected", "#858af6")])
        style.configure("TEntry", fieldbackground=BG, foreground=TEXT, insertcolor=TEXT,
                        bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=6)
        style.configure("TCombobox", background=LINE, arrowcolor=TEXT, padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", TEXT)])
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 5))
        style.configure("TNotebook.Tab", background=BG, foreground=MUTED, padding=(12, 6), font=(FONT, 10))
        style.map("TNotebook.Tab", background=[("selected", LINE), ("active", PANEL)],
                  foreground=[("selected", TEXT), ("active", TEXT)])
        style.configure("TButton", background=LINE, foreground=TEXT, borderwidth=0, padding=(12, 7), font=(FONT, 10))
        style.map("TButton", background=[("active", "#3a4764")], foreground=[("disabled", MUTED)])
        style.configure("Primary.TButton", background="#a9aaff", foreground="#181930", font=(FONT, 10, "bold"))
        style.map("Primary.TButton", background=[("active", "#c3c4ff"), ("disabled", LINE)],
                  foreground=[("disabled", MUTED)])

        shell = ttk.Frame(root, padding=(22, 15))
        shell.pack(fill="both", expand=True)
        header = ttk.Frame(shell)
        header.pack(fill="x")
        icon_path = resource("mmacro.png")
        if icon_path.is_file():
            icon = tk.PhotoImage(file=icon_path)
            root.iconphoto(True, icon)
            self.header_icon = icon.subsample(max(1, icon.width() // 32))
            ttk.Label(header, image=self.header_icon).pack(side="left", padx=(0, 8))
        ttk.Label(header, text="NLMacro", style="Title.TLabel").pack(side="left")
        ttk.Label(header, textvariable=self.status, style="Status.TLabel").pack(side="right")

        overview = ttk.Frame(shell)
        overview.pack(fill="x", pady=(12, 10))
        for col, (caption, value) in enumerate((
            (tr("Текущий биом"), self.biome), (tr("Уловов за сеанс"), self.caught), (tr("Продано групп"), self.sold),
        )):
            overview.columnconfigure(col, weight=1, uniform="metrics")
            card = ttk.Frame(overview, style="Card.TFrame", padding=(12, 7))
            card.grid(row=0, column=col, sticky="nsew", padx=(0, 8) if col < 2 else 0)
            ttk.Label(card, text=caption, style="CardMuted.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=value, style="Metric.TLabel").pack(anchor="w")

        tabs = ttk.Notebook(shell)
        tabs.pack(fill="x")
        macro = ttk.Frame(tabs)
        notifications = ttk.Frame(tabs)
        tabs.add(macro, text=tr("Макрос"))
        tabs.add(notifications, text=tr("Уведомления"))
        play = self.section(macro, tr("Автоматизация"))
        self.check(play, tr("Рыбалка и автопродажа"), "fishing", 1, 0)
        self.check(play, "Biome Randomizer", "biome_randomizer", 1, 2, span=2)
        self.check(play, tr("VIP-маршрут"), "vip", 2, 0)
        self.check(play, "Strange Controller", "strange_controller", 2, 2, span=2)
        self.check(play, "Anti-AFK", "anti_afk", 3, 0)
        ttk.Label(play, text=tr("Уловов до продажи"), style="Card.TLabel").grid(row=3, column=2, sticky="w")
        ttk.Entry(play, textvariable=self.fields["sell_every"], width=6).grid(row=3, column=3, sticky="w", padx=(8, 0))
        ttk.Label(play, text=tr("Интервал прыжков, с"), style="Card.TLabel").grid(row=4, column=0, sticky="w")
        ttk.Entry(play, textvariable=self.fields["anti_afk_interval"], width=6).grid(
            row=4, column=1, sticky="w", padx=8)
        ttk.Label(play, text=tr("0 — продавать при полной сумке"), style="CardMuted.TLabel").grid(
            row=4, column=2, columnspan=2, sticky="w")
        ttk.Label(play, text=tr("Рабочее окружение"), style="Card.TLabel").grid(
            row=5, column=0, sticky="w", pady=(5, 0))
        self.desktop_mode = ttk.Combobox(play, values=tuple(map(tr, DESKTOP_MODES.values())), state="readonly", width=16)
        self.desktop_mode.current(DESKTOP_MODE_IDS.index(self.config["desktop_mode"]))
        self.desktop_mode.grid(row=5, column=1, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Label(play, text=tr("Язык / Language"), style="Card.TLabel").grid(
            row=6, column=0, sticky="w", pady=(5, 0))
        self.language_choice = ttk.Combobox(play, values=tuple(desktop_config.LANGUAGES.values()),
                                            state="readonly", width=16)
        self.language_choice.current(LANGUAGE_IDS.index(self.config["language"]))
        self.language_choice.grid(row=6, column=1, columnspan=2, sticky="w", pady=(5, 0))
        self.language_choice.bind("<<ComboboxSelected>>", self.save_language)

        discord = self.section(notifications, "Discord")
        self.check(discord, tr("Отправлять уведомления"), "discord", 1, 0)
        discord.columnconfigure(1, weight=1)
        for row, (key, label) in enumerate((
            ("webhook_url", tr("URL вебхука")), ("private_server", tr("Приватный сервер (по желанию)")),
        ), 2):
            ttk.Label(discord, text=label, style="Card.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)
            ttk.Entry(discord, textvariable=self.fields[key], show="•" if key == "webhook_url" else "").grid(
                row=row, column=1, columnspan=3, sticky="ew", pady=3)
        self.test_button = ttk.Button(discord, text=tr("Проверить вебхук"), command=self.test_webhook)
        self.test_button.grid(row=4, column=1, sticky="w", pady=(4, 0))
        events = self.section(notifications, tr("События"))
        event_rows = (
            ("notify_biome_start", "notify_biome_end"),
            ("notify_mari", "notify_rin"),
            ("notify_jester", "notify_status"),
            ("notify_br",),
            ("notify_sc",),
        )
        for row, keys in enumerate(event_rows, 1):
            for col, key in enumerate(keys):
                label = tr(desktop_config.NOTIFICATION_LABELS[key])
                self.check(events, label, key, row, col * 2, span=4 if len(keys) == 1 else 2)
        ttk.Label(events, text=tr("Обнаружение торговцев проверено только в Nightcap.\n"
                                  "В Sober распознавание открытого чата через OCR экспериментальное."),
                  style="CardMuted.TLabel", justify="left", wraplength=520).grid(
            row=6, column=0, columnspan=4, sticky="w", pady=(3, 0))
        self.check(events, tr("Резерв: распознавать открытый чат (OCR)"), "merchant_chat_ocr", 7, 0, span=4)

        actions = ttk.Frame(shell)
        actions.pack(fill="x", pady=(2, 5), before=tabs)
        self.start_button = ttk.Button(actions, text=tr("Запустить"), style="Primary.TButton", command=self.start)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(actions, text=tr("Стоп"), command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=7)
        ttk.Button(actions, text=tr("Сохранить настройки"), command=self.save).pack(side="right")

        def toggle_settings():
            if tabs.winfo_manager():
                tabs.pack_forget()
                settings_toggle.configure(text=tr("Показать настройки"))
            else:
                tabs.pack(fill="x", before=clients)
                settings_toggle.configure(text=tr("Скрыть настройки"))

        settings_toggle = ttk.Button(actions, text=tr("Скрыть настройки"), command=toggle_settings)
        settings_toggle.pack(side="right", padx=(0, 7))
        clients = ttk.Frame(shell)
        clients.pack(fill="x", pady=(1, 5))
        self.sober_button = ttk.Button(clients, text=tr("Открыть Sober"), command=self.open_sober)
        self.sober_button.pack(side="left")
        self.nightcap_button = ttk.Button(clients, text=tr("Открыть Nightcap"), command=self.open_nightcap)
        self.nightcap_button.pack(side="left", padx=7)
        proxy = ttk.Frame(shell)
        proxy.pack(fill="x", pady=(1, 6))
        ttk.Label(proxy, text=tr("Порт SOCKS5")).pack(side="left")
        ttk.Entry(proxy, textvariable=self.fields["proxy_port"], width=7).pack(side="left", padx=8)
        self.proxy_buttons = {
            "sober": ttk.Button(proxy, text=tr("Sober через прокси"), command=lambda: self.open_proxy("sober", "Sober")),
            "nightcap": ttk.Button(proxy, text=tr("Nightcap через прокси"),
                                   command=lambda: self.open_proxy("nightcap", "Nightcap")),
        }
        for button in self.proxy_buttons.values():
            button.pack(side="left", padx=(0, 7))
        ttk.Label(shell, textvariable=self.feedback, style="Status.TLabel", wraplength=740).pack(fill="x", pady=(0, 7))
        log_header = ttk.Frame(shell)
        log_header.pack(fill="x")
        ttk.Label(log_header, text=tr("Журнал сеанса")).pack(side="left")
        ttk.Label(log_header, text=f"v{VERSION}", style="Version.TLabel").pack(side="right")
        self.log = ScrolledText(shell, height=7, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                                bd=0, padx=10, pady=7, font=("monospace", 9), state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, pady=(4, 0))

        def resize_tabs():
            page = tabs.nametowidget(tabs.select())
            tabs.configure(height=page.winfo_reqheight())

        tabs.bind("<<NotebookTabChanged>>", lambda _event: tabs.after_idle(resize_tabs))
        root.update_idletasks()
        resize_tabs()
        root.after(90, self.poll)

    def section(self, parent, title):
        card = ttk.Frame(parent, style="Card.TFrame", padding=(12, 8))
        card.pack(fill="x", pady=(0, 9))
        ttk.Label(card, text=title, style="Section.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 3))
        return card

    def check(self, parent, text, key, row, column, *, span=2):
        ttk.Checkbutton(parent, text=text, variable=self.fields[key]).grid(
            row=row, column=column, columnspan=span, sticky="w", padx=(0, 12))

    def links(self):
        return discord_notify.webhook_settings(self.fields["webhook_url"].get(), self.fields["private_server"].get())

    def save_language(self, _event):
        settings = desktop_config.load()
        selected = LANGUAGE_IDS[self.language_choice.current()]
        try:
            desktop_config.save({**settings, "language": selected})
        except OSError:
            self.language_choice.current(LANGUAGE_IDS.index(settings["language"]))
            self.feedback.set(tr("Не удалось сохранить язык."))
            return
        notice = ("Language saved. Reopen NLMacro to apply it." if selected == "en"
                  else "Настройки языка сохранены. Переоткрой NLMacro.")
        self.feedback.set(notice)

    def save(self):
        try:
            settings = {key: field.get() for key, field in self.fields.items()}
            settings["desktop_mode"] = DESKTOP_MODE_IDS[self.desktop_mode.current()]
            settings["language"] = LANGUAGE_IDS[self.language_choice.current()]
            try:
                settings["sell_every"] = int(settings["sell_every"])
                if settings["sell_every"] < 0:
                    raise ValueError
            except ValueError:
                raise ValueError(tr("Укажи число уловов от 0 и выше.")) from None
            try:
                settings["anti_afk_interval"] = int(settings["anti_afk_interval"])
                if settings["anti_afk_interval"] < 1:
                    raise ValueError
            except ValueError:
                raise ValueError(tr("Укажи интервал Anti-AFK целым числом секунд от 1.")) from None
            if settings["discord"]:
                self.links()
            desktop_config.save(settings)
        except (OSError, ValueError) as error:
            self.feedback.set(str(error) if isinstance(error, ValueError) else tr("Не удалось сохранить настройки."))
            return False
        self.feedback.set(tr("Настройки сохранены."))
        return True

    def test_webhook(self):
        try:
            endpoint = discord_notify.webhook_endpoint(self.fields["webhook_url"].get())
        except ValueError as error:
            self.feedback.set(str(error))
            return
        self.test_button.configure(state="disabled")
        self.feedback.set(tr("Проверяю доступ к вебхуку…"))

        def verify():
            self.messages.put(("test", discord_notify.check_webhook(endpoint)))

        Thread(target=verify, daemon=True).start()

    def open_sober(self):
        try:
            discord_notify.server_link(self.fields["private_server"].get())
        except ValueError as error:
            self.feedback.set(str(error))
            return
        if not self.save():
            return
        self.sober_button.configure(state="disabled")
        self.feedback.set(tr("Открываю приватный сервер в Sober…"))

        def run():
            try:
                result = subprocess.run(launcher_command("sober"), capture_output=True, text=True,
                                        timeout=22, env=self.launch_env)
                message = result.stdout.strip() if result.returncode else tr("Подтверди вход в браузере и дождись Sol’s RNG.")
            except (OSError, subprocess.SubprocessError):
                message = tr("Не удалось запустить Sober.")
            self.messages.put(("sober", message or tr("Не удалось запустить Sober.")))

        Thread(target=run, daemon=True).start()

    def open_nightcap(self):
        try:
            settings = desktop_config.load()
            settings["desktop_mode"] = DESKTOP_MODE_IDS[self.desktop_mode.current()]
            desktop_config.save(settings)
        except OSError:
            self.feedback.set(tr("Не удалось сохранить рабочее окружение."))
            return
        self.nightcap_button.configure(state="disabled")
        self.feedback.set(tr("Открываю Nightcap с диагностикой торговцев…"))

        def run():
            try:
                result = subprocess.run(launcher_command("nightcap"), capture_output=True, text=True,
                                        timeout=15, env=self.launch_env)
                message = result.stdout.strip()
            except (OSError, subprocess.SubprocessError):
                message = ""
            self.messages.put(("nightcap", message or tr("Не удалось запустить Nightcap.")))

        Thread(target=run, daemon=True).start()

    def open_proxy(self, launcher_mode, client):
        try:
            port = parse_port(self.fields["proxy_port"].get())
            settings = desktop_config.load()
            settings["proxy_port"] = str(port)
            settings["desktop_mode"] = DESKTOP_MODE_IDS[self.desktop_mode.current()]
            desktop_config.save(settings)
        except ValueError as error:
            self.feedback.set(str(error))
            return
        except OSError:
            self.feedback.set(tr("Не удалось сохранить порт SOCKS5."))
            return

        self.set_proxy_buttons(launcher_mode, "disabled")
        self.feedback.set(tr("Проверяю SOCKS5 и поднимаю туннель…"))

        def run():
            try:
                with subprocess.Popen(
                    launcher_command(launcher_mode, "--proxy", str(port)),
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                    env=self.launch_env,
                ) as process:
                    last = ""
                    for line in process.stdout:
                        if line.strip():
                            last = line.strip()
                            self.messages.put(("proxy", last))
                    returncode = process.wait()
                    if not last:
                        self.messages.put(("proxy", tr("Не удалось запустить {client} через SOCKS5.", client=client)))
                    elif not returncode:
                        self.messages.put(("proxy", tr("Прокси-сеанс {client} завершён.", client=client)))
            except OSError:
                self.messages.put(("proxy", tr("Не удалось запустить {client} через SOCKS5.", client=client)))
            finally:
                self.messages.put(("proxy_exit", launcher_mode))

        Thread(target=run, daemon=True).start()

    def set_proxy_buttons(self, launcher_mode, state):
        direct = self.sober_button if launcher_mode == "sober" else self.nightcap_button
        direct.configure(state=state)
        self.proxy_buttons[launcher_mode].configure(state=state)

    def start(self):
        if self.child is not None or not self.save():
            return
        try:
            self.child = subprocess.Popen(
                launcher_command("run", "--desktop-config"),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                env={**self.launch_env, "PYTHONUNBUFFERED": "1"},
            )
        except OSError:
            self.feedback.set(tr("Не удалось запустить NLMacro."))
            return
        for value in (self.caught, self.sold):
            value.set("0")
        self.biome.set("—")
        self.last_error = None
        self.status.set(tr("Сеанс запущен"))
        if any(self.fields[key].get() for key in ("fishing", "biome_randomizer", "strange_controller", "anti_afk")):
            self.feedback.set(tr("Переключись на окно Sol’s RNG в течение 30 секунд."))
        else:
            self.feedback.set(tr("Отслеживаю события Sol’s RNG."))
        self.start_button.configure(state="disabled")
        self.desktop_mode.configure(state="disabled")
        self.stop_button.configure(state="normal")
        child = self.child

        def collect():
            with child.stdout as stream:
                for line in stream:
                    self.messages.put(("log", line.rstrip()))
            self.messages.put(("exit", child.wait()))

        Thread(target=collect, daemon=True).start()

    def stop(self):
        if self.child is not None and self.child.poll() is None:
            self.stop_requested = True
            try:
                self.child.terminate()
            except ProcessLookupError:
                pass
            self.status.set(tr("Останавливается…"))
            self.stop_button.configure(state="disabled")

    def close(self):
        if self.child is None:
            self.root.destroy()
        else:
            self.closing = True
            self.stop()

    def log_line(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        count = int(self.log.index("end-1c").split(".", 1)[0])
        if count > 600:
            self.log.delete("1.0", f"{count - 500}.0")
        self.log.see("end")
        self.log.configure(state="disabled")
        message = re.sub(r"^\d{2}:\d{2}:\d{2} ", "", line)
        aura_restart_prefix = tr("Сбой Aura Storage: {reason} Перезапускаю NLMacro ({attempt}/{limit}).").split("{reason}")[0]
        if message.startswith(aura_restart_prefix) or message == tr(
                "Aura Storage закрыто. Продолжаю рыбалку с текущей аурой до конца сеанса."):
            self.feedback.set(message)
        elif message == "aura_unequipped" and self.feedback.get().startswith(aura_restart_prefix):
            self.feedback.set("")
        if message.startswith((tr("Ошибка NLMacro:"), tr("Активное окно"), tr("Не найдены команды:"),
                               tr("Открой Sol’s RNG"), tr("Рыбалка остановлена:"), tr("Макрос уже запущен."))):
            self.last_error = message
        biome_prefix = tr("Биом: ")
        if message.startswith(biome_prefix):
            value = message.removeprefix(biome_prefix)
            self.biome.set(value if len(value) <= 24 else value[:21] + "…")
        if match := re.search(r"\bcatch n=(\d+)", line):
            self.caught.set(match[1])
        if match := re.search(r"\bsell_(?:done|incomplete) sell_alls=(\d+)", line):
            self.sold.set(str(int(self.sold.get()) + int(match[1])))

    def poll(self):
        for _ in range(80):
            try:
                kind, value = self.messages.get_nowait()
            except Empty:
                break
            if kind == "log":
                self.log_line(value)
            elif kind == "test":
                self.feedback.set(tr("Вебхук недоступен ({error}).", error=value) if value else tr("Вебхук доступен."))
                self.test_button.configure(state="normal")
            elif kind == "sober":
                self.sober_button.configure(state="normal")
                self.feedback.set(value)
            elif kind == "nightcap":
                self.nightcap_button.configure(state="normal")
                self.feedback.set(value)
            elif kind == "proxy":
                self.feedback.set(value)
            elif kind == "proxy_exit":
                self.set_proxy_buttons(value, "normal")
            elif kind == "exit":
                self.child = None
                # Stop can arrive before the runner installs its signal handler.
                stopped = value == 0 or (self.stop_requested and value == -signal.SIGTERM)
                self.stop_requested = False
                if self.closing:
                    self.root.destroy()
                    return
                self.status.set(tr("Остановлен") if stopped else tr("Сеанс завершился с ошибкой"))
                self.feedback.set(self.last_error or tr("Последние события доступны в журнале."))
                self.start_button.configure(state="normal")
                self.desktop_mode.configure(state="readonly")
                self.stop_button.configure(state="disabled")
        self.root.after(90, self.poll)


def main():
    try:
        root = tk.Tk(className="NLMacro")
    except tk.TclError:
        print(tr("Не удалось открыть графическое окно. Запусти NLMacro из графического сеанса Linux."), file=sys.stderr)
        return 1
    Window(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
