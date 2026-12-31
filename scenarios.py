"""Finite sequences of isolated, time-limited, background-only runs."""
from dataclasses import asdict, replace
import json
import os
import re
import time
import tkinter as tk
from tkinter import messagebox, ttk

import desktop_config as config
import profiles
import recovery
import scenario_steps as recipes
from scenario_steps import Goal, Scenario, Step, text
import season


RESULT = "NLMacro.scenario/1 "


def result_line(status):
    """Report a confirmed action, not an arbitrary message from the game log."""
    if status not in ("done", "skip", "elapsed", "sale_pending", "daily_pending"):
        raise ValueError("Invalid scenario result")
    return f"{RESULT}{status} {time.monotonic_ns()}"


def settings(step):
    # Rebuild from defaults, never from the user's saved permissions and credentials.
    return dict(config.DEFAULTS, **step.profile) | {
        "stop_minutes": step.minutes, "auto_rejoin": False, "discord": False,
        "merchant_chat_ocr": False, "scenario_action": step.action,
        "scenario_condition": "timer" if step.condition == "clock" else step.condition,
        "scenario_target": 0 if step.condition == "clock" else step.target,
    }


def step_config(profile, minutes):
    return settings(Step("Step", minutes, profile).checked())


def worker_config():
    """Revalidate the serialized step in the child, including one-shot exclusivity."""
    raw = json.loads(os.environ["NLMACRO_STEP"])
    if not isinstance(raw, dict):
        raise ValueError("Invalid scenario step")
    daily = raw.pop("daily_rewards", False)
    if type(daily) is not bool or daily and "NLMACRO_PHONE_TARGET" in os.environ:
        raise ValueError("Invalid Daily Rewards permission")
    values = settings(Step("Step", **raw).checked())
    values["daily_rewards"] = daily
    local = config.load()
    for key in ("desktop_mode", "language", "pc_speed", "record_stats", "keyboard_layout",
                "click_engine", "memory_skip", *("pace_" + name for name in config.PACE_ACTIONS)):
        values[key] = local[key]
    return values


class StepPlan(recovery.Recovery):
    def __init__(self, step, stop_ns=None, *, daily_rewards=False):
        self.step = step.checked()
        self.start_ns = time.monotonic_ns()
        super().__init__(settings(self.step))
        self.config["daily_rewards"] = daily_rewards is True
        self.result = None
        self.clock_met = False
        if step.condition == "clock":
            wall_ns = recipes.next_clock(step.target)
            if wall_ns <= self.stop_ns:
                self.clock_met = True
                self.stop_ns = wall_ns
        if stop_ns is not None:
            self.stop_ns = min(self.stop_ns, stop_ns)
        self.deadline = self.stop_ns / 1e9

    def environment(self, env, ticket=None):
        data = asdict(self.step)
        del data["name"]
        data["daily_rewards"] = self.config["daily_rewards"]
        return dict(super().environment(env), NLMACRO_SCENARIO="1", NLMACRO_STEP=json.dumps(data))

    def accept_result(self, line):
        if not line.startswith(RESULT):
            return False
        match = re.fullmatch(r"(done|skip|elapsed|sale_pending|daily_pending) ([0-9]{1,21})", line[len(RESULT):])
        valid = False
        if match and self.result is None:
            status, stamp = match[1], int(match[2])
            if self.start_ns <= stamp <= time.monotonic_ns():
                if status == "elapsed":
                    valid = stamp >= self.stop_ns
                elif status == "sale_pending":
                    valid = self.step.profile["fishing"]
                elif status == "daily_pending":
                    valid = self.config["daily_rewards"]
                elif stamp < self.stop_ns:
                    valid = (self.step.action == "memory" if status == "skip" else
                             self.step.action != "timed" or self.step.condition not in ("timer", "clock"))
        self.result = match[1] if valid else "invalid"
        return True

    def expired(self):
        # The child has its own deadline. Let the runner release input and exit
        # normally. A forced parent-side termination never advances this queue.
        return time.monotonic_ns() >= self.stop_ns + 8_000_000_000


