"""Tk checks with an isolated profile, no network requests and no game session."""

import os
import subprocess
import time
import tkinter as tk
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from tkinter import ttk
from unittest.mock import patch

import desktop_config as config
import discord_notify as dn
import profiles
import live_session
import session_stats
from desktop_ui import Window
from localization import language, tr
from runtime_paths import VERSION

ONE = "https://discord.com/api/webhooks/1000001/fixture_one"
TWO = "https://discord.com/api/webhooks/2000002/fixture_two"
INVITE = "https://www.roblox.com/games/15532962292?privateServerLinkCode=LOCAL_TEST_FIXTURE"


def widgets(w):
    yield w
    for ch in w.winfo_children():
        yield from widgets(ch)


def tick_until(w, condition):
    limit = time.monotonic() + 2.5
    while not condition():
        w.update()
        if time.monotonic() > limit:
            raise TimeoutError("test GUI did not respond")
        time.sleep(0.005)
    w.update()


def validate(w):
    app = Window(w)
    w.geometry("800x830+10+10")
    tabs = next(a for a in widgets(w) if isinstance(a, ttk.Notebook))
    tabs.select(1)
    w.update()
    w.update_idletasks()
    fields = app.fields
    notes = [c for c in widgets(tabs) if isinstance(c, ttk.Label) and c.cget("style") == "Preview.TLabel"]
    assert any("2496×1664" in c.cget("text") for c in notes)
    assert any("Discord" in c.cget("text") for c in notes)
    assert all(c.cget("text").startswith(tr("В разработке")) for c in notes)
    fields["auto_pop"].set(True)
    saved = next(c for c in notes if "Auto Pop" in c.cget("text"))
    assert saved.grid_info()
    fields["auto_pop"].set(False)
    assert not saved.grid_info()
    bg = app.background
    bg.button.invoke()
    w.update()
    assert bg.dialog.winfo_ismapped() and not bg.private.get()
    assert not hasattr(bg, "pick_client") and bg.pick_size.instate(["readonly"])
    assert bg.action.winfo_ismapped() and bg.dialog.winfo_width() <= 610
    assert INVITE not in bg.message.get()
    with patch("background_ui.GameWindow") as window:
        window.return_value.launch.side_effect = subprocess.TimeoutExpired(["ignored", INVITE], 5)
        bg.action.invoke()
        tick_until(w, lambda: not bg.busy)
        window.return_value.launch.assert_called_once_with("nightcap", "Auto", None)
        assert not bg.host and INVITE not in bg.message.get() and INVITE not in app.feedback.get()
        window.return_value.launch.side_effect = None
        window.return_value.running.return_value = True
        window.return_value.environment = {"DISPLAY": ":123"}
        bg.use_link.invoke()
        bg.pick_size.set("1280x720")
        bg.action.invoke()
        assert app.start_button.instate(["disabled"])
        tick_until(w, lambda: not bg.busy)
        window.return_value.launch.assert_called_with("nightcap", "1280x720", INVITE)
        assert bg.host and bg.environment()["DISPLAY"] == ":123"
        assert all(c.instate(["disabled"]) for c in bg.direct)
        assert bg.use_link.instate(["disabled"]) and app.start_button.instate(["!disabled"])
        bg.action.invoke()
        tick_until(w, lambda: not bg.busy)
        assert not bg.host and all(c.instate(["!disabled"]) for c in bg.direct)
        window.return_value.close.assert_called_once_with()
    bg.dialog.destroy()
    tabs.select(app.session)
    w.update()
    session = app.session
    assert session.winfo_ismapped() and session.values["elapsed"].get() == "00:00:00"
    session.run.start()
    app.feedback.set(tr("Переключись на окно Sol’s RNG в течение 30 секунд."))
    start = time.monotonic()
    for kind, n in (("stage", "board"), ("next-board", start), ("slots", 2), ("next-memory", start+3600),
                    ("uncertain", 1), ("claimed", 1), ("memory", 4), ("caught", 7), ("points", 861)):
        app.log_line(live_session.event(kind, n))
    for name in ("NORMAL", "SNOWY", "RAINY"):
        app.log_line(tr("Биом: ") + name)
    w.update()
    assert session.values["history"].get() == "RAINY  ←  SNOWY  ←  NORMAL"
    assert session.values["slots"].get() == tr("На доске · {n} из 3", n=2)
    assert session.values["board"].get() == tr("Сейчас")
    assert not app.feedback.get()
    app.feedback.set("check feedback")
    app.log_line(live_session.event("stage", "fishing"))
    assert app.feedback.get() == "check feedback"
    app.feedback.set("")
    assert session.values["memory_pairs"].get() == "4"
    assert session.values["uncertain"].get() == "1"
    assert session.values["points"].get() == "861"
    assert live_session.PREFIX not in app.log.get("1.0", "end")
    session.run.stop()
    session.refresh()
    assert session.values["board"].get() == "—"
    session.run.clear()
    session.refresh()
    tabs.select(0)
    w.update()
    assert app.speed_control.get() == 1
    for speed in (*config.PC_SPEEDS, 0.8):
        app.speed_control.set(speed)
        w.update()
        assert app.speed_label.get() == tr("Темп ПК · {speed}×", speed=f"{speed:.1f}"), app.speed_label.get()
        assert app.save() and config.load()["pc_speed"] == speed
    assert not fields["memory_match"].get()
    fields["memory_match"].set(True)
    assert app.save() and config.load()["memory_match"]
    assert fields["sell_on_start"].get() and fields["sell_limit"].get() == "0"
    assert fields["unequip_once"].get()
    assert app.keyboard_choice.get() == "QWERTY"
    app.keyboard_choice.set("QWERTZ")
    fields["unequip_once"].set(False)
    fields["sell_on_start"].set(False)
    for bad in ("-1", "101", "1.5", "invalid"):
        fields["sell_limit"].set(bad)
        assert not app.save() and config.load()["sell_on_start"]
    fields["sell_limit"].set("2")
    assert app.save() and config.load()["sell_limit"] == 2 and not config.load()["sell_on_start"]
    assert not config.load()["unequip_once"]
    assert config.load()["keyboard_layout"] == "QWERTZ"
    tabs.select(2)
    w.update()
    assert not fields["quest_board"].get() and not fields["quest_claim"].get()
    fields["quest_board"].set(True)
    for kind in config.QUEST_KINDS:
        fields["quest_" + kind].set(False)
    assert not app.save() and not config.load()["quest_board"]
    checks = {str(c.cget("text")): c for c in widgets(tabs) if isinstance(c, ttk.Checkbutton) and c.winfo_ismapped()}
    for kind in ("clovers", "jester"):
        check = checks[tr(config.QUEST_KINDS[kind])]
        check.invoke()
        assert app.save() and config.quest_kinds(config.load()) == (kind,)
        check.invoke()
    fields["quest_fishing"].set(True)
    fields["quest_claim"].set(True)
    assert app.save() and config.quest_kinds(config.load()) == ("fishing",)
    assert config.load()["quest_board"] and config.load()["quest_claim"]
    assert app.filter_button.winfo_ismapped() and not fields["quest_skip"].get()
    app.filter_button.invoke()
    dialog = app.quest_filters
    w.update()
    assert dialog.order[dialog.kind.current()] == "fishing"
    buttons = {str(c.cget("text")): c for c in widgets(dialog) if isinstance(c, ttk.Checkbutton)}
    assert set(buttons) == set(config.QUEST_NAMES)
    assert buttons["A symbol of luck"].master == dialog.groups["clovers"]
    assert buttons["Finding a person"].master == dialog.groups["jester"]
    buttons["River Angler"].invoke()
    assert dialog.status.get() == tr("Всего исключений — {n}", n=1)
    dialog.kind.current(dialog.order.index("biome"))
    dialog.kind.event_generate("<<ComboboxSelected>>")
    w.update()
    buttons["Hell Breakthrough"].invoke()
    assert not fields["quest_skip"].get()
    dialog.apply()
    assert app.filter_status.get() == tr("Исключения · {n}", n=2)
    assert app.save() and config.skipped_quests(config.load()["quest_skip"]) == {"Hell Breakthrough", "River Angler"}
    app.filter_button.invoke()
    dialog = app.quest_filters
    dialog.reset()
    assert not any(v.get() for v in dialog.choices.values())
    dialog.destroy()
    assert fields["quest_skip"].get() == config.load()["quest_skip"]
    assert fields["quest_claim"].get() and fields["quest_board"].get()
    tabs.select(3)
    w.update()
    buttons = {str(c.cget("text")): c for c in widgets(w) if isinstance(c, ttk.Button) and c.winfo_ismapped()}
    assert not config.held_biomes(config.load())
    buttons[tr("Выбрать все")].invoke()
    assert app.save() and config.held_biomes(config.load()) == tuple(config.BIOME_HOLDS)
    buttons[tr("Снять все")].invoke()
    fields["hold_sand_storm"].set(True)
    assert app.save() and config.held_biomes(config.load()) == ("SAND STORM",)
    assert config.load()["biome_randomizer"] and config.load()["strange_controller"]
    tabs.select(4)
    w.update()
    before = config.CONFIG.read_bytes()
    buttons = {str(c.cget("text")): c for c in app.profile_controls if isinstance(c, ttk.Button)}
    for button in buttons.values():
        assert button.winfo_ismapped()
        assert button.winfo_rootx() + button.winfo_width() <= w.winfo_rootx() + w.winfo_width()
    app.profile_choice.set("Вечер")
    buttons[tr("Сохранить")].invoke()
    app.refresh_profiles()
    assert tuple(app.profile_choice.cget("values")) == ("Вечер",)
    assert ONE not in profiles.path().read_text() and INVITE not in profiles.path().read_text()
    buttons[tr("Наблюдение")].invoke()
    assert not any(fields[k].get() for k in profiles.SWITCHES)
    buttons[tr("Квесты")].invoke()
    assert fields["quest_board"].get() and not fields["quest_claim"].get()
    fields["hold_sand_storm"].set(False)
    app.speed_control.set(1.4)
    fields["quest_skip"].set("")
    fields["sell_limit"].set("33")
    app.profile_choice.set("Вечер")
    with patch("desktop_ui.messagebox.askyesno", return_value=False) as confirm:
        buttons[tr("Сохранить")].invoke()
        buttons[tr("Удалить")].invoke()
        assert confirm.call_count == 2
    fields["proxy_port"].set("9988")
    buttons[tr("Загрузить")].invoke()
    assert fields["hold_sand_storm"].get() and fields["sell_limit"].get() == "2"
    assert fields["quest_claim"].get() and fields["memory_match"].get()
    assert app.speed_control.get() == 1.4
    assert config.skipped_quests(fields["quest_skip"].get()) == {"Hell Breakthrough", "River Angler"}
    assert fields["proxy_port"].get() == "9988" and fields["webhook_url"].get() == ONE
    assert config.CONFIG.read_bytes() == before and not app.child
    with patch("desktop_ui.messagebox.askyesno", return_value=True):
        fields["sell_limit"].set("4")
        buttons[tr("Сохранить")].invoke()
        assert profiles.read()["Вечер"]["sell_limit"] == 4
        buttons[tr("Удалить")].invoke()
        assert not profiles.read()
    tabs.select(1)
    w.update()
    assert app.reports_button.winfo_ismapped()
    view = tabs.master
    w.geometry("640x710")
    w.update()
    assert app.log.winfo_ismapped() and view.yview()[1] < 1
    last = next(c for c in widgets(tabs) if isinstance(c, ttk.Checkbutton)
                and str(c.cget("variable")) == str(fields["merchant_chat_ocr"]))
    last.focus_force()
    w.update()
    assert last.winfo_rooty() + last.winfo_height() <= view.winfo_rooty() + view.winfo_height()
    assert view.yview()[0] > 0
    tabs.select(0)
    w.update()
    assert view.yview()[0] == 0
    w.geometry("800x830")
    tabs.select(1)
    w.update()
    assert not any(fields[k].get() for k in config.ACTIVITY_LABELS)
    app.reports_button.invoke()
    dialog = app.activity_dialog
    w.update()
    assert dialog.interval.instate(["disabled"])
    dialog.choices["notify_summary"].set(True)
    assert dialog.interval.instate(["readonly", "!disabled"])
    dialog.interval.current(1)
    dialog.destroy()
    assert not fields["notify_summary"].get() and fields["summary_minutes"].get() == "0"
    app.reports_button.invoke()
    dialog = app.activity_dialog
    for choice in dialog.choices.values():
        choice.set(True)
    dialog.interval.current(2)
    dialog.apply()
    assert app.save() and config.load()["summary_minutes"] == 30
    assert all(config.load()[k] for k in config.ACTIVITY_LABELS)
    app.reports_button.invoke()
    dialog = app.activity_dialog
    assert dialog.interval.current() == 2 and dialog.choices["notify_quests"].get()
    dialog.choices["notify_summary"].set(False)
    assert dialog.interval.instate(["disabled"])
    dialog.apply()
    assert app.save() and not config.load()["notify_summary"]
    entries = {str(c.cget("textvariable")): c for c in widgets(w) if isinstance(c, ttk.Entry)}
    for key in dn.WEBHOOK_FIELDS:
        entry = entries[str(fields[key])]
        assert str(entry.cget("show")) == "•" and not bool(int(entry.cget("exportselection")))
        assert entry.winfo_width() > 160 and entry.winfo_ismapped()
        assert entry.winfo_rootx() >= w.winfo_rootx()
    for c in app.test_buttons.values():
        assert c.winfo_ismapped()
        assert c.winfo_rootx() + c.winfo_width() <= w.winfo_rootx() + w.winfo_width()
    assert app.test_buttons[1].instate(["!disabled"])
    assert app.test_buttons[2].instate(["disabled"])
    assert "webhook_2_share_server" not in fields
    assert app.save()
    assert config.load()["webhook_url"] == ONE
    fields["webhook_url_2"].set(ONE)
    assert not app.save()
    assert config.load()["webhook_url_2"] == ""
    fields["webhook_url_2"].set("https://example.invalid/fixture_two")
    assert not app.save() and "2" in app.feedback.get()
    assert "fixture_two" not in app.feedback.get()
    fields["webhook_url_2"].set(TWO)
    assert app.test_buttons[2].instate(["!disabled"])
    assert app.save()
    assert config.load()["webhook_url_2"] == TWO
    assert [h.private_server for h in dn.webhook_settings(config.load())] == [INVITE, ""]
    assert config.load()["webhook_url"] == ONE and config.load()["private_server"] == INVITE
    called = []

    def verify(url):
        called.append(url)
        return "HTTP 404" if "fixture_two" in url else None

    with patch.object(dn, "check_webhook", verify):
        for button in app.test_buttons.values():
            button.invoke()
        tick_until(w, lambda: all(x.instate(["!disabled"]) for x in app.test_buttons.values()))
    assert set(called) == {dn.webhook_endpoint(ONE), dn.webhook_endpoint(TWO)}
    assert str(app.test_buttons[1].cget("text")) == tr("Доступен")
    assert str(app.test_buttons[2].cget("text")) == tr("Повторить")
    ready, finish = Event(), Event()

    def delayed(url):
        ready.set()
        finish.wait(2)

    with patch.object(dn, "check_webhook", delayed):
        app.test_buttons[2].invoke()
        assert ready.wait(1)
        fields["webhook_url_2"].set(TWO + "changed")
        finish.set()
        tick_until(w, lambda: not app.messages.empty() or not app.test_buttons[2].instate(["disabled"]))
        time.sleep(0.05)
        app.poll()
        assert str(app.test_buttons[2].cget("text")) == tr("Проверить")
    fields["webhook_url_2"].set("")
    assert app.test_buttons[2].instate(["disabled"])
    assert app.save() and len(dn.webhook_settings(config.load())) == 1
    expected = f"NLMacro v{VERSION} · XWayland\nNightcap Player · 9\nBiome RPC 2 · Join 1 · Merchant 0"
    results = [subprocess.CompletedProcess([], 0, stdout=expected),
               subprocess.TimeoutExpired(["diagnostics"], 15, stderr=INVITE),
               subprocess.CompletedProcess([], 0, stdout=ONE)]
    with patch.object(subprocess, "run", side_effect=results) as run:
        button = next(c for c in widgets(w) if isinstance(c, ttk.Button) and c.cget("text") == tr("Диагностика"))
        assert button.winfo_ismapped()
        button.invoke()
        assert app.diagnostic_copy.instate(["disabled"])
        tick_until(w, lambda: app.diagnostic_copy.instate(["!disabled"]))
        assert app.diagnostic_text.get() == expected
        assert run.call_args.args[0][-3:] == ["diagnostics", "--wait", "5"]
        assert run.call_args.kwargs["stderr"] == subprocess.DEVNULL
        with patch.object(w, "clipboard_clear"), patch.object(w, "clipboard_append") as copy:
            app.diagnostic_copy.invoke()
            copy.assert_called_once_with(expected)
        for _ in range(2):
            app.diagnostic_refresh.invoke()
            tick_until(w, lambda: app.diagnostic_refresh.instate(["!disabled"]))
            assert app.diagnostic_copy.instate(["disabled"])
            assert app.diagnostic_text.get() == tr("Не удалось выполнить диагностику. Повтори проверку.")
        app.diagnostic_window.destroy()
    stats_btn = next(c for c in widgets(w) if isinstance(c, ttk.Button) and c.cget("text") == tr("Статистика"))
    assert stats_btn.winfo_ismapped()
    stats_btn.invoke()
    stats = app.stats_window
    assert stats.notice.get() == tr("Нет записей за этот период.")
    assert fields["record_stats"].get() and not session_stats.path().exists()
    before = config.load()
    fields["sell_limit"].set("5")
    stats.toggle.invoke()
    assert not fields["record_stats"].get() and config.load() == dict(before, record_stats=False)
    with patch.object(config, "save", side_effect=OSError):
        stats.toggle.invoke()
        assert not fields["record_stats"].get() and not config.load()["record_stats"]
    stats.toggle.invoke()
    assert config.load() == before
    rec = session_stats.Recorder(session_stats.path(), print)
    rec.record("caught", 7)
    rec.record("points", 125497)
    rec.record("biome", 1, "WINDY")
    rec.close()
    stats_btn.invoke()
    assert app.stats_window is stats and stats.metrics[1].get() == "7"
    assert "125497" in [value.get() for value in stats.details]
    stats.tabs.select(1)
    for i in range(len(session_stats.PERIODS)):
        stats.period.current(i)
        stats.period.event_generate("<<ComboboxSelected>>")
        w.update()
        assert stats.recent.get() == "WINDY" and len(stats.table.get_children()) == 1
    assert stats.dates.winfo_ismapped()
    stats.order.current(2)
    stats.order.event_generate("<<ComboboxSelected>>")
    w.update()
    missing = {stats.table.item(key, "values")[0] for key in stats.table.get_children()}
    assert missing == session_stats.KNOWN_BIOMES - {"WINDY"}
    stats.order.current(1)
    stats.order.event_generate("<<ComboboxSelected>>")
    w.update()
    assert len(stats.table.get_children()) == 1
    stats.since.set("2026-02-31")
    stats.refresh()
    assert stats.notice.get() == tr("Укажи обе даты в формате ГГГГ-ММ-ДД.")
    assert stats.metrics[1].get() == "—" and not stats.table.get_children()
    stats.period.current(0)
    stats.refresh()
    w.update()
    assert not stats.dates.winfo_ismapped() and stats.metrics[1].get() == "7"
    with patch.object(session_stats, "summary", side_effect=OSError):
        stats.refresh()
        assert stats.metrics[1].get() == "—" and not stats.table.get_children()
        assert stats.notice.get() == tr("Не удалось прочитать статистику.")
    stats.destroy()
    print(
        "Verified UI",
        language(),
        "Tk",
        tk.TkVersion,
        "both buttons, reset, no secrets, form save, window width",
        w.winfo_width(),
        "log height",
        app.log.winfo_height(),
    )


with (TemporaryDirectory() as temp, patch.object(config, "CONFIG", Path(temp) / "desktop.json"),
      patch.dict(os.environ, XDG_STATE_HOME=temp)):
    cfg = dict(config.DEFAULTS, webhook_url=ONE, private_server=INVITE, discord=True)
    del cfg["webhook_url_2"]
    config.save(cfg)
    root = tk.Tk(className="NlmUiTest")
    root.withdraw()
    root.tk.call("tk", "scaling", 4 / 3)
    if os.environ.get("NLM_HEADLESS_CHECK") == "1":
        # Keep the test window outside of the visible desktop.
        root.overrideredirect(True)
        root.tk.call("wm", "attributes", ".", "-alpha", 0)
    root.deiconify()
    try:
        with patch.object(dn, "build_opener", side_effect=AssertionError("unexpected network")):
            validate(root)
    finally:
        root.destroy()
