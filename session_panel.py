"""Live run details for the desktop launcher."""
import time
import tkinter as tk
from tkinter import ttk

from live_session import Run
from localization import tr


class SessionPanel(ttk.Frame):
    def __init__(self, owner):
        super().__init__(owner)
        self.run = Run()
        self.values = {}
        self.next_refresh = 0
        top = ttk.Frame(self, padding=(12, 9), style="Card.TFrame")
        top.pack(fill="x", pady=(0, 7))
        self.metric(top, "status", "Section.TLabel").pack(side="left")
        self.values["elapsed"] = tk.StringVar(self)
        self.metric(top, "slots", "CardAccent.TLabel").pack(side="right")
        self.card("Расписание", (("board", "Доска квестов"), ("memory", "Memory Match"),
                                ("br", "Biome Randomizer"), ("sc", "Strange Controller"),
                                ("selector", "Biome Selector")))
        self.card("За этот сеанс", (("rate", "Уловов в час"), ("failed", "Срывы"),
                                    ("points", "Выручка у Flarg, FP"), ("claimed", "Собрано наград"),
                                    ("spent", "Расходы, FP"), ("net", "Итог, FP"),
                                    ("accepted", "Принято заданий"), ("memory_pairs", "Найдено пар"),
                                    ("board_count", "Проверки доски"), ("uncertain", "Уловы без подтверждения"),
                                    ("unpriced", "Продаж без данных FP")))
        biomes = ttk.Frame(self, padding=(12, 8), style="Card.TFrame")
        biomes.pack(fill="x")
        self.metric(biomes, "biome", "CardAccent.TLabel").pack(side="right")
        ttk.Label(biomes, text=tr("Время в биоме"), style="Card.TLabel").pack(side="left")
        self.metric(self, "history", "Version.TLabel", wraplength=535, justify="left").pack(anchor="w", pady=6)
        self.refresh()

    def metric(self, owner, key, style, **kwargs):
        self.values[key] = tk.StringVar(self)
        return ttk.Label(owner, textvariable=self.values[key], style=style, **kwargs)

    def card(self, title, rows):
        card = ttk.Frame(self, style="Card.TFrame", padding=(12, 7))
        card.pack(fill="x", pady=(0, 7))
        ttk.Label(card, text=tr(title), style="CardAccent.TLabel").grid(row=0, column=0, columnspan=4,
                                                                    sticky="w", pady=(0, 4))
        for col in (0, 2):
            card.columnconfigure(col, weight=1)
        for i, (key, label) in enumerate(rows):
            row, col = 1 + i // 2, 2 * (i % 2)
            ttk.Label(card, text=tr(label), style="CardMuted.TLabel").grid(
                row=row, column=col, sticky="w", padx=(18 if col else 0, 4), pady=2)
            self.metric(card, key, "Card.TLabel", anchor="e").grid(row=row, column=col + 1, sticky="e")

    def refresh(self):
        run = self.run
        self.next_refresh = time.monotonic() + 1
        data = run.clocks()
        data["board_count"] = str(run.counts["board"])
        data["slots"] = "" if run.slots is None else tr("На доске · {n} из 3", n=run.slots)
        data.update(status=run.status(), history="  ←  ".join(run.history) or tr("Здесь появятся последние биомы."),
                    points=str(run.counts["points"] or "—"), spent=str(run.counts["spent"]),
                    net=str(run.counts["points"] - run.counts["spent"]), memory_pairs=str(run.counts["memory"]))
        active, remaining = run.grail_status()
        if active:
            data["history"] += "\nResonance · " + remaining + " · " + ", ".join(active)
        for key in ("failed", "accepted", "claimed", "uncertain", "unpriced"):
            data[key] = str(run.counts[key])
        for key, value in data.items():
            if self.values[key].get() != value:
                self.values[key].set(value)

    def tick(self):
        if self.run.running and time.monotonic() >= self.next_refresh:
            self.refresh()
