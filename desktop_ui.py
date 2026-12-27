"""Desktop controls for NLMacro."""
import os
from queue import Empty, Queue
import re
import signal
import subprocess
import sys
from threading import Thread
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import desktop_config
from background_ui import Background
from desktop_environment import DESKTOP_MODES
import discord_notify
import crash_report
import profiles
import live_session
from biome_names import base_biome
from session_panel import SessionPanel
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
        self.diagnostic_window = None
        self.stats_window = None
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
        self.bag = 0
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
        style.configure("CardAccent.TLabel", background=PANEL, foreground=ACCENT, font=(FONT, 10, "bold"))
        style.configure("Settings.Vertical.TScrollbar", troughcolor=BG, background=LINE, bordercolor=BG,
                        lightcolor=LINE, darkcolor=LINE, arrowcolor=MUTED)
        style.configure("Version.TLabel", foreground=MUTED, font=(FONT, 10))
        style.configure("Section.TLabel", background=PANEL, foreground=TEXT, font=(FONT, 13, "bold"))
        style.configure("TCheckbutton", background=PANEL, foreground=TEXT, font=(FONT, 10), padding=(0, 3))
        style.map("TCheckbutton", background=[("active", PANEL)], indicatorcolor=[("selected", "#858af6")])
        style.configure("TEntry", fieldbackground=BG, foreground=TEXT, insertcolor=TEXT,
                        bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=6)
        style.configure("TCombobox", background=LINE, foreground=TEXT, fieldbackground=BG, insertcolor=TEXT,
                        arrowcolor=TEXT, padding=4)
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

        shell = ttk.Frame(root, padding=(16, 12))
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

        settings = ttk.Frame(shell)
        settings.pack(fill="x")
        view = tk.Canvas(settings, bg=BG, bd=0, highlightthickness=0, height=1, yscrollincrement=1)
        scrollbar = ttk.Scrollbar(settings, command=view.yview, style="Settings.Vertical.TScrollbar")
        view.configure(yscrollcommand=scrollbar.set)
        view.pack(side="left", fill="x", expand=True)
        tabs = ttk.Notebook(view)
        page_id = view.create_window(0, 0, window=tabs, anchor="nw")
        macro = ttk.Frame(tabs)
        notifications = ttk.Frame(tabs)
        quests = ttk.Frame(tabs)
        biomes = ttk.Frame(tabs)
        presets = ttk.Frame(tabs)
        tabs.add(macro, text=tr("Макрос"))
        tabs.add(notifications, text=tr("Уведомления"))
        tabs.add(quests, text=tr("Квесты"))
        tabs.add(biomes, text=tr("Биомы"))
        tabs.add(presets, text=tr("Профили"))
        self.session = SessionPanel(tabs)
        tabs.add(self.session, text=tr("Сеанс"))
        ttk.Label(header, textvariable=self.session.values["elapsed"], style="Version.TLabel").pack(
            side="right", padx=(0, 12))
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
        self.check(play, tr("Memory Match каждые 12 ч"), "memory_match", 5, 0)
        self.check(play, tr("Продать рыбу при старте"), "sell_on_start", 5, 2)
        ttk.Label(play, text=tr("Видов за продажу"), style="Card.TLabel").grid(row=6, column=0, sticky="w")
        ttk.Entry(play, textvariable=self.fields["sell_limit"], width=6).grid(row=6, column=1, sticky="w", padx=8)
        ttk.Label(play, text=tr("0 — продать все виды рыбы"), style="CardMuted.TLabel").grid(
            row=6, column=2, columnspan=2, sticky="w")
        ttk.Label(play, text=tr("Рабочее окружение"), style="Card.TLabel").grid(
            row=7, column=0, sticky="w", pady=(5, 0))
        self.desktop_mode = ttk.Combobox(play, values=tuple(map(tr, DESKTOP_MODES.values())), state="readonly", width=16)
        self.desktop_mode.current(DESKTOP_MODE_IDS.index(self.config["desktop_mode"]))
        self.desktop_mode.grid(row=7, column=1, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Label(play, text=tr("Язык / Language"), style="Card.TLabel").grid(
            row=8, column=0, sticky="w", pady=(5, 0))
        self.language_choice = ttk.Combobox(play, values=tuple(desktop_config.LANGUAGES.values()),
                                            state="readonly", width=16)
        self.language_choice.current(LANGUAGE_IDS.index(self.config["language"]))
        self.language_choice.grid(row=8, column=1, columnspan=2, sticky="w", pady=(5, 0))
        self.language_choice.bind("<<ComboboxSelected>>", self.save_language)
        speed = ttk.Frame(play, style="Card.TFrame")
        speed.grid(row=7, column=3, rowspan=2, sticky="w", padx=(8, 0), pady=(5, 0))
        self.speed_label = tk.StringVar()
        ttk.Label(speed, textvariable=self.speed_label, style="Card.TLabel").pack(anchor="w")
        self.speed_control = tk.Scale(
            speed, variable=self.fields["pc_speed"], orient="horizontal", length=134, width=13, sliderlength=18,
            from_=desktop_config.PC_SPEEDS[0], to=desktop_config.PC_SPEEDS[-1], resolution=.1, showvalue=False,
            bg=ACCENT, troughcolor=LINE, activebackground=TEXT, highlightbackground=PANEL,
            highlightcolor=ACCENT, bd=0, sliderrelief="flat", takefocus=True)
        self.speed_control.pack(anchor="w")
        self.fields["pc_speed"].trace_add("write", self.refresh_speed)
        self.refresh_speed()

        self.check(play, tr("Снимать ауру один раз за сеанс"), "unequip_once", 9, 0)
        keyboard = ttk.Frame(play, style="Card.TFrame")
        keyboard.grid(row=9, column=2, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Label(keyboard, text=tr("Раскладка"), style="Card.TLabel").pack(side="left")
        self.keyboard_choice = ttk.Combobox(keyboard, textvariable=self.fields["keyboard_layout"],
                                            values=desktop_config.KEYBOARD_LAYOUTS, state="readonly", width=10)
        self.keyboard_choice.pack(side="left", padx=(8, 0))

        ttk.Label(play, text=tr("Клики Hyprland"), style="Card.TLabel").grid(row=10, column=0, sticky="w", pady=(5, 0))
        self.click_choice = ttk.Combobox(play, textvariable=self.fields["click_engine"],
                                        values=desktop_config.CLICK_ENGINES, state="readonly", width=12)
        self.click_choice.grid(row=10, column=1, sticky="w", pady=(5, 0))
        ttk.Label(play, text=tr("В фоне используется XTEST"), style="CardMuted.TLabel").grid(
            row=10, column=2, columnspan=2, sticky="w", pady=(5, 0))

        ttk.Button(play, text=tr("Скорость действий"), command=self.edit_paces).grid(
            row=11, column=0, columnspan=2, sticky="w", pady=(6, 0))

        board = self.section(quests, tr("Доска квестов"))
        self.check(board, tr("Автоматически принимать задания"), "quest_board", 1, 0, span=4)
        self.check(board, tr("Забирать награды за все выполненные задания"), "quest_claim", 2, 0, span=4)
        ttk.Label(board, text=tr("Макрос проверяет доску при запуске и затем раз в час. "
                                "Если у тебя есть VIP, включи VIP-маршрут на вкладке «Макрос»."),
                  style="CardMuted.TLabel", wraplength=535).grid(row=3, column=0, columnspan=4, sticky="w", pady=4)
        kinds = self.section(quests, tr("Какие задания принимать"))
        kinds.columnconfigure((0, 2), weight=1, uniform="quest_columns")
        for i, (kind, label) in enumerate(desktop_config.QUEST_KINDS.items()):
            # Keep the last two choices together where the combined checkbox was.
            column = 2 if i % 2 or i == len(desktop_config.QUEST_KINDS) - 1 else 0
            self.check(kinds, tr(label), f"quest_{kind}", 1 + i // 2, column)
        self.filter_status = tk.StringVar()
        self.filter_button = ttk.Button(kinds, textvariable=self.filter_status, command=self.edit_quest_filters)
        self.filter_button.grid(row=0, column=2, columnspan=2, sticky="e", pady=(0, 3))
        self.fields["quest_skip"].trace_add("write", self.refresh_quest_filters)
        self.refresh_quest_filters()
        ttk.Label(kinds, text=tr("При автоподборе макрос нажимает Dismiss для невыбранных типов и исключённых названий. "
                                "Уже взятые задания сохраняются. Лимит — три активных задания."),
                  style="CardMuted.TLabel", wraplength=535).grid(
            row=kinds.grid_size()[1], column=0, columnspan=4, sticky="w", pady=(5, 0))

        holds = self.section(biomes, tr("Когда приостановить контроллеры"))
        holds.columnconfigure((0, 2), weight=1, uniform="biome_columns")
        ttk.Label(holds, text=tr("Отметь биомы, в которых макрос должен отложить Biome Randomizer и "
                                 "Strange Controller. Рыбалка и квесты продолжатся."),
                  style="CardMuted.TLabel", wraplength=535).grid(row=1, column=0, columnspan=4, sticky="w", pady=4)
        for i, (name, key) in enumerate(desktop_config.BIOME_HOLDS.items()):
            self.check(holds, name.title(), key, 2 + i // 2, 2 * (i % 2))
        controls = ttk.Frame(holds, style="Card.TFrame")
        controls.grid(row=7, column=0, columnspan=4, sticky="w", pady=6)
        for value, label in ((True, tr("Выбрать все")), (False, tr("Снять все"))):
            ttk.Button(controls, text=label, command=lambda v=value: self.set_holds(v)).pack(side="left", padx=(0, 8))
        ttk.Label(holds, text=tr("Редкие и неизвестные биомы всегда защищены. Когда биом сменится, "
                                 "макрос снова проверит доступные контроллеры."),
                  style="CardMuted.TLabel", wraplength=535).grid(row=8, column=0, columnspan=4, sticky="w", pady=4)

        quick = self.section(presets, tr("Быстрый выбор"))
        self.profile_controls = []
        switches = ttk.Frame(quick, style="Card.TFrame")
        switches.grid(row=1, column=0, columnspan=4, sticky="w", pady=4)
        for label in profiles.PRESETS:
            button = ttk.Button(switches, text=tr(label), width=-1, command=lambda k=label: self.apply_preset(k))
            button.pack(side="left", padx=(0, 5))
            self.profile_controls.append(button)
        ttk.Label(quick, text=tr("Наблюдение не требует игрового ввода. Другие режимы включают Anti-AFK. "
                                "Контроллеры и сбор наград включай отдельно."),
                  style="CardMuted.TLabel", wraplength=535).grid(row=2, column=0, columnspan=4, sticky="w", pady=4)
        personal = self.section(presets, tr("Свои профили"))
        personal.columnconfigure(0, weight=1)
        ttk.Label(personal, text=tr("Выбери профиль из списка или введи новое название."),
                  style="Card.TLabel").grid(row=1, column=0, columnspan=4, sticky="w", pady=(1, 5))
        self.profile_choice = ttk.Combobox(personal, width=17, postcommand=self.refresh_profiles)
        self.profile_choice.grid(row=2, column=0, sticky="ew", padx=(0, 6), pady=4)
        self.profile_controls.append(self.profile_choice)
        for index, (text, action) in enumerate((("Загрузить", "load"), ("Сохранить", "save"), ("Удалить", "delete")), 1):
            button = ttk.Button(personal, text=tr(text), width=-1, command=lambda a=action: self.edit_profile(a))
            button.grid(row=2, column=index, padx=(0, 5))
            self.profile_controls.append(button)
        ttk.Label(personal, text=tr("Профиль хранит игровые настройки. Язык, окружение, прокси и уведомления "
                                    "остаются общими. Чтобы применить выбор, сохрани настройки или запусти макрос."),
                  style="CardMuted.TLabel", wraplength=535).grid(row=3, column=0, columnspan=4, sticky="w", pady=6)

        discord = ttk.Frame(notifications, style="Card.TFrame", padding=(12, 8))
        discord.pack(fill="x", pady=(0, 9))
        discord.columnconfigure(1, weight=1)
        self.check(discord, tr("Отправлять в Discord"), "discord", 0, 0, span=1)
        ttk.Label(discord, text=tr("Ссылка на приватный сервер уходит только в вебхук 1."),
                  style="CardMuted.TLabel", wraplength=355).grid(row=0, column=1, columnspan=2, sticky="w")
        self.test_buttons = {}
        self.test_ids = {}
        for number, key in enumerate(discord_notify.WEBHOOK_FIELDS, 1):
            label = tr("Вебхук 1") if number == 1 else tr("Вебхук 2 (необязательно)")
            ttk.Label(discord, text=label, style="Card.TLabel").grid(
                row=number, column=0, sticky="w", padx=(0, 12), pady=3)
            ttk.Entry(discord, textvariable=self.fields[key], show="•", exportselection=False).grid(
                row=number, column=1, sticky="ew", pady=3)
            button = ttk.Button(discord, width=11, command=lambda n=number: self.test_webhook(n))
            button.grid(row=number, column=2, padx=(8, 0), sticky="ew")
            self.test_buttons[number] = button
            self.fields[key].trace_add("write", lambda *_, n=number: self.reset_test(n))
            self.reset_test(number, initial=True)
        ttk.Label(discord, text=tr("Приватный сервер (по желанию)"), style="Card.TLabel").grid(
            row=3, column=0, sticky="w", padx=(0, 12), pady=3)
        ttk.Entry(discord, textvariable=self.fields["private_server"]).grid(
            row=3, column=1, columnspan=2, sticky="ew", pady=3)
        events = self.section(notifications, tr("События"))
        self.reports_button = ttk.Button(events, text=tr("Игровые события и отчёты"), command=self.edit_activity)
        self.reports_button.grid(row=0, column=1, columnspan=3, sticky="e")
        event_rows = (
            ("notify_biome_start", "notify_biome_end"),
            ("notify_mari", "notify_rin"),
            ("notify_jester", "notify_status"),
            ("notify_br",),
            ("notify_sc",),
            ("notify_crash",),
        )
        for row, keys in enumerate(event_rows, 1):
            for col, key in enumerate(keys):
                label = tr(desktop_config.NOTIFICATION_LABELS[key])
                self.check(events, label, key, row, col * 2, span=4 if len(keys) == 1 else 2)
        ttk.Label(events, text=tr("Обнаружение торговцев проверено только в Nightcap.\n"
                                  "В Sober распознавание открытого чата через OCR экспериментальное."),
                  style="CardMuted.TLabel", justify="left", wraplength=520).grid(
            row=7, column=0, columnspan=4, sticky="w", pady=(3, 0))
        self.check(events, tr("Резерв: распознавать открытый чат (OCR)"), "merchant_chat_ocr", 8, 0, span=4)

        actions = ttk.Frame(shell)
        actions.pack(fill="x", pady=(2, 5), before=settings)
        self.start_button = ttk.Button(actions, text=tr("Запустить"), style="Primary.TButton", command=self.start)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(actions, text=tr("Стоп"), command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=7)
        ttk.Button(actions, text=tr("Сохранить настройки"), command=self.save).pack(side="right")

        def toggle_settings():
            if settings.winfo_manager():
                settings.pack_forget()
                settings_toggle.configure(text=tr("Показать настройки"))
            else:
                settings.pack(fill="x", before=clients)
                settings_toggle.configure(text=tr("Скрыть настройки"))
                root.after_idle(fit_settings)

        settings_toggle = ttk.Button(actions, text=tr("Скрыть настройки"), command=toggle_settings)
        settings_toggle.pack(side="right", padx=(0, 7))
        clients = ttk.Frame(shell)
        clients.pack(fill="x", pady=(1, 5))
        self.sober_button = ttk.Button(clients, text=tr("Открыть Sober"), command=self.open_sober)
        self.sober_button.pack(side="left")
        self.nightcap_button = ttk.Button(clients, text=tr("Открыть Nightcap"), command=self.open_nightcap)
        self.nightcap_button.pack(side="left", padx=7)
        ttk.Button(clients, text=tr("Диагностика"), command=self.show_diagnostics).pack(side="right")
        ttk.Button(clients, text=tr("Статистика"), command=self.show_stats).pack(side="right", padx=(0, 7))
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
        self.background = Background(self, proxy)
        feedback = ttk.Label(shell, textvariable=self.feedback, style="Status.TLabel", wraplength=740)
        feedback.pack(fill="x", pady=(0, 7))
        log_header = ttk.Frame(shell)
        log_header.pack(fill="x")
        ttk.Label(log_header, text=tr("Журнал сеанса")).pack(side="left")
        ttk.Label(log_header, text=f"v{VERSION}", style="Version.TLabel").pack(side="right")
        self.log = ScrolledText(shell, height=2, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                                bd=0, padx=10, pady=7, font=("monospace", 9), state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, pady=(4, 0))

        def fit_settings(_event=None):
            # Keep Start, Stop and the log visible on short displays and at higher DPI.
            if not settings.winfo_manager() or root.winfo_height() <= 1:
                return
            if feedback.winfo_width() > 1:
                feedback.configure(wraplength=feedback.winfo_width())
            room = root.winfo_height() - (shell.winfo_reqheight() - settings.winfo_reqheight())
            required = tabs.winfo_reqheight()
            height = min(required, max(110, room))
            if height < required:
                scrollbar.pack(side="right", fill="y")
            else:
                scrollbar.pack_forget()
                view.yview_moveto(0)
            view.configure(height=height, scrollregion=(0, 0, view.winfo_width(), required))
            view.itemconfigure(page_id, width=view.winfo_width())

        def scroll_settings(event):
            if scrollbar.winfo_ismapped() and str(event.widget).startswith(str(tabs)):
                view.yview_scroll(40 if event.num == 5 else -40, "units")

        def reveal_focus(event):
            widget = event.widget
            if not scrollbar.winfo_ismapped() or not str(widget).startswith(str(tabs) + "."):
                return
            top = widget.winfo_rooty() - view.winfo_rooty()
            bottom = top + widget.winfo_height() - view.winfo_height()
            if top < 0 or bottom > 0:
                view.yview_scroll(top - 3 if top < 0 else bottom + 3, "units")

        def resize_tabs():
            page = tabs.nametowidget(tabs.select())
            tabs.configure(height=page.winfo_reqheight())
            view.yview_moveto(0)
            root.after_idle(fit_settings)

        tabs.bind("<<NotebookTabChanged>>", lambda _event: tabs.after_idle(resize_tabs))
        tabs.bind("<Configure>", fit_settings)
        view.bind("<Configure>", fit_settings)
        shell.bind("<Configure>", fit_settings)
        feedback.bind("<Configure>", fit_settings)
        root.bind("<Button-4>", scroll_settings, add=True)
        root.bind("<Button-5>", scroll_settings, add=True)
        root.bind("<FocusIn>", reveal_focus, add=True)
        root.update_idletasks()
        width = max(actions.winfo_reqwidth(), clients.winfo_reqwidth(), proxy.winfo_reqwidth(),
                    tabs.winfo_reqwidth() + scrollbar.winfo_reqwidth())
        root.minsize(max(640, width + 32), 710)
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

    def set_holds(self, value):
        for key in desktop_config.BIOME_HOLDS.values():
            self.fields[key].set(value)

    def edit_paces(self):
        dialog = tk.Toplevel(self.root)
        dialog.title(tr("Скорость действий"))
        dialog.transient(self.root)
        dialog.resizable(False, False)
        panel = ttk.Frame(dialog, padding=16)
        panel.pack()
        labels = (tr("Экипировка и снятие ауры"), "Memory Match", tr("Проверка квестов"),
                  tr("Рыбалка и маршрут к воде"), tr("Маршрут к Flarg и продажа"), tr("Контроллеры биомов"))
        speeds = (0., *desktop_config.PC_SPEEDS)
        choices = (tr("Общий темп"), *(f"{v:.1f}×" for v in desktop_config.PC_SPEEDS))
        for row, (key, label) in enumerate(zip(desktop_config.PACE_KEYS, labels)):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12))
            menu = ttk.Combobox(panel, values=choices, state="readonly", width=16)
            menu.current(speeds.index(float(self.fields[key].get())))
            menu.bind("<<ComboboxSelected>>", lambda e, field=self.fields[key]: field.set(speeds[e.widget.current()]))
            menu.grid(row=row, column=1, pady=4)
        ttk.Button(panel, text=tr("Готово"), command=dialog.destroy).grid(row=len(labels), column=1, pady=(8, 0))
        dialog.grab_set()

    def refresh_speed(self, *_):
        self.speed_label.set(tr("Темп ПК · {speed}×", speed=f"{self.speed_control.get():.1f}"))

    def refresh_quest_filters(self, *_):
        try:
            skipped = desktop_config.skipped_quests(self.fields["quest_skip"].get())
            self.filter_status.set(tr("Исключения · {n}", n=len(skipped)))
        except ValueError:
            self.filter_status.set(tr("Проверь исключения"))

    def edit_quest_filters(self):
        from quest_filters import QuestFilters

        self.quest_filters = QuestFilters(self.root, self.fields)

    def edit_activity(self):
        from activity_notices import ActivityNotices

        self.activity_dialog = ActivityNotices(self.root, self.fields)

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

    def refresh_profiles(self):
        names = []
        try:
            names = sorted(profiles.read(), key=str.casefold)
        except (OSError, ValueError) as error:
            self.feedback.set(str(error) if isinstance(error, ValueError) else tr("Не удалось прочитать профили."))
        self.profile_choice.configure(values=names)

    def apply_preset(self, label):
        if self.child is not None:
            return
        for key, value in profiles.preset(label).items():
            self.fields[key].set(value)
        self.profile_choice.set("")
        self.feedback.set(tr("Выбран режим «{name}». Проверь настройки перед запуском.", name=tr(label)))

    def edit_profile(self, action):
        if self.child is not None:
            return
        try:
            name = profiles.name_for(self.profile_choice.get())
            if action == "save":
                fields = {k: self.fields[k].get() for k in profiles.KEYS}
                try:
                    profiles.save(name, fields)
                except FileExistsError:
                    if not messagebox.askyesno(tr("Профили"), tr("Заменить профиль «{name}»?", name=name),
                                               parent=self.root, default=messagebox.NO):
                        return
                    profiles.save(name, fields, overwrite=True)
                self.profile_choice.set(name)
                self.feedback.set(tr("Профиль «{name}» сохранён.", name=name))
            else:
                stored = profiles.read()
                if name not in stored:
                    raise ValueError(tr("Выбери сохранённый профиль."))
                if action == "load":
                    for key, value in stored[name].items():
                        self.fields[key].set(value)
                    self.feedback.set(tr("Загружен профиль «{name}». Проверь настройки перед запуском.", name=name))
                elif action == "delete" and messagebox.askyesno(
                        tr("Профили"), tr("Удалить профиль «{name}»?", name=name), parent=self.root, default=messagebox.NO):
                    profiles.delete(name)
                    self.profile_choice.set("")
                    self.feedback.set(tr("Профиль «{name}» удалён.", name=name))
        except (OSError, ValueError) as error:
            self.feedback.set(str(error) if isinstance(error, ValueError) else tr("Не удалось обновить профили."))

    def save(self):
        try:
            settings = {key: field.get() for key, field in self.fields.items()}
            settings["desktop_mode"] = DESKTOP_MODE_IDS[self.desktop_mode.current()]
            settings["language"] = LANGUAGE_IDS[self.language_choice.current()]
            settings["summary_minutes"] = int(settings["summary_minutes"])
            settings["pc_speed"] = self.speed_control.get()
            for key in desktop_config.PACE_KEYS:
                settings[key] = float(settings[key])
            settings.update(profiles.gameplay(settings))
            if settings["discord"]:
                discord_notify.webhook_settings(settings)
            desktop_config.save(settings)
        except (OSError, ValueError) as error:
            self.feedback.set(str(error) if isinstance(error, ValueError) else tr("Не удалось сохранить настройки."))
            return False
        self.feedback.set(tr("Настройки сохранены."))
        return True

    def reset_test(self, number, *, initial=False):
        key = discord_notify.WEBHOOK_FIELDS[number - 1]
        enabled = bool(self.fields[key].get().strip())
        self.test_ids[number] = None
        self.test_buttons[number].configure(text=tr("Проверить"), state="normal" if enabled else "disabled")
        if not initial:
            self.feedback.set("")

    def test_webhook(self, number):
        key = discord_notify.WEBHOOK_FIELDS[number - 1]
        try:
            endpoint = discord_notify.checked_endpoint(number, self.fields[key].get())
        except ValueError as error:
            self.feedback.set(str(error))
            return
        ticket = self.test_ids[number] = object()
        self.test_buttons[number].configure(text=tr("Проверяю…"), state="disabled")
        self.feedback.set(tr("Проверяю вебхук {number} без публикации…", number=number))

        def verify():
            try:
                error = discord_notify.check_webhook(endpoint)
            except Exception:
                error = tr("нет ответа от Discord")
            self.messages.put(("test", (number, ticket, error)))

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

    def show_stats(self):
        from stats_window import StatsWindow

        if self.stats_window and self.stats_window.winfo_exists():
            self.stats_window.deiconify()
            self.stats_window.lift()
            self.stats_window.refresh()
        else:
            self.stats_window = StatsWindow(self.root, self.fields["record_stats"])

    def show_diagnostics(self):
        if self.diagnostic_window and self.diagnostic_window.winfo_exists():
            self.diagnostic_window.lift()
            return
        dialog = self.diagnostic_window = tk.Toplevel(self.root)
        dialog.title(tr("Диагностика"))
        dialog.configure(bg=BG)
        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        self.diagnostic_text = tk.StringVar()
        ttk.Label(frame, textvariable=self.diagnostic_text, style="Card.TLabel", padding=12, wraplength=485,
                  width=58, anchor="nw", justify="left").pack(fill="both", expand=True)
        ttk.Label(frame, text=tr("Проверка использует сохранённое окружение. В отчёт входят только "
                                 "сведения об окне, доступе к вводу и счётчики журналов."),
                  style="Version.TLabel", wraplength=485).pack(anchor="w", pady=10)
        self.diagnostic_refresh = ttk.Button(frame, text=tr("Проверить ещё раз"), command=self.check_diagnostics)
        self.diagnostic_refresh.pack(side="left")

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.diagnostic_text.get())
            self.diagnostic_copy.configure(text=tr("Скопировано"))

        self.diagnostic_copy = ttk.Button(frame, text=tr("Скопировать отчёт"), command=copy)
        self.diagnostic_copy.pack(side="right")
        self.check_diagnostics()

    def check_diagnostics(self):
        dialog = self.diagnostic_window
        if self.background.busy:
            self.diagnostic_text.set(tr("Дождись завершения другого запуска."))
            return
        self.diagnostic_refresh.configure(state="disabled")
        self.diagnostic_copy.configure(state="disabled", text=tr("Скопировать отчёт"))
        env = self.background.environment()
        self.diagnostic_text.set(tr("Проверяю фоновое окно…") if self.background.host else
                                 tr("Переключись в игру в течение 5 секунд. Проверка не нажимает клавиши."))

        def check():
            try:
                result = subprocess.run(
                    launcher_command("diagnostics", "--wait", "5"), env=env,
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    encoding="utf-8", timeout=15, check=True,
                ).stdout.strip()
            except (OSError, UnicodeError, subprocess.SubprocessError):
                result = ""
            self.messages.put(("diagnostics", (dialog, result)))

        Thread(target=check, daemon=True).start()

    def start(self):
        if self.child is not None or self.closing or self.background.busy:
            return
        if self.background.host and not self.background.host.running():
            self.background.tick()
            return
        if not self.save():
            return
        extra = ("--background-window",) if self.background.host else ()
        try:
            self.child = subprocess.Popen(
                launcher_command("run", "--desktop-config", *extra),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                env={**self.background.environment(), "PYTHONUNBUFFERED": "1", "NLMACRO_UI_EVENTS": "1"},
            )
        except (OSError, RuntimeError):
            self.feedback.set(tr("Не удалось запустить NLMacro."))
            return
        for value in (self.caught, self.sold):
            value.set("0")
        self.biome.set("—")
        self.bag = 0
        self.session.run.start()
        self.session.refresh()
        self.last_error = None
        self.status.set(tr("Сеанс запущен"))
        if self.background.host:
            self.feedback.set(tr("Фоновый режим · {client}", client=self.background.client.get()))
        elif any(self.fields[key].get() for key in (
                "fishing", "biome_randomizer", "strange_controller", "anti_afk", "quest_board", "quest_claim",
                "memory_match")):
            self.feedback.set(tr("Переключись на окно Sol’s RNG в течение 30 секунд."))
        else:
            self.feedback.set(tr("Отслеживаю события Sol’s RNG."))
        self.start_button.configure(state="disabled")
        for control in self.profile_controls:
            control.configure(state="disabled")
        self.desktop_mode.configure(state="disabled")
        self.keyboard_choice.configure(state="disabled")
        self.click_choice.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.background.refresh()
        child = self.child
        config = desktop_config.load()
        hooks = ()
        if config["discord"] and config["notify_crash"]:
            try:
                hooks = discord_notify.webhook_settings(config)
            except ValueError:
                pass

        def collect():
            with child.stdout as stream:
                for line in stream:
                    self.messages.put(("log", line.rstrip()))
            code = child.wait()
            fatal = crash_report.fatal_signal(code)
            report = fatal and not self.stop_requested
            self.messages.put(("exit", code))
            if report:
                for hook in hooks:
                    discord_notify.send(hook.endpoint, crash_report.payload(fatal))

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
        self.closing = True
        if self.child is None and not self.background.host and not self.background.busy:
            self.root.destroy()
        elif self.child is not None:
            self.stop()

    def log_line(self, line):
        if line.startswith(live_session.PREFIX):
            self.session.run.read(line)
            if (self.session.run.stage != "waiting"
                    and self.feedback.get() == tr("Переключись на окно Sol’s RNG в течение 30 секунд.")):
                self.feedback.set("")
            self.session.refresh()
            return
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
            self.session.run.biome(base_biome(value))
            self.session.refresh()
        if match := re.search(r"\bcatch n=(\d+)", line):
            self.caught.set(match[1])
            if bag := re.search(r"bag=(\d+)/", line):
                self.bag = int(bag[1])
        if "sell_done " in line:
            self.bag = 0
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
            elif kind == "background":
                self.background.result(*value)
            elif kind == "diagnostics":
                dialog, result = value
                if dialog is not self.diagnostic_window or not dialog.winfo_exists():
                    continue
                self.diagnostic_refresh.configure(state="normal")
                if result.startswith(f"NLMacro v{VERSION} · "):
                    self.diagnostic_text.set(result)
                    self.diagnostic_copy.configure(state="normal")
                else:
                    self.diagnostic_text.set(tr("Не удалось выполнить диагностику. Повтори проверку."))
            elif kind == "test":
                number, ticket, error = value
                if self.test_ids[number] is not ticket:
                    continue
                self.test_ids[number] = None
                self.feedback.set(tr("Вебхук {number} недоступен ({error}).", number=number, error=error)
                                  if error else tr("Вебхук {number} доступен.", number=number))
                self.test_buttons[number].configure(text=tr("Повторить") if error else tr("Доступен"), state="normal")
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
                self.session.run.stop()
                self.session.refresh()
                # Stop can arrive before the runner installs its signal handler.
                stopped = value == 0 or (self.stop_requested and value == -signal.SIGTERM)
                self.stop_requested = False
                self.background.refresh()
                if self.closing:
                    break
                self.status.set(tr("Остановлен") if stopped else tr("Сеанс завершился с ошибкой"))
                self.feedback.set(self.last_error or tr("Последние события доступны в журнале."))
                self.start_button.configure(state="normal")
                for control in self.profile_controls:
                    control.configure(state="normal")
                self.desktop_mode.configure(state="readonly")
                self.keyboard_choice.configure(state="readonly")
                self.click_choice.configure(state="readonly")
                self.stop_button.configure(state="disabled")
        self.background.tick()
        if self.closing and self.child is None and not self.background.host and not self.background.busy:
            self.root.destroy()
            return
        self.session.tick()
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