class PhonePlan(StepPlan):
    """Single timed run bound to a locally selected Nightcap process."""
    def __init__(self, step, target):
        if step.action != "timed" or step.condition != "timer":
            raise ValueError("Invalid phone action")
        super().__init__(step)
        self.target = target

    def environment(self, env, ticket=None):
        return dict(super().environment(env), NLMACRO_PHONE_TARGET=json.dumps(asdict(self.target)))


def launch_step(w, plan, caption):
    """Use a temporary gameplay snapshot, leaving the saved desktop profile intact."""
    previous = w.recovery, w.stop_requested, w.last_error
    w.recovery, w.stop_requested, w.last_error = plan, False, None
    try:
        w._launch_worker()
    except (ValueError, RuntimeError, OSError):
        if w.child is None:
            w.recovery, w.stop_requested, w.last_error = previous
        raise
    w.session.run.start()
    w.caught.set("0")
    w.sold.set("0")
    w.bag = w.bag_target = 0
    w.biome.set("—")
    w.session.refresh()
    w.status.set(text("Сценарий запущен", "Scenario running"))
    w.feedback.set(caption)
    w._running_controls()


class Sequence:
    def __init__(self, owner, steps, stop_time="", *, daily_rewards=False):
        self.owner = owner
        self.started = time.monotonic()
        self.host = owner.background.host
        recipe = Scenario(tuple(steps), stop_time, daily_rewards).checked()
        self.daily_rewards = recipe.daily_rewards
        self.steps = recipe.steps
        self.stop_time = recipe.stop_time
        self.stop_ns = None
        self.index = 0
        self.child = None
        self.plan = None
        self.active = False
        self.message = ""
        self.history = []

    def launch(self):
        w = self.owner
        if (w.closing or w.child is not None or w.background.busy or not self.host
                or self.host is not w.background.host or not self.host.running()):
            self.active = False
            raise ValueError(text("Сначала открой игру в фоновом окне NLMacro.",
                                  "Open the game in the NLMacro background window first."))
        if self.stop_time and self.stop_ns is None:
            self.stop_ns = recipes.next_clock(self.stop_time)
        if self.stop_ns is not None and time.monotonic_ns() >= self.stop_ns:
            self.finish_at_clock()
            return
        self.active = True
        try:
            step = self.steps[self.index]
            self.plan = StepPlan(step, self.stop_ns, daily_rewards=self.daily_rewards)
            launch_step(w, self.plan, self.caption())
        except Exception:
            self.active = False
            if w.child is not None and w.recovery is self.plan:
                w.stop()
            raise
        self.child = w.child
        if not self.active:
            # A cancellation during launch precedes publication of self.child.
            self.cancel()

    def caption(self):
        return f"{self.index + 1}/{len(self.steps)} · {self.steps[self.index].name}"

    def finish(self, message):
        self.active = False
        self.message = message
        self.owner.feedback.set(message)

    def finish_at_clock(self):
        self.finish(text("Сценарий остановлен в ", "Scenario stopped at ") + self.stop_time)

    def cancel(self):
        self.active = False
        self.message = text("Очередь остановлена.", "Queue stopped.")
        if self.child is not None and self.owner.child is self.child:
            self.owner.stop()

    def advance(self):
        """Only the Tk thread advances, after processing all events including worker exit."""
        w = self.owner
        if not self.active:
            return
        if (w.closing or self.plan.cancel.is_set() or w.recovery is not self.plan
                or self.host is not w.background.host or not self.host.running()):
            self.cancel()
            return
        if w.child is not None:
            if w.child is not self.child:
                self.cancel()
            return
        # A phone Stop may arrive while launch_step is spawning the next worker.
        # Keep the same queue visible until finish, cancellation or launch failure.
        step = self.steps[self.index]
        now = time.monotonic_ns()
        result = self.plan.result
        if result == "daily_pending":
            self.finish(text("Получение Daily Rewards не подтверждено. Сценарий остановлен.",
                             "Daily Rewards claim not confirmed. Scenario stopped."))
            return
        if self.child.returncode != 0 or w.last_error or result == "invalid":
            reason = w.last_error or text("Сбой этапа. Очередь остановлена.", "Step failed. Queue stopped.")
            self.finish(f"{self.caption()} · {reason}")
            return
        if result is None:
            self.finish(self.caption() + text(" · Досрочная остановка.", " · Stopped early."))
            return
        if self.stop_ns is not None and now >= self.stop_ns:
            self.finish_at_clock()
            if result == "sale_pending":
                self.finish(self.message + text(". Проверь сумку и баланс FP.", ". Check the bag and FP balance."))
            return
        if result == "sale_pending":
            self.finish(text("Продажа у Flarg прервана. Проверь сумку и баланс FP.",
                             "Flarg sale interrupted. Check the bag and FP balance."))
            return
        if w.session.run.stage in ("waiting", "rejoining"):
            self.finish(self.caption() + text(" · Игра не готова.", " · Game not ready."))
            return
        if result == "elapsed":
            if step.action != "timed" or (step.condition != "timer" and not self.plan.clock_met):
                result = "timeout"
            else:
                result = "timer"
        self.history.append(result)
        route = step.on_timeout if result == "timeout" else step.on_success
        if route == "stop":
            if result == "timeout":
                self.finish(self.caption() + text(" · Время вышло без подтверждения. Очередь остановлена.",
                                                  " · Timed out without confirmation. Queue stopped."))
            else:
                self.finish(self.caption() + text(" · Сценарий завершён.", " · Scenario complete."))
            return
        target = recipes.destination(route)
        next_index = target - 1 if target else self.index + 1
        self.history.extend(["bypass"] * (next_index - self.index - 1))
        self.index = next_index
        if self.index == len(self.steps):
            self.finish(text("Сценарий завершён.", "Scenario complete."))
        else:
            self.launch()


