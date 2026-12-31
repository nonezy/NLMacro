"""Read-only session comparison and private CSV export for the desktop controller."""
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, ttk

from live_session import duration
from localization import language, tr
from session_history import Session, compare, export_csv, export_profiles, export_timeline, history
import session_stats as stats


def text(ru, en):
    return en if language() == "en" else ru


def show(w):
    view = getattr(w, "analytics_window", None)
    if view is None or not view.winfo_exists():
        view = w.analytics_window = HistoryWindow(w.root)
    view.deiconify()
    view.lift()
    view.refresh()


def formatted(rate):
    return "—" if rate is None else f"{rate:.1f}"


def number(value):
    return "—" if value is None else str(value)


class HistoryWindow(tk.Toplevel):
    def __init__(self, owner):
        super().__init__(owner)
        self.withdraw()
        self.title("NLMacro · " + text("История сеансов", "Session history"))
        self.bind("<Escape>", lambda _: self.destroy())
        self.minsize(720, 470)
        self.rows = []
        self.selected = None
        pane = ttk.Frame(self, padding=14)
        pane.pack(fill="both", expand=True)
        toolbar = ttk.Frame(pane)
        toolbar.pack(fill="x")
        ttk.Label(toolbar, style="Status.TLabel",
                  text=text("Последние 10 сеансов", "Last 10 sessions")).pack(side="left")
        self.metric = ttk.Combobox(toolbar, state="readonly", width=20, values=(
            tr("Уловов в час"), text("Выручка FP/ч", "Gross FP/h"), text("Итог FP/ч", "Net FP/h")))
        self.metric.current(0)
        self.metric.bind("<<ComboboxSelected>>", self.plot)
        self.metric.pack(side="left", padx=12)
        self.export = ttk.Button(toolbar, text=text("Экспорт CSV", "Export CSV"), command=self.save)
        self.export.pack(side="right")
        ttk.Button(toolbar, text=tr("Обновить"), command=self.refresh).pack(side="right", padx=8)
        style = ttk.Style(self)
        self.chart = tk.Canvas(pane, height=126, highlightthickness=0,
                               bg=style.lookup("Card.TFrame", "background") or "#191f2d")
        self.chart.pack(fill="x", pady=10)
        self.chart.bind("<Configure>", self.plot)
        style.configure("History.Treeview", background="#191f2d", fieldbackground="#191f2d",
                        foreground="#f1f4ff", rowheight=25, borderwidth=0)
        style.map("History.Treeview", background=[("selected", "#394575")],
                  foreground=[("selected", "#ffffff")])
        style.configure("History.Treeview.Heading", foreground="#f1f4ff", background="#2b354b",
                        borderwidth=0, padding=4)
        self.tabs = ttk.Notebook(pane)
        self.tabs.pack(fill="both", expand=True)
        metrics = ((tr("Время работы"), 105), (tr("Уловы"), 62), (text("Уловов/ч", "Catches/h"), 90),
                   (text("Доход FP", "Gross FP"), 89), (text("Расход FP", "Spent FP"), 90),
                   (text("Итог FP", "Net FP"), 89), (text("Итог/ч", "Net/h"), 75),
                   (text("Без FP", "Unpriced"), 76), (text("Ауры", "Auras"), 56))
        self.table = self.page(text("Сеансы", "Sessions"), ((text("Начало", "Start"), 152), *metrics))
        self.table.bind("<<TreeviewSelect>>", self.describe)
        self.events = self.page(text("Биомы и ауры сеанса", "Session biomes and auras"), (
            (text("Время", "Time"), 180), (text("Событие", "Event"), 120), (text("Название", "Name"), 255),
            (text("Длительность", "Duration"), 150), (text("Редкость", "Odds"), 132)))
        self.profiles = self.page(text("Сравнение профилей", "Compare profiles"), (
            (text("Профиль", "Profile"), 176), (text("Сеансы", "Runs"), 69), *metrics))
        self.tabs.bind("<<NotebookTabChanged>>", self.describe)
        self.details = ttk.Label(pane, wraplength=800, justify="left")
        self.details.pack(anchor="w", pady=8)
        self.notice = ttk.Label(pane, style="Version.TLabel", wraplength=800)
        self.notice.pack(anchor="w")

    def page(self, name, columns):
        grid = ttk.Frame(self.tabs)
        self.tabs.add(grid, text=name)
        table = ttk.Treeview(grid, show="headings", columns=tuple(range(len(columns))), height=8,
                             selectmode="browse", style="History.Treeview")
        for i, (label, width) in enumerate(columns):
            table.heading(i, text=label)
            table.column(i, width=width, minwidth=width, anchor="center")
        grid.rowconfigure(0, weight=1)
        grid.columnconfigure(0, weight=1)
        h = ttk.Scrollbar(grid, command=table.xview, orient="horizontal")
        v = ttk.Scrollbar(grid, command=table.yview)
        h.grid(row=1, column=0, sticky="ew")
        v.grid(row=0, column=1, sticky="ns")
        table.configure(xscrollcommand=h.set, yscrollcommand=v.set)
        table.grid(row=0, column=0, sticky="nsew")
        return table

    @staticmethod
    def metrics(row):
        return (duration(row.seconds), row.counts["caught"], formatted(row.hourly("caught")),
                row.counts["points"] or "—", number(row.spent), number(row.net), formatted(row.hourly("net")),
                row.counts["unpriced"], row.counts["aura"] if row.profile else "—")

    def refresh(self):
        for table in (self.table, self.profiles, self.events):
            table.delete(*table.get_children())
        try:
            self.rows = history()
        except stats.READ_ERRORS:
            self.rows = []
            note = text("Не удалось прочитать статистику.", "Could not read statistics.")
        else:
            note = (text("Темп с первой минуты. Итог учитывает только подтверждённые суммы FP. "
                         "CSV сохраняет открытую вкладку.",
                         "Rates appear after one minute. Net FP includes only confirmed amounts. "
                         "CSV exports the active tab.")
                    if self.rows else text("Сохранённых сеансов пока нет.", "No sessions recorded yet."))
        self.notice.configure(text=note)
        self.selected = None
        for i, row in enumerate(self.rows):
            self.table.insert("", "end", iid=str(i), values=(
                row.started.strftime("%Y-%m-%d %H:%M"), *self.metrics(row)))
        for row in compare(self.rows):
            self.profiles.insert("", "end", values=(row.profile, row.runs, *self.metrics(row)))
        if self.rows:
            self.table.selection_set("0")
        self.describe()
        self.plot()

    def describe(self, _event=None):
        selected = self.table.selection()
        tab = self.tabs.index("current")
        session = self.rows[int(selected[0])] if selected else None
        if session is not self.selected:
            self.events.delete(*self.events.get_children())
            self.selected = session
            if session:
                for event in session.timeline:
                    biome = event.kind == "biome"
                    self.events.insert("", "end", values=(event.at.strftime("%Y-%m-%d %H:%M:%S"),
                        text("Биом", "Biome") if biome else text("Экипировка", "Equipped"), event.label,
                        duration(event.value) if biome else "—", "—" if biome else f"1 / {event.value:,}"))
        available = (self.table, self.events, self.profiles)[tab].get_children()
        self.export.configure(state="normal" if available else "disabled")
        if tab == 2:
            message = text("Профили сгруппированы по режиму и настройкам игры. Личные названия скрыты. "
                           "Сеансы без сведений о профиле исключены.",
                           "Runs are grouped by mode and gameplay settings. Personal names stay private. "
                           "Runs without profile data are excluded.")
        elif not session:
            message = ""
        elif tab == 1:
            message = session.started.strftime("%Y-%m-%d %H:%M") + " · " + text(
                "Указано время наблюдения за биомом. Учитываются смены экипировки от порога редкости, "
                "кроме автоматического возврата.",
                "Durations reflect observed biome time. Equipment changes at the rarity threshold or above "
                "exclude automatic restores.")
        else:
            merchants = " · ".join(f"{key} ×{n}" for key, n in session.merchants.most_common()) or "—"
            biomes = " · ".join(f"{key} ×{n} ({duration(session.biome_seconds[key])})"
                               for key, n in session.biomes.most_common()) or "—"
            message = (text("Профиль", "Profile") + "  " + (session.profile or "—") + "    " +
                       text("Торговцы", "Merchants") + "  " + merchants + "    " +
                       text("Выручка FP/ч", "Gross FP/h") + "  " + formatted(session.hourly("points")) +
                       "\n" + tr("Биомы") + "  " + biomes)
        self.details.configure(text=message)

    def plot(self, _event=None):
        self.chart.delete("all")
        rows = self.rows[:10][::-1]
        if not rows:
            return
        width = self.chart.winfo_width() / len(rows)
        rates = [row.hourly(("caught", "points", "net")[self.metric.current()]) for row in rows]
        low, high = min([0, *(n or 0 for n in rates)]), max([0, *(n or 0 for n in rates)])
        scale = 66 / (high - low or 1)
        zero = 18 + high * scale if high != low else 84
        self.chart.create_line(0, zero, self.chart.winfo_width(), zero, fill="#49546b")
        for i, (row, value) in enumerate(zip(rows, rates)):
            x = (i + .5) * width
            end = zero - (value or 0) * scale
            if value:
                color = "#a9aaff" if value > 0 else "#f0ac86"
                self.chart.create_rectangle(x - 18, zero, x + 18, end, fill=color, outline="")
            self.chart.create_text(x, end - 10 if (value or 0) >= 0 else end + 10,
                                   text=formatted(value), fill="#f1f4ff")
            self.chart.create_text(x, 112, text=row.started.strftime("%d.%m %H:%M"),
                                   font=("DejaVu Sans", 8), fill="#aebad2")

    def save(self):
        tab = self.tabs.index("current")
        name = ("sessions", "events", "profiles")[tab]
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv",
                    initialfile=datetime.now().strftime(f"NLMacro-{name}-%Y%m%d-%H%M%S.csv"),
                    filetypes=[("CSV", "*.csv")], confirmoverwrite=False)
        if not path:
            return
        try:
            if tab == 1:
                export_timeline(path, self.selected)
            elif tab == 2:
                export_profiles(path, self.rows)
            else:
                export_csv(path, self.rows)
        except FileExistsError:
            note = text("Выбери новое имя файла.", "Choose a new file name.")
        except OSError:
            note = text("Не удалось записать CSV.", "Could not save CSV.")
        else:
            note = text("Сохранено", "Saved") + " · " + str(path)
        self.notice.configure(text=note)
