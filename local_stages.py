"""Optional per-stage diagnostics. Images stay on disk, never in Discord."""
from datetime import datetime
import json
import os
from queue import Queue, Full
import re
from threading import Thread

import discord_notify as discord

current = None
_SENSITIVE = re.compile(
    r'https?://|roblox(?:-player)?:|webhooks/|privateServerLinkCode|'
    r'(?:linkCode|accessCode|token|password)\s*(?:=|:|%3d)', re.I)


def emit(message):
    monitor = current
    if monitor:
        monitor.event(str(message))


def summary(text):
    # Only forward recognised stage data. Never forward arbitrary logs or OCR.
    if text.startswith(('Discord #', 'Ошибка NLMacro:', 'NLMacro error:')):
        return None
    if _SENSITIVE.search(text):
        return None
    if text.startswith(('WARN ', 'ERROR ')):
        return ' '.join(text.split()[:2])
    if text.startswith('item_use_confirmed'):
        # Only biome notifications apply unknown-biome and per-channel filters.
        # The controller log also contains a raw name from the game.
        action = re.match(r'item_use_confirmed term="(?:biome randomizer|strange controller)"', text)
        return action[0] if action else None
    if text.startswith(('item_', 'sell_', 'aura_', 'cast_', 'walk_to_spot', 'respawn_', 'catch n=')):
        return text.split(' results=')[0][:140]
    if text.startswith(('Квест ·', 'Принимаю квест ·', 'Забираю награду ·', 'Отклоняю квест ·',
                        'Quest ·', 'Accepting quest ·', 'Claiming reward ·', 'Dismissing quest ·')):
        return text.split(' ·')[0]
    if text.startswith(('Этап ·', 'Flarg ·', 'Поклёвка ·', 'Окно результата рыбалки ·',
                        'Stage ·', 'Bite ·', 'Fishing result ·', 'Inventory ·', 'Item search ·',
                        'Инвентарь ·', 'Поиск предмета ·', 'Доска квестов открыта', 'Quest Board opened',
                        'Anti-AFK ·', 'Memory Match ·', 'Иду к ', 'Walking to ', 'Катсцена ·', 'Cutscene ·',
                        'Cast confirmed.', 'Заброс подтверждён', 'Reached the water.',
                        'Маршрут к воде завершён', 'Доска проверена.', 'Занято мест',
                        'Ежедневная награда', 'Daily reward', 'Roblox переподключается',
                        'Roblox is reconnecting', 'Выручка у Flarg', 'Fishing stopped:', 'Рыбалка остановлена:')):
        return text[:200]
    return None


class Monitor:
    def __init__(self, base, notifier, desktop, capture):
        self.dest = base / "stages" / (datetime.now().strftime("%Y%m%d-%H%M%S-") + str(os.getpid()))
        self.notifier = notifier
        self.desktop = desktop
        self.tasks = Queue(128) if capture else None
        if capture:
            self.thread = Thread(target=self.worker, daemon=True, name="Stage captures")
            self.thread.start()

    def event(self, text):
        if not text or text.startswith("Discord #"):
            return
        label = summary(text)
        if label and self.notifier and "notify_stages" in self.notifier.events:
            if not (label.startswith("item_use_confirmed") and
                    ("notify_br" if "biome randomizer" in label else "notify_sc") in self.notifier.events):
                for channel in self.notifier.channels:
                    channel.enqueue(discord.embed_message("NLMacro · Stage", discord.BLUE, label))
        if self.tasks is not None:
            try:
                self.tasks.put_nowait((datetime.now(), "[redacted]" if _SENSITIVE.search(text) else text[:300]))
            except Full:
                print("[Capture] backlog full", flush=True)

    def worker(self):
        desk = None
        while (item := self.tasks.get()) is not None:
            when, text = item
            name = when.strftime("%H-%M-%S-%f.jpg")
            error = None
            try:
                self.dest.mkdir(parents=True, exist_ok=True, mode=0o700)
                if desk is None:
                    # Dedicated capture connection, same backend as game input.
                    # The game is armed after the monitor starts.
                    desk = type(self.desktop)()
                desk._target = self.desktop._target
                w = desk.foreground()
                if not w:
                    raise LookupError()
                from PIL import Image
                frame = desk.grab((w.x, w.y, w.x + w.width, w.y + w.height))
                if desk.foreground() != w or self.desktop._target != desk._target:
                    raise LookupError()
                tmp = self.dest / ".frame.tmp"
                Image.fromarray(frame).save(tmp, "JPEG", quality=90)
                tmp.replace(self.dest / name)
            except Exception as exc:
                name = None
                error = "game_not_focused_or_changed" if type(exc) is LookupError else type(exc).__name__
            try:
                with (self.dest / "events.jsonl").open("a", encoding="utf8") as f:
                    print(json.dumps(dict(time=when.isoformat(), stage=text, image=name, error=error,
                                      backend=type(self.desktop).__name__),
                                     ensure_ascii=False), file=f)
            except OSError as exc:
                print("[Capture] index error", exc.errno, flush=True)
        if desk:
            desk.close()

    def close(self):
        if self.tasks is not None:
            try:
                self.tasks.put(None, timeout=1)
            except Full:
                return
            self.thread.join(4)
