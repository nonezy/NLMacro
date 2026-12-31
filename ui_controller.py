"""Adapt Stable's lifecycle and telemetry to the local desktop view."""
import json
import os
import sys
import tkinter as tk
from queue import Queue, Empty
from threading import Thread

import desktop_config as cfg
import desktop_ui as ui
from event_actions import HEAVENLY_BATCH, LUCKY_FP
from calibration_ui import CalibrationSession
from plan_catalog import catalog
import localization
import profiles
import performance_mode
import session_stats as stats
import season
import memory_rewards
import time
from live_session import duration


def session_running(window):
    """Keep Stop available between a worker exit and the next scenario tick."""
    studio = getattr(window, "scenario_studio", None)
    return window.child is not None or (studio is not None and studio.active)


class LogSnapshot:
    """Only copy the Tk text buffer if a new log entry was appended."""
    def __init__(self):
        self.revision = None

    def read(self, window):
        revision = getattr(window, "log_revision", 0)
        if revision != self.revision:
            self.lines = window.log.get("end-102lines linestart", "end-1c").splitlines()[-100:][::-1]
            self.revision = revision
        return self.lines

    def unchanged(self, window, previous):
        """Lifecycle transitions and controller messages must always reach the view."""
        return (not window.stop_requested and previous["running"] == session_running(window)
                and previous["status"] == window.session.run.status()
                and previous["busy"] == window.background.busy
                and previous["background"] == bool(window.background.host)
                and previous["feedback"] == window.feedback.get()
                and self.revision == getattr(window, "log_revision", 0))


def statistics(request):
    """Keep local database errors out of the desktop control channel."""
    try:
        period = request["period"]
        dates = {k: request.get(k) for k in ("since", "until")} if period == "custom" else {}
        result = stats.summary(period, **dates)
        gross, spent = result.counts["points"], result.counts["spent"]
        return dict(metrics=[v for _, v in result.metrics()], recent=result.recent,
                    fp=[gross, spent, gross - spent, result.counts["unpriced"]],
                    rows=result.biome_rows(request["order"]), runs=result.runs)
    except stats.DateRangeError as error:
        return dict(error=str(error))
    except (KeyError, *stats.READ_ERRORS):
        return dict(error=localization.tr("Не удалось прочитать статистику."))


