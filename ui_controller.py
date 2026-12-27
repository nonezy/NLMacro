"""Adapt Stable's lifecycle and telemetry to the local desktop view."""
import json
import os
import sys
import tkinter as tk
from queue import Queue, Empty
from threading import Thread

import desktop_config as cfg
import desktop_ui as ui
import localization
import profiles
import session_stats as stats
from runtime_paths import VERSION


def main():
    wire = sys.stdout
    sys.stdout = sys.stderr
    root = tk.Tk(className="NLMacroController")
    root.withdraw()
    w = ui.Window(root)
    requests = Queue()
    previous = previous_clocks = None
    ready = False

    def send(**data):
        try:
            print(json.dumps(data), file=wire, flush=True)
        except BrokenPipeError:
            requests.put(None)

    def listen():
        try:
            for line in sys.stdin:
                req = json.loads(line)
                if isinstance(req, dict):
                    requests.put(req)
        finally:
            requests.put(None)

    def dispatch(req):
        nonlocal ready, previous
        action = req["action"]
        if action == "init":
            ready, previous = True, None
            send(settings=dict(w.config, language=localization.language()), version=VERSION)
            send(profiles=profiles.read())
            return
        if action == "stats":
            dates = {k: req[k] for k in ("since", "until")} if req["period"] == "custom" else {}
            result = stats.summary(req["period"], **dates)
            send(stats=dict(metrics=[v for _, v in result.metrics()], recent=result.recent,
                            rows=result.biome_rows(req["order"]), runs=result.runs))
            return
        if action == "stop":
            if w.child:
                w.stop()
            return
        values = req["settings"]
        lang = values["language"]
        if action == "appearance":
            cfg.save_appearance(lang, values["theme"])
            w.config.update(language=lang, theme=values["theme"])
            w.fields["theme"].set(values["theme"])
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
        elif action == "start":
            w.start()
        elif action == "launch" and not w.child and not w.background.busy:
            bg = w.background
            if bg.host or req["background"]:
                if not bg.host:
                    bg.client.set(req["client"])
                    bg.size.set(req["size"])
                    bg.private.set(req["private"])
                bg.toggle()
            elif req["proxy"]:
                name = req["client"].lower()
                w.open_proxy(name, req["client"])
            elif req["client"] == "Nightcap":
                w.open_nightcap()
            else:
                w.open_sober()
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

    def poll():
        nonlocal previous, previous_clocks
        try:
            while True:
                req = requests.get_nowait()
                if req is None:
                    w.close()
                    return
                dispatch(req)
        except Empty:
            pass
        except (ValueError, KeyError, TypeError, OSError) as err:
            send(error=str(err))
        run = w.session.run
        state = dict(running=w.child is not None, status=run.status(),
                     counts=dict(run.counts), slots=run.slots, biome=w.biome.get(), caught=w.caught.get(),
                     sold=w.sold.get(), bag=w.bag, busy=w.background.busy, background=bool(w.background.host), feedback=w.feedback.get(),
                     logs=w.log.get("end-102lines linestart", "end-1c").splitlines()[-100:][::-1])
        clocks = run.clocks()
        if ready:
            if state != previous:
                send(live=dict(state, clocks=clocks))
                previous = state
            elif clocks != previous_clocks:
                send(clocks=clocks)
            previous_clocks = clocks
        root.after(240, poll)

    Thread(target=listen, daemon=True).start()
    root.after(100, poll)
    root.mainloop()


if __name__ == "__main__":
    main()