def cancel(owner):
    studio = getattr(owner, "scenario_studio", None)
    if studio:
        studio.abort()
    window = getattr(owner, "scenario_dialog", None)
    if window and window.winfo_exists():
        window.abort()


def show(owner):
    if season.STAGE < 6:
        return
    window = getattr(owner, "scenario_dialog", None)
    if not window or not window.winfo_exists():
        window = owner.scenario_dialog = Editor(owner)
    window.deiconify()
    window.lift()


def editor_options():
    """Keep only gameplay fields. Validate each preset when it is added."""
    settings = config.load()
    source = {key: settings[key] for key in profiles.KEYS}
    names = ("Monitor", "Anti-AFK", "Fishing", "Quests", "Memory Match")
    options = [(text(label, en), source | profiles.preset(label))
               for label, en in zip(profiles.PRESETS, names)]
    options.extend(("★ " + name, data) for name, data in profiles.read().items())
    return options


def conditions():
    return {
        "timer": text("По таймеру", "Timer"),
        "clock": text("В заданное время", "Local time"),
        "caught": text("Уловов", "Catches"),
        "sold": text("Продано групп", "Groups sold"),
        "board": text("Проверок доски", "Board checks"),
        "rounds": text("Партий Memory Match", "Memory Match rounds"),
        "biome": text("Биом", "Biome"),
        "merchant": text("Появился торговец", "Merchant arrival"),
    }


def describe(step):
    if step.action != "timed":
        return text("Одна проверка или пропуск", "Once or skip") if step.action == "memory" else text(
            "Одно выполнение", "Once")
    label = conditions()[step.condition]
    return label if step.condition == "timer" else f"{label} · {step.target}"