def main():
    wire = sys.stdout
    sys.stdout = sys.stderr
    if season.STAGE >= 6:
        import remote_control
        open_status = remote_control.prepare()
    try:
        root = tk.Tk(className="NLMacroController")
    except tk.TclError as exc:
        if "display" in str(exc).casefold():
            raise SystemExit(78) from None
        raise
    root.withdraw()
    w = ui.Window(root)
    last_phone = None
    if season.STAGE >= 6:
        remote_control.initialize_dashboard(w)
    if season.STAGE >= 6 and open_status:
        root.after(350, remote_control.open_status, w)
    requests = Queue()
    results = Queue()
    stats_requests = Queue()
    stats_results = Queue()
    latest_stats = None
    update_version = None
    updating = False

    def update_worker(action, version):
        import beta_updates
        try:
            if action == "release-check":
                msg, version = beta_updates.check()
            elif action == "release-install" and version:
                msg, version = beta_updates.install(version), None
            elif action == "release-rollback":
                msg, version = beta_updates.rollback(), None
            else:
                raise ValueError
        except Exception:
            msg, version = ("Не удалось проверить или установить выпуск. / Release check or installation failed.", None)
        results.put(dict(busy=False, message=msg, version=version, rollback=beta_updates.rollback_available()))

    previous = previous_clocks = None
    log = LogSnapshot()
    cadence = performance_mode.Cadence(.24, .72, .024)
    ready = False

    def send(**data):
        print(json.dumps(data, ensure_ascii=False, separators=(",", ":")), file=wire, flush=True)

    calibrator = CalibrationSession(w, send)

    def listen():
        for line in sys.stdin:
            try:
                request = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(request, dict):
                requests.put(request)
        requests.put(None)

    def read_reports():
        # A locked database or a long history must never delay Stop.
        while True:
            request = stats_requests.get()
            if request is latest_stats:
                stats_results.put((request, statistics(request)))

    def dispatch(req):
        nonlocal ready, previous, updating, latest_stats
        action = req["action"]
        if action == "init":
            ready, previous = True, None
            send(settings=w.config, desktop=w.desktop_info, beta=season.BETA, stage=season.STAGE,
                 version=season.VERSION, revision=season.REVISION,
                 heavenly_order=dict(count=HEAVENLY_BATCH, unit=LUCKY_FP), catalog=catalog(),
                 features=list(season.allowed()), rewards=memory_rewards.NAMES if season.STAGE >= 6 else ())
            send(profiles=profiles.read())
            if season.STAGE >= 6:
                import beta_updates
                send(updates=dict(rollback=beta_updates.rollback_available()))
            return
        if season.STAGE >= 6 and action in ("release-check", "release-rollback", "release-install"):
            if not updating:
                updating = True
                Thread(target=update_worker, args=(action, update_version), daemon=True).start()
            return
        if action == "stats":
            latest_stats = req
            stats_requests.put(req)
            return
        if season.STAGE >= 6 and action == "calibrate":
            calibrator.request(req)
            return
        if season.STAGE >= 6 and action == "remote-control":
            remote_control.show(w)
            return
        if season.STAGE >= 6 and action == "analytics":
            import analytics_view
            analytics_view.show(w)
            return
        if action == "export-diagnostics":
            w.export_diagnostics(root)
            return
        if season.STAGE >= 6 and action == "scenario":
            if not hasattr(w, "scenario_studio"):
                from scenario_studio import Studio
                w.scenario_studio = Studio(w, send)
            if req.get("op") == "start":
                calibrator.close()
            w.scenario_studio.request(req)
            return
        if season.STAGE >= 6 and action == "scenarios" and not session_running(w):
            import scenarios
            scenarios.show(w)
            return
        if action == "stop":
            if season.STAGE >= 6:
                import scenarios
                scenarios.cancel(w)
            if not w.stop_requested:
                w.stop()
            return
        if action in ("start", "launch") and session_running(w):
            return
        if action == "launch" and req.get("client") != "Nightcap":
            raise ValueError(localization.tr("Для запуска игры нужен Nightcap."))
        values = {**season.DEFAULTS, **req["settings"], "launch_client": "Nightcap"}
        lang = values["language"]
        if action == "language":
            cfg.save_appearance(lang, values["theme"])
            w.fields["theme"].set(values["theme"])
            w.language_choice.current(ui.LANGUAGE_IDS.index(lang))
            os.environ["NLMACRO_LANG"] = w.launch_env["NLMACRO_LANG"] = lang
            localization.language.cache_clear()
            return
        for key, field in w.fields.items():
            field.set(values[key])
        w.language_choice.current(ui.LANGUAGE_IDS.index(lang))
        w.desktop_mode.current(ui.DESKTOP_MODE_IDS.index(values["desktop_mode"]))
        w.speed_control.set(values["pc_speed"])
        w.feedback.set("")
        if action == "save":
            w.save()
            send(notice=w.feedback.get())
        elif action == "start":
            calibrator.close()
            w.start()
            if w.child is None:
                send(notice=w.feedback.get())
        elif action == "launch" and not w.child and not w.background.busy:
            bg = w.background
            if bg.host or req["background"]:
                if not bg.host:
                    bg.size.set(req["size"])
                    bg.private.set(req["private"])
                bg.toggle()
            elif req["proxy"]:
                w.open_proxy()
            else:
                w.open_nightcap()
        elif action == "test":
            w.test_webhook(req["number"])
        elif action == "profile":
            if req["mode"] == "delete":
                profiles.delete(req["name"])
            else:
                profiles.save(req["name"], values, overwrite=req["mode"] == "update")
            send(profiles=profiles.read())
        elif action == "diagnose":
            w.show_diagnostics()
            w.diagnostic_window.deiconify()
            w.diagnostic_window.lift()

    def refresh():
        nonlocal previous, previous_clocks, update_version, updating, last_phone
        while not results.empty():
            result = results.get_nowait()
            update_version = result["version"]
            updating = False
            send(updates=result)
        dispatched = False
        try:
            while True:
                req = requests.get_nowait()
                dispatched = True
                if req is None:
                    calibrator.close()
                    w.close()
                    return
                dispatch(req)
        except Empty:
            pass
        except (ValueError, KeyError, TypeError, OSError) as err:
            send(error=str(err))
        # A queued Stop or EOF takes precedence over launching the next stage.
        if hasattr(w, "scenario_studio") and requests.empty():
            w.scenario_studio.poll()
        while not stats_results.empty():
            request, report = stats_results.get_nowait()
            if request is latest_stats:
                send(stats=report)
        if ready and season.STAGE >= 6:
            phone = remote_control.dashboard(w)
            if phone != last_phone:
                send(phone=phone)
                last_phone = phone
        run = w.session.run
        economy = season.STAGE >= 6 and w.fields["performance_mode"].get()
        if economy:
            # Only defer rebuilding idle telemetry. Commands, lifecycle changes
            # and new log lines always reach the view on this controller tick.
            if not dispatched and previous and not cadence.due() and log.unchanged(w, previous):
                return
            cadence.begin()
        state = dict(running=session_running(w), status=run.status(), aura=run.aura_name(),
                     failed=w.status.get() == localization.tr("Сеанс завершился с ошибкой"),
                     counts=dict(run.counts), slots=run.slots, biome=w.biome.get(), caught=w.caught.get(),
                     sold=w.sold.get(), bag=w.bag, bagTarget=w.bag_target,
                     busy=w.background.busy, background=bool(w.background.host), feedback=w.feedback.get(),
                     logs=log.read(w))
        if economy:
            state["performance"] = performance_mode.readout()
        clocks = run.clocks()
        state["grail"], clocks["grail"] = run.grail_status()
        deadline = getattr(getattr(w, "recovery", None), "deadline", None)
        if deadline and w.child:
            clocks["stop"] = duration(max(0, int(deadline - time.monotonic())))
        if ready:
            if state != previous:
                packet = dict(state, clocks=clocks)
                if previous is not None and state["logs"] is previous["logs"]:
                    del packet["logs"]
                send(live=packet)
                previous = state
            elif clocks != previous_clocks:
                send(clocks=clocks)
            previous_clocks = clocks
        if economy:
            cadence.finish()

    def poll():
        try:
            refresh()
        finally:
            if not w.closing:
                root.after(240, poll)

    Thread(target=listen, daemon=True).start()
    Thread(target=read_reports, daemon=True).start()
    root.after(100, poll)
    root.mainloop()


if __name__ == "__main__":
    main()
