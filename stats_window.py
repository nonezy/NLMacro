"""Read-only session totals and a global recording switch for the next run."""
from datetime import date
import tkinter as tk
from tkinter import ttk

import desktop_config
from localization import tr
import session_stats as stats


class StatsWindow(tk.Toplevel):
    def __init__(self, owner, enabled):
        super().__init__(owner)
        self.title(tr("Статистика"))
        self.configure(background=owner.cget("background"))
        self.recording = enabled
        self.bind("<Escape>", lambda _: self.destroy())
        content = ttk.Frame(self, padding=16)
        content.pack(fill="both", expand=True)
        toolbar = ttk.Frame(content)
        toolbar.pack(fill="x", pady=(0, 12))
        ttk.Label(toolbar, text=tr("Статистика"), style="Status.TLabel").pack(side="left")
        ttk.Button(toolbar, text=tr("Обновить"), command=self.refresh).pack(side="right")
        self.period = ttk.Combobox(toolbar, values=tuple(map(tr, stats.PERIODS.values())),
                                   width=19, state="readonly")
        self.period.current(0)
        self.period.bind("<<ComboboxSelected>>", self.refresh)
        self.period.pack(side="right", padx=8)

        self.dates = ttk.Frame(content)
        self.since = tk.StringVar(value=date.today().isoformat())
        self.until = tk.StringVar(value=self.since.get())
        for label, variable in (("С", self.since), ("по", self.until)):
            ttk.Label(self.dates, text=tr(label)).pack(side="left")
            entry = ttk.Entry(self.dates, width=12, textvariable=variable)
            entry.pack(side="left", padx=8)
            entry.bind("<Return>", self.refresh)
        ttk.Label(self.dates, text=tr("ГГГГ-ММ-ДД · включительно"), style="Version.TLabel").pack(side="right")

        metrics = self.metric_row = ttk.Frame(content)
        metrics.pack(fill="x", pady=(0, 12))
        self.metrics = []
        empty = stats.Summary()
        for col, (title, _) in enumerate(empty.metrics()):
            metrics.columnconfigure(col, weight=1, uniform="metric")
            group = ttk.Frame(metrics, style="Card.TFrame", padding=(12, 9))
            group.grid(row=0, column=col, sticky="nsew", padx=(8 if col else 0, 0))
            value = tk.StringVar(self)
            self.metrics.append(value)
            ttk.Label(group, text=title, style="CardMuted.TLabel").pack(anchor="w")
            ttk.Label(group, textvariable=value, style="Metric.TLabel").pack(anchor="w")

        self.tabs = ttk.Notebook(content)
        self.tabs.pack(fill="both", expand=True)
        totals = ttk.Frame(self.tabs, padding=(12, 8), style="Card.TFrame")
        biomes = ttk.Frame(self.tabs, padding=(12, 8), style="Card.TFrame")
        self.tabs.add(totals, text=tr("Итоги"))
        self.tabs.add(biomes, text=tr("Биомы"))
        totals.columnconfigure((0, 2), weight=1, uniform="label")
        self.details = []
        details = empty.details()
        for i, (title, _) in enumerate(details):
            col, row = divmod(i, (len(details) + 1) // 2)
            totals.rowconfigure(row, weight=1)
            ttk.Label(totals, text=title, style="CardMuted.TLabel").grid(
                row=row, column=2 * col, sticky="w", pady=4, padx=(18 if col else 0, 8))
            value = tk.StringVar(self)
            self.details.append(value)
            ttk.Label(totals, textvariable=value, style="Card.TLabel", width=-8, anchor="e").grid(
                row=row, column=2 * col + 1, sticky="e")
        self.recent = tk.StringVar(self)
        ttk.Label(biomes, text=tr("Последние биомы"), style="CardMuted.TLabel").pack(anchor="w")
        ttk.Label(biomes, textvariable=self.recent, style="Card.TLabel", wraplength=480).pack(
            anchor="w", pady=(4, 9))
        options = ttk.Frame(biomes, style="Card.TFrame")
        options.pack(fill="x", pady=(0, 8))
        self.seen = tk.StringVar()
        ttk.Label(options, textvariable=self.seen, style="CardAccent.TLabel").pack(side="left")
        self.order = ttk.Combobox(options, values=tuple(map(tr, stats.BIOME_ORDERS.values())),
                                  width=20, state="readonly")
        self.order.current(0)
        self.order.bind("<<ComboboxSelected>>", self.show_biomes)
        self.order.pack(side="right")
        style = ttk.Style(self)
        style.configure("Stats.Treeview", background=style.lookup("TFrame", "background"),
                        foreground=style.lookup("Card.TLabel", "foreground"),
                        fieldbackground=style.lookup("TFrame", "background"),
                        font=style.lookup("Card.TLabel", "font"), rowheight=23, borderwidth=0)
        listing = ttk.Frame(biomes, style="Card.TFrame")
        listing.pack(fill="both", expand=True)
        self.table = ttk.Treeview(listing, columns=("name", "count"), show="", height=5,
                                  selectmode="none", style="Stats.Treeview")
        self.table.column("name", width=310)
        self.table.column("count", width=90, stretch=False, anchor="e")
        scroll = ttk.Scrollbar(listing, orient="vertical", command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        self.notice = tk.StringVar(self)
        ttk.Label(content, textvariable=self.notice, style="Version.TLabel", wraplength=500).pack(
            anchor="w", pady=(9, 6))
        settings = ttk.Frame(content, padding=(10, 5), style="Card.TFrame")
        settings.pack(fill="x")
        self.toggle = ttk.Checkbutton(settings, text=tr("Сохранять статистику новых сеансов на этом компьютере"),
                                      variable=self.recording, command=self.set_recording)
        self.toggle.pack(anchor="w")
        self.refresh()
        self.update_idletasks()
        self.minsize(max(550, self.winfo_reqwidth()), self.winfo_reqheight())

    def set_recording(self):
        current = desktop_config.load()
        try:
            desktop_config.save({**current, "record_stats": self.recording.get()})
        except (OSError, ValueError):
            self.recording.set(current["record_stats"])
            self.notice.set(tr("Не удалось сохранить настройки."))
        else:
            self.notice.set(tr("Настройка сохранена и вступит в силу со следующего запуска."))

    def refresh(self, _event=None):
        period = tuple(stats.PERIODS)[self.period.current()]
        dates = {}
        if period == "custom":
            dates = {"since": self.since.get(), "until": self.until.get()}
            if not self.dates.winfo_manager():
                self.dates.pack(fill="x", before=self.metric_row, pady=(0, 12))
        else:
            self.dates.pack_forget()
        try:
            result = stats.summary(period, **dates)
            self.notice.set(tr("Темп ловли учитывает всё время работы, включая походы к доске.")
                            if result.runs else tr("Нет записей за этот период."))
        except stats.READ_ERRORS as exc:
            self.notice.set(str(exc) if isinstance(exc, stats.DateRangeError) else tr("Не удалось прочитать статистику."))
            result = stats.Summary()
        for field, (_, value) in zip((*self.metrics, *self.details), (*result.metrics(), *result.details())):
            field.set(value if result.runs else "—")
        self.recent.set(" ← ".join(result.recent) or "—")
        self.result = result
        self.show_biomes()

    def show_biomes(self, _event=None):
        result = self.result
        self.seen.set(tr("Встречено · {n} из {total}", n=len(result.biomes), total=len(stats.KNOWN_BIOMES))
                      if result.runs else "—")
        self.table.delete(*self.table.get_children())
        order = tuple(stats.BIOME_ORDERS)[self.order.current()]
        for label, count in result.biome_rows(order):
            self.table.insert("", "end", values=(label, count))
        self.table.yview_moveto(0)
