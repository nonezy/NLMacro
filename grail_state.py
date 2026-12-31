"""One rolling Resonance of Elements effect per player, shared with the board."""
import hashlib
import json
import math
import os
from pathlib import Path
import time

from biome_names import OFFERINGS
from desktop_config import write_json
from event_actions import message
from season import SUFFIX


HOUR = 60 * 60
QUESTS = {"Resonance of " + suffix: name for name, (suffix, *_) in OFFERINGS.items() if suffix}


class GrailEffect:
    def __init__(self, notify=None):
        self.notify = notify
        self.path = None
        self._reset()

    def _reset(self):
        self.until = 0.
        self._active = frozenset()
        self.quests = frozenset()

    @property
    def active(self):
        if self._active and time.monotonic() >= self.until:
            self._reset()
        return self._active

    def _publish(self):
        if self.notify:
            self.notify(self._active, self.until)

    def bind(self, session, identity, report):
        """Only restore for this account, or this exact join if the tag is absent."""
        self._reset()
        self.path = None
        if not (session.ready and session.job):
            self._publish()
            return
        tag = session.account_tag
        if not tag:
            if not identity:
                self._publish()
                return
            key = f"join:{identity}:{session.generation}:{session.job}"
            tag = hashlib.sha256(key.encode()).hexdigest()
        folder = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "mmacro-linux"
        self.path = folder / f"grail-{SUFFIX}-{tag}.json"
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            expires = data["expires"]
            if type(expires) not in (int, float) or not math.isfinite(expires):
                raise ValueError
            # The in-game buff pauses through loading and the main menu.
            # Replaying a full log after a restart must not credit a gap twice.
            now = time.time()
            since = data.get("credited_until", expires - HOUR)
            if type(since) not in (int, float) or not math.isfinite(since):
                raise ValueError
            since = max(since, expires - HOUR)
            original = expires
            for start, end in session.pauses:
                if since <= start < expires and start < end <= now:
                    expires += end - start
                    since = end
            remaining = expires - now
            if 0 < remaining <= HOUR:
                if not isinstance(data["biomes"], list) or not isinstance(data["quests"], list):
                    raise ValueError
                names, quests = frozenset(data["biomes"]), frozenset(data["quests"])
                if (not names or not names.issubset(OFFERINGS) or not quests <= names
                        or not quests.issubset(QUESTS.values())):
                    raise ValueError
                self._active, self.quests = names, quests
                self.until = time.monotonic() + remaining
                if expires > original:
                    self._save(report, credited_until=since)
                    report(message("Грааль · время загрузки учтено", "Grail · loading time excluded")
                           + f" · +{expires - original:.1f} " + message("с", "s"))
                report(message("Грааль · сохранённый эффект", "Grail · restored buff")
                       + " · " + ", ".join(sorted(names)))
        except FileNotFoundError:
            pass
        except (OSError, KeyError, TypeError, ValueError, OverflowError):
            report(message("Грааль · не удалось прочитать сохранённый эффект.",
                           "Grail · could not restore the saved buff."))
        self._publish()

    def _save(self, report, *, credited_until=None):
        if not self.path:
            return
        # Convert only the remaining time to a wall-clock deadline. Restoring
        # or viewing the effect must never grant it another hour.
        data = dict(biomes=sorted(self._active), quests=sorted(self.quests),
                    expires=time.time() + self.until - time.monotonic())
        if credited_until is not None:
            data["credited_until"] = credited_until
        try:
            write_json(self.path, data)
        except OSError:
            report(message("Грааль · не удалось сохранить эффект на диск. Учёт действует до остановки макроса.",
                           "Grail · could not save the buff. Tracking it until the macro stops."))

    def confirm(self, biome, report, *, quest=False, at=None):
        """Only a successful new offering refreshes the deadline of the entire set."""
        if at is None:
            at = time.monotonic()
        if at >= self.until:
            self._reset()
        if biome not in OFFERINGS or biome in self._active:
            return False
        self._active |= {biome}
        if quest:
            self.quests |= {biome}
        self.until = at + HOUR
        self._save(report)
        self._publish()
        luck = sum(OFFERINGS[b][2] for b in self._active)
        speed = sum(OFFERINGS[b][3] for b in self._active)
        report(message("Грааль · общий эффект на 60 мин", "Grail · shared 60 min buff")
               + " · " + ", ".join(sorted(self._active)) + f" · Luck +{luck:g}% · Speed +{speed:g}%")
        return True