class Editor(tk.Toplevel):
    def __init__(self, owner):
        super().__init__(owner.root)
        self.owner = owner
        self.steps = []
        self.queue = None
        self.snapshot = None
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.title(text("Сценарии", "Scenarios"))
        frame = ttk.Frame(self, padding=14)
        frame.pack(fill="both", expand=True)
        self.details = tk.StringVar(self)
        self.controls = []
        try:
            self.options = editor_options()
        except (ValueError, OSError):
            self.destroy()
            raise
        self.actions = [("timed", name, profile) for name, profile in self.options]
        source = {key: value for key, value in config.load().items() if key in profiles.KEYS}
        self.actions.extend((kind, recipes.action_name(kind), source) for kind in recipes.ACTIONS)

        def row():
            container = ttk.Frame(frame)
            container.pack(fill="x", pady=4)
            return container

        def button(parent, label, command, side="left"):
            widget = ttk.Button(parent, text=label, command=command)
            widget.pack(side=side, padx=3)
            self.controls.append(widget)
            return widget

        library = row()
        self.name = ttk.Combobox(library, width=23)
        self.name.pack(side="left", fill="x", expand=True, padx=(0, 6))
        button(library, text("Загрузить", "Load"), self.load)
        button(library, text("Сохранить", "Save"), self.save)
        button(library, text("Удалить", "Delete"), self.delete)
        button(library, text("Пример до 08:00", "Example until 08:00"), self.template)
        schedule = row()
        ttk.Label(schedule, text=text("Остановить всё в", "Stop all at")).pack(side="left")
        self.stop_time = ttk.Entry(schedule, width=7)
        self.stop_time.pack(side="left", padx=8)
        ttk.Label(schedule, text=text("ЧЧ:ММ, местное время. Можно оставить пустым.",
                                      "HH:MM local time. Optional.")).pack(side="left")
        self.daily_rewards = tk.BooleanVar(self)
        rewards = ttk.Checkbutton(schedule, variable=self.daily_rewards,
                                  text=text("Забирать Daily Rewards", "Claim Daily Rewards"))
        rewards.pack(side="right")
        self.controls.append(rewards)

        area = ttk.Frame(frame)
        area.pack(fill="both", expand=True, pady=6)
        style = ttk.Style(self)
        panel = style.lookup("Card.TFrame", "background") or "#191f2d"
        text_color = style.lookup("Card.TLabel", "foreground") or "#f1f4ff"
        if style.configure("Card.TFrame"):
            style.configure("Scenario.Treeview", background=panel, fieldbackground=panel,
                            foreground=text_color, rowheight=26, borderwidth=0)
            style.map("Scenario.Treeview", background=[("selected", "#394575")],
                      foreground=[("selected", "#ffffff")])
            style.configure("Scenario.Treeview.Heading", foreground=text_color,
                            background="#2b354b", borderwidth=0, padding=4)
            style.configure("Scenario.TSpinbox", fieldbackground=panel, foreground=text_color,
                            background="#2b354b", arrowcolor=text_color, padding=4)
        self.listing = ttk.Treeview(area, style="Scenario.Treeview", show="headings", selectmode="browse", height=7,
                                    columns=("step", "end", "limit", "success", "timeout"))
        for key, title, size in (("step", text("Этап", "Step"), 220),
                                 ("end", text("Условие", "Condition"), 216),
                                 ("limit", text("Минут", "Minutes"), 75),
                                 ("success", text("При успехе", "On success"), 105),
                                 ("timeout", text("Время вышло", "On timeout"), 125)):
            self.listing.heading(key, text=title)
            self.listing.column(key, width=size, minwidth=size // 2, stretch=key in ("step", "end"))
        scrollbar = ttk.Scrollbar(area, command=self.listing.yview)
        scrollbar.pack(side="right", fill="y")
        self.listing.configure(yscrollcommand=scrollbar.set)
        self.listing.pack(fill="both", expand=True)
        self.listing.bind("<<TreeviewSelect>>", self.select)
        reorder = row()
        button(reorder, text("Выше", "Move up"), lambda: self.move(-1))
        button(reorder, text("Ниже", "Move down"), lambda: self.move(1))
        self.remove = button(reorder, text("Убрать этап", "Remove step"), self.drop)
        button(reorder, text("Очистить", "Clear"), self.clear, "right")

        form = row()
        for col, label in enumerate((text("Действие или профиль", "Action or profile"),
                                     text("Минут, до", "Max min"), text("Условие", "Condition"),
                                     text("Значение", "Value"))):
            ttk.Label(form, text=label).grid(row=0, column=col, sticky="w")
        form.columnconfigure(0, weight=1)
        form.columnconfigure(3, weight=1)
        self.choice = ttk.Combobox(form, state="readonly", width=24, values=[name for _, name, _ in self.actions])
        self.choice.current(0)
        self.choice.bind("<<ComboboxSelected>>", self.change_action)
        self.duration = ttk.Spinbox(form, style="Scenario.TSpinbox", from_=1, to=1440, width=6)
        self.duration.set("30")
        self.condition = ttk.Combobox(form, width=20, state="readonly")
        self.condition.bind("<<ComboboxSelected>>", self.change_target)
        self.target = ttk.Combobox(form, width=12)
        for col, control in enumerate((self.choice, self.duration, self.condition, self.target)):
            control.grid(row=1, column=col, sticky="ew", padx=(0, 6 if col < 3 else 0))

        edit = row()
        self.success = ttk.Combobox(edit, width=9, state="readonly")
        self.timeout = ttk.Combobox(edit, width=9, state="readonly")
        for label, control in ((text("При успехе", "On success"), self.success),
                               (text("Время вышло", "On timeout"), self.timeout)):
            ttk.Label(edit, text=label).pack(side="left")
            control.pack(side="left", padx=(5, 12))
        self.apply = button(edit, text("Заменить этап", "Replace step"), lambda: self.submit(True), "right")
        self.add = button(edit, text("Добавить", "Add"), lambda: self.submit(False), "right")
        self.controls.extend((self.name, self.stop_time, self.duration))
        ttk.Label(frame, style="Status.TLabel", wraplength=690, justify="left", text=text(
            "В разработке · проверь ночной сценарий с Daily Rewards и остановку во время продажи.",
            "In development · check overnight runs with Daily Rewards and stopping during a sale."
        )).pack(fill="x", pady=(8, 0))
        ttk.Label(frame, wraplength=690, justify="left", text=text(
            "Начни в фоновом окне игры. Покупки, расход предметов, Discord и Auto Rejoin отключены. "
            "Ошибка или закрытие этого окна остановит сценарий.",
            "Start in the background game window. Purchases, item use, Discord and Auto Rejoin stay off. "
            "An error or closing this window stops the scenario."
        )).pack(fill="x", pady=(8, 3))
        footer = row()
        self.stop = ttk.Button(footer, text=text("Стоп", "Stop"), command=self.abort)
        self.stop.pack(side="right")
        self.start = button(footer, text("Запустить", "Start"), self.begin, "right")
        ttk.Label(footer, textvariable=self.details, wraplength=485, justify="left").pack(side="left", fill="x")
        self.start.configure(style="Primary.TButton")
        self.refresh_names()
        self.change_action()
        self.update_state()

    def refresh_names(self):
        try:
            self.name.configure(values=tuple(recipes.read()))
        except (ValueError, OSError) as exc:
            self.error(exc)

    def error(self, exc):
        self.details.set(str(exc) if isinstance(exc, ValueError) else text(
            "Не удалось выполнить операцию. Проверь доступ к файлам и фоновому окну.",
            "Operation failed. Check file access and the background window."))

    def recipe(self):
        return Scenario(tuple(self.steps), self.stop_time.get().strip(), self.daily_rewards.get()).checked()

    def save(self):
        try:
            recipe = self.recipe()
            name = self.name.get()
            try:
                name = recipes.save(name, recipe)
            except FileExistsError:
                if not messagebox.askyesno(self.title(), text("Заменить сохранённый сценарий?",
                                                              "Replace the saved scenario?"), parent=self):
                    return
                name = recipes.save(name, recipe, overwrite=True)
            self.name.set(name)
            self.refresh_names()
            self.details.set(text("Сохранено.", "Saved."))
        except (ValueError, OSError) as exc:
            self.error(exc)

    def load(self):
        try:
            recipe = recipes.read().get(self.name.get())
            if not recipe:
                raise ValueError(text("Выбери сохранённый сценарий.", "Select a saved scenario."))
            self.populate(recipe)
        except (ValueError, OSError) as exc:
            self.error(exc)

    def template(self):
        try:
            recipe = recipes.overnight(config.load())
            self.name.set(text("Рыбалка до утра", "Overnight fishing"))
            self.populate(recipe)
            self.details.set(text("В 08:00 остановится любой этап. При полной сумке рыба продаётся раньше.",
                                  "08:00 stops any step. A full bag triggers an earlier sale."))
        except (ValueError, OSError) as exc:
            self.error(exc)

    def populate(self, recipe):
        self.steps = list(recipe.steps)
        self.daily_rewards.set(recipe.daily_rewards)
        self.stop_time.delete(0, tk.END)
        self.stop_time.insert(0, recipe.stop_time)
        self.details.set("")
        self.refresh_steps(0)

    def delete(self):
        try:
            name = self.name.get()
            if name in recipes.read() and messagebox.askyesno(
                    self.title(), text(f"Удалить «{name}»?", f"Delete “{name}”?"), parent=self):
                recipes.delete(name)
                self.name.set("")
                self.refresh_names()
                self.details.set(text("Сценарий удалён. Этапы остались в редакторе.",
                                      "Deleted. The steps remain in the editor."))
        except (ValueError, OSError) as exc:
            self.error(exc)

    def clear(self):
        self.name.set("")
        self.populate(Scenario(()))

    def update_state(self):
        running = bool(self.queue and self.queue.active)
        for control in self.controls:
            control.configure(state="disabled" if running else "normal")
        self.stop.configure(state="normal" if running else "disabled")
        self.choice.configure(state="disabled" if running else "readonly")
        if running:
            for control in (self.condition, self.target, self.success, self.timeout):
                control.configure(state="disabled")
        else:
            self.select()

    def action(self):
        return self.snapshot or self.actions[self.choice.current()]

    def change_action(self, event=None, step=None):
        if not step:
            self.snapshot = None
        action, _, profile = self.action()
        self.keys = recipes.choices(profile) if action == "timed" else ("timer",)
        labels = conditions()
        if action != "timed":
            labels["timer"] = text("После действия", "After action")
        self.condition.configure(values=[labels[k] for k in self.keys],
                                 state="readonly" if action == "timed" else "disabled")
        self.condition.current(self.keys.index(step.condition) if step else 0)
        self.change_target(event, step)

    def change_target(self, event=None, step=None):
        key = self.keys[self.condition.current()]
        values = recipes.NAMED.get(key, ())
        default = values[0] if values else "08:00" if key == "clock" else "1"
        self.target.configure(values=values, state="disabled" if key == "timer" else "readonly" if values else "normal")
        self.target.set("" if key == "timer" else step.target if step else default)
        index = self.selection()
        first = index + 2 if index is not None else len(self.steps) + 1
        self.links = ["next", "stop", *(f"step:{n}" for n in range(first, len(self.steps) + 1))]
        options = [self.link_label(value) for value in self.links]
        for control, value in ((self.success, step.on_success if step else "next"),
                               (self.timeout, step.on_timeout if step else "stop")):
            disabled = control is self.timeout and key == "timer"
            control.configure(values=options, state="disabled" if disabled else "readonly")
            if step or disabled or not event or control.current() < 0:
                control.current(self.links.index(value))

    def selection(self):
        selected = self.listing.selection()
        return int(selected[0]) if selected else None

    def select(self, event=None):
        if self.queue and self.queue.active:
            return
        index = self.selection()
        if index is None:
            self.choice.current(0)
            self.change_action()
            return
        step = self.steps[index]
        # An edited duration must not silently replace a saved profile with today's settings.
        self.snapshot = (step.action, step.name, step.profile)
        self.choice.set(step.name)
        self.duration.set(step.minutes)
        self.change_action(step=step)

    def submit(self, editing):
        key = self.keys[self.condition.current()]
        value = self.target.get().strip()
        if key in recipes.COUNTS:
            value = int(value) if re.fullmatch(r"[0-9]{1,5}", value) else 0
        if self.timeout.current() < 0 or self.success.current() < 0:
            self.details.set(text("Проверь переход между этапами.", "Check the step destination."))
            return
        self.append(self.action(), key, 0 if key == "timer" else value, editing=editing,
                    on_timeout=self.links[self.timeout.current()], on_success=self.links[self.success.current()])

    def append(self, action=None, condition="timer", target=0, on_timeout="stop", editing=False, on_success="next"):
        if not action:
            name, profile = self.options[self.choice.current()]
            action = "timed", name, profile
        kind, name, profile = action
        try:
            step = Step(name, recovery.minutes(self.duration.get()), profile, kind,
                        condition, target, on_timeout, on_success)
            steps = self.steps.copy()
            if editing:
                index = self.selection()
                if index is None:
                    raise ValueError(text("Выбери этап.", "Select a step."))
                steps[index] = step
            else:
                index = len(self.steps)
                steps.append(step)
            self.steps = list(Scenario(tuple(steps)).checked().steps)
            step = self.steps[index]
            if editing:
                self.listing.delete(str(index))
            self.listing.insert("", index, iid=str(index), values=Editor.row(index, step))
            self.focus_row(index)
            self.details.set("")
        except ValueError as exc:
            self.details.set(str(exc))

    @staticmethod
    def link_label(value):
        number = recipes.destination(value)
        if number is not None:
            return text(f"Этап {number}", f"Step {number}")
        return text("Дальше", "Next") if value == "next" else text("Стоп", "Stop")

    @staticmethod
    def row(index, step):
        timeout = "—" if step.condition == "timer" else Editor.link_label(step.on_timeout)
        return (f"{index + 1}. {step.name}", describe(step), step.minutes, Editor.link_label(step.on_success), timeout)

    def focus_row(self, index):
        self.listing.selection_set(str(index))
        self.listing.see(str(index))
        self.select()

    def refresh_steps(self, index):
        self.listing.delete(*self.listing.get_children())
        for i, step in enumerate(self.steps):
            self.listing.insert("", tk.END, iid=str(i), values=self.row(i, step))
        if self.steps:
            self.focus_row(min(index, len(self.steps) - 1))
        else:
            self.select()

    def reorder(self, index, destination=None):
        # Track the original positions even when two steps have identical settings.
        order = list(range(len(self.steps)))
        moved = order.pop(index)
        if destination is not None:
            order.insert(destination, moved)
        numbers = {old + 1: new for new, old in enumerate(order, 1)}
        steps = []
        for old in order:
            step = self.steps[old]
            changes = {}
            for field in ("on_success", "on_timeout"):
                target = recipes.destination(getattr(step, field))
                if target is None:
                    continue
                if numbers.get(target, 0) <= numbers[old + 1]:
                    link = f"{old + 1} → {target}"
                    self.details.set(text(f"Сначала измени переход {link}.",
                                          f"Change the transition {link} first."))
                    return
                changes[field] = f"step:{numbers[target]}"
            steps.append(replace(step, **changes) if changes else step)
        self.steps = steps
        self.details.set("")
        self.refresh_steps(index if destination is None else destination)

    def move(self, delta):
        index = self.selection()
        if index is not None and 0 <= index + delta < len(self.steps):
            self.reorder(index, index + delta)

    def drop(self):
        index = self.selection()
        if index is not None:
            self.reorder(index)

    def begin(self):
        try:
            recipe = self.recipe()
            self.queue = Sequence(self.owner, recipe.steps, recipe.stop_time, daily_rewards=recipe.daily_rewards)
            self.queue.launch()
        except (ValueError, RuntimeError, OSError) as exc:
            self.error(exc)
            return
        self.refresh_steps(0)
        self.update_state()
        self.shown = 0
        self.poll_queue(self.queue)

    def poll_queue(self, queue):
        if self.queue is not queue or not queue.active:
            return
        try:
            queue.advance()
        except (ValueError, RuntimeError, OSError) as exc:
            queue.cancel()
            self.error(exc)
            self.update_state()
            return
        if self.shown < len(queue.history):
            status = {"skip": text("Перезарядка", "Cooldown"), "timeout": text("Время вышло", "Timed out"),
                      "bypass": text("Пропущено по переходу", "Bypassed")}
            for index in range(self.shown, len(queue.history)):
                outcome = status.get(queue.history[index], "✓ " + describe(self.steps[index]))
                self.listing.set(str(index), "end", outcome)
            self.shown = len(queue.history)
        if queue.active:
            if self.selection() != queue.index:
                self.focus_row(queue.index)
            self.details.set(queue.caption())
            self.after(180, self.poll_queue, queue)
        else:
            self.details.set(queue.message)
            self.update_state()

    def abort(self):
        if self.queue and self.queue.active:
            self.queue.cancel()
            self.details.set(self.queue.message)
            self.update_state()

    def close(self):
        self.abort()
        self.destroy()
