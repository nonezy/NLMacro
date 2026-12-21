"""Edit the Quest Board exclusions without changing the selected categories."""
import tkinter as tk
from tkinter import ttk

import desktop_config as config
from localization import tr


class QuestFilters(tk.Toplevel):
    def __init__(self, owner, fields):
        super().__init__(owner)
        self.title(tr("Исключения для квестов"))
        self.configure(background=owner.cget("background"))
        self.transient(owner)
        self.bind("<Escape>", lambda _: self.destroy())
        self.dest = fields["quest_skip"]
        self.order = tuple(config.QUEST_KINDS)
        content = ttk.Frame(self, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text=tr("Какие задания отклонять"), style="Status.TLabel").pack(anchor="w")
        ttk.Label(content, text=tr("При автоподборе макрос нажимает Dismiss для отмеченных предложений. "
                                  "Исключения не влияют на уже взятые задания и сбор наград."),
                  style="Version.TLabel", wraplength=430).pack(anchor="w", pady=(6, 12))
        self.choices = {}
        self.groups = {}
        try:
            skipped = config.skipped_quests(self.dest.get())
        except ValueError:
            # A damaged filter must never expand acceptance silently.
            skipped = set(config.QUEST_NAMES)
            ttk.Label(content, text=tr("Фильтр повреждён. Проверь все типы перед применением."),
                      style="Version.TLabel", wraplength=430).pack(anchor="w", pady=(0, 10))
        self.kind = ttk.Combobox(content, state="readonly", width=33)
        self.kind.pack(fill="x", pady=(0, 8))
        self.kind.bind("<<ComboboxSelected>>", self.show_kind)
        self.status = tk.StringVar(self)
        group = ttk.Frame(content, style="Card.TFrame", padding=(12, 8))
        group.pack(fill="both", expand=True)
        group.columnconfigure(0, weight=1)
        for key in self.order:
            page = self.groups[key] = ttk.Frame(group, style="Card.TFrame")
            page.grid(row=0, column=0, sticky="nsew")
            for title in config.QUEST_TITLES[key]:
                value = self.choices[title] = tk.BooleanVar(self, value=title in skipped)
                ttk.Checkbutton(page, text=title, variable=value, command=self.refresh).pack(anchor="w")
        ttk.Label(content, textvariable=self.status, style="Version.TLabel").pack(anchor="w", pady=(8, 10))
        actions = ttk.Frame(content)
        actions.pack(fill="x")
        ttk.Button(actions, text=tr("Сбросить все"), command=self.reset).pack(side="left")
        ttk.Button(actions, text=tr("Применить"), command=self.apply, style="Primary.TButton").pack(side="right")
        ttk.Button(actions, text=tr("Отмена"), command=self.destroy).pack(side="right", padx=8)
        active = next((i for i, key in enumerate(self.order) if fields["quest_" + key].get()), 0)
        self.refresh(active)
        self.show_kind()
        self.resizable(False, False)
        self.grab_set()

    def refresh(self, selected=None):
        index = self.kind.current() if selected is None else selected
        counts = {key: sum(self.choices[name].get() for name in titles)
                  for key, titles in config.QUEST_TITLES.items()}
        self.kind.configure(values=tuple(f"{tr(config.QUEST_KINDS[key])}  ·  {counts[key]} / {len(config.QUEST_TITLES[key])}"
                                         for key in self.order))
        self.kind.current(index)
        self.status.set(tr("Всего исключений — {n}", n=sum(counts.values())))

    def show_kind(self, _event=None):
        self.groups[self.order[self.kind.current()]].tkraise()

    def reset(self):
        for value in self.choices.values():
            value.set(False)
        self.refresh()

    def apply(self):
        self.dest.set(", ".join(title for title, value in self.choices.items() if value.get()))
        self.destroy()
