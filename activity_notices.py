"""Optional Discord activity reports, configured separately from gameplay profiles."""
import tkinter as tk
from tkinter import ttk

import desktop_config as config
from localization import tr


class ActivityNotices(tk.Toplevel):
    def __init__(self, owner, fields):
        super().__init__(owner)
        self.title(tr("Игровые события и отчёты"))
        self.transient(owner)
        self.bind("<Escape>", lambda _: self.destroy())
        self.fields = fields
        content = ttk.Frame(self, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text=tr("Игровые события и отчёты"), style="Status.TLabel").pack(anchor="w")
        ttk.Label(content, text=tr("При включённом Discord выбранные события получат оба настроенных вебхука. "
                                   "Ссылка на сервер не отправляется. Снимки остаются на диске."),
                  style="Version.TLabel", wraplength=420).pack(anchor="w", pady=(5, 12))
        card = ttk.Frame(content, padding=12, style="Card.TFrame")
        card.pack(fill="x")
        self.choices = {}
        for key, title in config.ACTIVITY_LABELS.items():
            value = tk.BooleanVar(self, fields[key].get())
            self.choices[key] = value
            ttk.Checkbutton(card, text=tr(title), variable=value).pack(anchor="w")
        row = ttk.Frame(card, style="Card.TFrame")
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text=tr("Промежуточный отчёт"), style="Card.TLabel").pack(side="left")
        labels = [tr("Выкл.") if not n else tr("Каждые {n} мин", n=n) for n in config.SUMMARY_MINUTES]
        self.interval = ttk.Combobox(row, state="readonly", values=labels, width=17)
        self.interval.pack(side="right", padx=(14, 0))
        self.interval.current(config.SUMMARY_MINUTES.index(int(fields["summary_minutes"].get())))
        self.choices["notify_summary"].trace_add("write", self.refresh)
        self.refresh()
        ttk.Label(content, text=tr("В отчёте — время работы и счётчики за текущий сеанс. "
                                   "Они работают и без записи статистики на диск. Для FP нужна запись."),
                  style="Version.TLabel", wraplength=420).pack(anchor="w", pady=(12, 0))
        actions = ttk.Frame(content)
        actions.pack(fill="x", pady=(14, 0))
        ttk.Button(actions, text=tr("Применить"), command=self.apply, style="Primary.TButton").pack(side="right")
        ttk.Button(actions, text=tr("Отмена"), command=self.destroy).pack(side="right", padx=8)
        self.resizable(False, False)
        self.grab_set()

    def refresh(self, *_):
        self.interval.configure(state="readonly" if self.choices["notify_summary"].get() else "disabled")

    def apply(self):
        for key, value in self.choices.items():
            self.fields[key].set(value.get())
        self.fields["summary_minutes"].set(config.SUMMARY_MINUTES[self.interval.current()])
        self.destroy()
