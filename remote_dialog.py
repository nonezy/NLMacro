"""Local consent for the shared NLMacro relay or an optional personal Discord bot."""
from queue import Empty, Queue
import threading
import tkinter as tk
from tkinter import ttk

import desktop_config
import phone_cloud
import phone_game
from remote_control import ID, TOKEN, Session, modes, text


def show_dialog(w, owner, token, *, minimal=False, status_only=False):
    dialog = getattr(w, "remote_dialog", None)
    if dialog and dialog.winfo_exists():
        dialog.deiconify()
        dialog.lift()
        return False
    try:
        device = phone_cloud.load()
        damaged = False
    except phone_cloud.CloudError:
        device = None
        damaged = True
    if minimal and not device:
        w.feedback.set(text("Проверь привязку в «Управлении с телефона».",
                            "Check device pairing in Phone control."))
        return False
    bound = w.child if minimal else None

    dialog = w.remote_dialog = tk.Toplevel(w.root)
    if minimal:
        # Keep the active game in focus. Opening Phone Control shows this dialog.
        dialog.withdraw()
    dialog.title(text("Управление с телефона", "Phone control"))
    style = ttk.Style(dialog)
    background = style.lookup("TFrame", "background")
    style.configure("Phone.TRadiobutton", background=background,
                    foreground=style.lookup("TLabel", "foreground"))
    style.map("Phone.TRadiobutton", background=[("active", background)])
    panel = ttk.Frame(dialog, padding=(18, 14))
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(1, weight=1)
    dialog.minsize(540, 0)
    info = tk.StringVar(dialog)
    session = None
    pairing = False

    def label(row, value, style="Version.TLabel"):
        field = ttk.Label(panel, text=value, style=style, wraplength=530, justify="left")
        field.grid(row=row, columnspan=2, sticky="w", pady=3)
        return field

    shared = tk.BooleanVar(dialog, value=True)
    bots = ttk.Frame(panel)
    bots.grid(row=0, columnspan=2, sticky="w", pady=(0, 10))
    for value, name, title in ((True, "shared", text("Общий бот NLMacro", "NLMacro bot")),
                               (False, "personal", text("Свой бот Discord", "Personal Discord bot"))):
        ttk.Radiobutton(bots, name=name, text=title, variable=shared, value=value, style="Phone.TRadiobutton",
                        command=lambda: switch()).pack(side="left", padx=(0, 20))

    owner_label = ttk.Label(panel, text=text("Твой Discord ID", "Your Discord ID"))
    owner_label.grid(row=1, column=0, sticky="w")
    owner_field = ttk.Entry(panel, width=34, exportselection=False)
    owner_field.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=3)
    owner_field.insert(0, owner)
    token_label = ttk.Label(panel, text=text("Токен бота", "Bot token"))
    token_label.grid(row=2, column=0, sticky="w")
    token_field = ttk.Entry(panel, show="•", exportselection=False)
    token_field.grid(row=2, column=1, sticky="ew", padx=(12, 0), pady=3)
    if token:
        note = label(3, text("Оставь токен пустым, чтобы взять его из окружения. Ввод не сохраняется.",
                             "Leave token blank to use the environment. Entries are not saved."))
    else:
        note = label(3, text("ID и токен действуют только в этом окне. На диск их не записываем.",
                             "Your ID and token apply only to this window. They are never saved to disk."))

    cloud = ttk.Frame(panel, name="cloud", style="Card.TFrame", padding=(12, 8))
    cloud.grid(row=1, columnspan=2, rowspan=3, sticky="ew")
    cloud.columnconfigure(0, weight=1)
    pairing_info = ttk.Label(cloud, name="identity", style="Card.TLabel", wraplength=500, justify="left")
    pairing_info.grid(row=0, columnspan=2, sticky="w", pady=3)
    code = ttk.Entry(cloud, name="code", show="•", exportselection=False)
    code.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=3)
    pair_button = ttk.Button(cloud, name="pair", command=lambda: pair_or_unlink())
    pair_button.grid(row=1, column=1, sticky="e")
    # Keep this visible for both bots, including the status-only window.
    ttk.Label(panel, style="Status.TLabel", wraplength=530, justify="left", text=text(
        "В разработке · после Stop проверь статус. При обрыве связи останови макрос на ПК.",
        "In development · check status after Stop. If disconnected, stop the macro on the PC."
    )).grid(row=4, columnspan=2, sticky="w", pady=3)
    commands = label(5, "")
    heading = ttk.Frame(panel)
    heading.grid(row=6, columnspan=2, sticky="ew", pady=(8, 3))
    ttk.Label(heading, text=text("Разрешения до закрытия окна", "Permissions until this window closes"),
              style="Status.TLabel").pack(side="left")
    refresh = ttk.Button(heading, name="refresh", text=text("Проверить окно игры", "Check game window"),
                         command=lambda: check_window())
    refresh.pack(side="right")

    def checkbox(row, name, title, action=None):
        value = tk.BooleanVar(dialog)
        field = ttk.Checkbutton(panel, name=name, variable=value, text=title, command=action)
        field.grid(row=row, columnspan=2, sticky="ew", pady=2, ipady=1)
        return value, field

    host = target = None

    def publish():
        # A plain value snapshot for the dashboard. Never pass a Device, Tk variable
        # or session object (including its credentials) to the WebKit process.
        w.phone_device_name = device.device if device else ""
        active = session and not session.cancel.is_set() and not session.failure
        connected = bool(active and session.connected)
        step = session.step if active and not session.selection_failed else None
        w.phone_status = dict(
            personal=not shared.get(), paired=bool(shared.get() and device),
            device=w.phone_device_name if shared.get() else "",
            connected=connected, connecting=bool(pairing or (active and not connected)),
            start=bool(step), repeat=bool(step and session.repeat),
            profile=step.name if step else "", minutes=step.minutes if step else 0,
            images=bool(active and session.images), rejoin=bool(active and session.rejoin),
            statusOnly=bool(active and status_only),
            mode="background" if host is not None else "nightcap" if target else "none")

    def refresh_game():
        nonlocal host, target
        if minimal or session or pairing:
            return
        current = w.background.host
        if w.background.busy or current is None or not current.running():
            current = None
        ordinary = phone_game.candidate(w) if current is None else None
        if current is not host or ordinary != target:
            # A grant selected for one window cannot follow a replacement.
            start.set(False)
            repeat.set(False)
            images.set(False)
        host, target = current, ordinary
        if host is not None:
            hint.configure(text=text(
                "Фоновая игра доступна. Снимки работают во время сеанса.",
                "Background game detected. Screenshots work during a running session."))
        elif target:
            hint.configure(text=text(
                "Nightcap открыт. После подключения вернись в Sol’s RNG и оставь игру на переднем плане. "
                "Для снимков нужна фоновая игра.",
                "Nightcap detected. After connecting, keep Sol’s RNG in the foreground. "
                "Screenshots require a background game."))
        else:
            hint.configure(text=text(
                "Статус и остановка доступны без игры. Для запуска открой Nightcap в Hyprland "
                "или фоновую игру и нажми «Проверить окно игры» перед подключением.",
                "Status and Stop work without a game. For Start, open Nightcap in Hyprland "
                "or a background game and click Check game window before connecting."))

    def sync():
        locked = bool(session or pairing or minimal)
        available = not shared.get() or bool(device)
        for field in [*bots.winfo_children(), token_field, owner_field, code, pair_button]:
            field.configure(state="disabled" if locked else "normal")
        unlocked = available and not locked
        refresh.configure(state="normal" if unlocked else "disabled")
        can_start = unlocked and choices and (host is not None or target is not None)
        start_field.configure(state="normal" if can_start else "disabled")
        images_field.configure(state="normal" if unlocked and host is not None else "disabled")
        rejoin_field.configure(state="normal" if unlocked else "disabled")
        enabled = start.get() and not locked
        selector.configure(state="readonly" if enabled else "disabled")
        timer.configure(state="normal" if enabled else "disabled")
        repeat_field.configure(state="normal" if enabled else "disabled")
        if not start.get():
            repeat.set(False)
        options = available and not minimal
        # Keep the pairing step short. Show profile and timer only on opt-in.
        show_fields(options, heading, hint, start_field, rejoin_field, images_field)
        show_fields(options and start.get(), profile_label, selector, timer_label, timer, unit, safety, repeat_field)
        show_fields(available, close_hint, control)
        control.configure(state="normal" if session or (available and not pairing) else "disabled",
                          style="TButton" if session else "Primary.TButton")
        publish()

    def show_fields(visible, *fields):
        for field in fields:
            if visible:
                field.grid()
            else:
                field.grid_remove()

    def check_window():
        refresh_game()
        sync()

    hint = label(7, "")
    start, start_field = checkbox(8, "start", text("Разрешить один запуск и выбор безопасных профилей",
                                          "Allow one start and safe profile selection"), sync)
    cfg = desktop_config.load()
    try:
        _, choices = modes(cfg) if not minimal else (None, {})
    except (OSError, ValueError):
        choices = {}
    profile_label = ttk.Label(panel, text=text("Профиль", "Profile"))
    profile_label.grid(row=9, column=0, sticky="w")
    selector = ttk.Combobox(panel, values=list(choices), width=34)
    selector.grid(row=9, column=1, sticky="ew", padx=(12, 0), pady=3)
    if choices:
        selector.current(0)
    timer_label = ttk.Label(panel, text=text("Остановить через", "Stop after"))
    timer_label.grid(row=10, column=0, sticky="w")
    timer = ttk.Entry(panel, width=7)
    timer.grid(row=10, column=1, sticky="w", padx=(12, 0), pady=3)
    timer.insert(0, str(cfg["stop_minutes"] or 120))
    unit = ttk.Label(panel, style="Version.TLabel", text=text("минут (1–1440)", "minutes (1–1440)"))
    unit.grid(row=10, column=1, sticky="w", padx=(timer.winfo_reqwidth() + 20, 0))
    safety = label(11, text("Используем сохранённый профиль без трат, контроллеров и возврата ауры. "
                           "Названия профилей видны в личке. Таймер отсчитывается с запуска.",
                           "Starts use saved settings without spending, controllers or Keep Aura. "
                           "Profile names appear in DMs. The timer begins at Start."))
    repeat, repeat_field = checkbox(12, "repeat", text("Разрешить повторные запуски до отзыва права запуска",
                                            "Allow repeated starts until disarmed"))
    rejoin, rejoin_field = checkbox(13, "rejoin", text("Разрешить переподключение при готовом Auto Rejoin",
                                            "Allow rejoining when Auto Rejoin is ready"))
    images, images_field = checkbox(14, "images", text("Разрешить снимки фоновой игры. Чат может быть виден.",
                                            "Allow screenshots of the background game. Chat may be visible."))
    close_hint = label(15, text("Закрытие окна отключит команды. Макрос продолжит работу.",
                                "Closing this window disables commands. The macro keeps running."))
    ttk.Label(panel, textvariable=info, style="Status.TLabel", wraplength=530, justify="left").grid(
        row=16, columnspan=2, sticky="w", pady=5)

    def switch():
        for value in (start, repeat, images, rejoin):
            value.set(False)
        info.set("")
        code.delete(0, "end")
        for field in (owner_label, owner_field, token_label, token_field, note):
            if shared.get():
                field.grid_remove()
            else:
                field.grid()
        if shared.get():
            cloud.grid()
            if device:
                pairing_info.configure(text=f"{device.device} · ID {device.id}\nDiscord ID {device.owner}")
                pair_button.configure(text=text("Отвязать устройство", "Unlink device"), style="TButton")
                code.grid_remove()
            else:
                pairing_info.configure(text=text(
                    "В личке с NLMacro выбери /nl pair и задай имя для этого компьютера. "
                    "Вставь код в поле ниже в течение 5 минут. Вебхук и токен не нужны.",
                    "In your NLMacro DMs, use /nl pair and name this computer. Paste the code "
                    "below within 5 minutes. No webhook or bot token required."))
                code.grid()
                pair_button.configure(text=text("Привязать", "Pair"), style="Primary.TButton")
                if damaged:
                    info.set(text("Проверь файл привязки и его права доступа (600).",
                                  "Check pairing file and its permissions (600)."))
            if minimal:
                guide = text("Только статус, статистика и остановка текущего сеанса.",
                             "Only status, stats and stop for this session.")
            elif device:
                guide = text("Проверь Discord ID. После подключения открой /nl panel и выбери этот компьютер.",
                             "Check your Discord ID. After connecting, open /nl panel and choose this computer.")
            else:
                guide = text("Привязка сохранится на этом компьютере. Подключение включается отдельно.",
                             "Pairing is saved on this computer. Enable commands separately.")
            commands.configure(text=guide)
        else:
            cloud.grid_remove()
            commands.configure(text="/help   /status   /stats   /stop   /profiles   /profile   /start   /disarm   /rejoin   /screenshot")
        if not shared.get() or device:
            refresh_game()
        else:
            code.focus_set()
        if not choices and not minimal and not info.get() and (device or not shared.get()):
            info.set(text("Нет доступных профилей для запуска. Остальные команды доступны.",
                          "No safe profiles for Start. Other commands are available."))
        sync()

    def pair_or_unlink():
        nonlocal pairing
        if pairing or session or minimal:
            return
        value = code.get()
        code.delete(0, "end")
        if not device:
            try:
                value = phone_cloud.pair_code(value)
            except phone_cloud.CloudError:
                info.set(text("Введи 24 символа кода /nl pair.", "Enter the 24-character /nl pair code."))
                return
        pairing = True
        sync()
        info.set(text("Проверяю привязку…", "Checking pairing…"))
        results = Queue()

        def run():
            try:
                results.put((True, phone_cloud.unlink(device) if device else phone_cloud.pair(value)))
            except Exception:
                results.put((False, None))

        def complete():
            nonlocal device, pairing
            try:
                success, paired = results.get_nowait()
            except Empty:
                dialog.after(150, complete)
                return
            pairing = False
            if success:
                device = paired
                switch()
                info.set(text("Устройство привязано. Проверь Discord ID перед включением.",
                              "Device paired. Verify your Discord ID before enabling.") if device else
                         text("Устройство отвязано.", "Device unlinked."))
            else:
                sync()
                info.set(text("Не удалось отвязать устройство. Проверь подключение.",
                              "Cannot unlink device. Check the connection.") if device else
                         text("Привязка не удалась. Проверь подключение и запроси новый код.",
                              "Pairing failed. Check the connection and request another code."))

        threading.Thread(target=run, daemon=True).start()
        complete()

    def revoke(event=None):
        if session:
            session.cancel.set()
        w.phone_status = {}

    def close():
        revoke()
        dialog.destroy()

    def disconnect():
        nonlocal session, status_only
        if minimal:
            close()
            return
        revoke()
        session = None
        status_only = False
        switch()
        control.configure(text=text("Включить до закрытия окна", "Enable until closed"), command=enable)
        info.set(text("Отключено. Выбери разрешения и включи управление.",
                      "Disconnected. Choose permissions and enable control."))

    def bound_ended():
        return minimal and (w.child is not bound or bound.poll() is not None or w.closing)

    def await_retry():
        if bound_ended():
            close()
        elif session is None:
            dialog.after(500, await_retry)

    def tick(current):
        nonlocal session, device, status_only
        if current is not session:
            return
        if bound_ended():
            close()
            return
        if session.failure:
            failure = session.failure
            revoked = getattr(session, "revoked", False)
            revoke()
            # A reconnect must never restore a revoked or already used grant.
            start.set(False)
            repeat.set(False)
            session = None
            if revoked:
                device = None
                status_only = False
                switch()
            info.set(failure)
            sync()
            control.configure(text=text("Повторить подключение", "Retry connection"), command=enable)
            if minimal:
                w.feedback.set(failure)
                if revoked:
                    close()
                else:
                    await_retry()
            return
        session.tick(info)
        if not session.step and start.get():
            start.set(False)
            repeat.set(False)
            sync()
        else:
            if session.step and selector.get() != session.step.name:
                selector.set(session.step.name)
            publish()
        if not session.cancel.is_set():
            dialog.after(200, tick, current)

    def enable():
        nonlocal session, status_only
        if bound_ended():
            close()
            return
        if session or pairing:
            return
        check_window()
        options = dict(allow_start=start.get(), images=images.get(), selected=selector.get(),
                       minutes=timer.get(), repeat=repeat.get(), rejoin=rejoin.get(),
                       target=target if start.get() else None)
        # A plain retry must keep the original narrow grant. Only an explicit
        # change on this computer may enable other commands after a failure.
        narrow = status_only and shared.get() and not (start.get() or images.get() or rejoin.get())
        try:
            if shared.get():
                if not device:
                    return
                session = phone_cloud.CloudSession(w, device, minimal=minimal, status_only=narrow, **options)
            else:
                recipient, secret = owner_field.get().strip(), token_field.get().strip() or token
                if not ID.fullmatch(recipient) or not TOKEN.fullmatch(secret):
                    info.set(text("Проверь Discord ID и токен бота.", "Check Discord ID and bot token."))
                    return
                session = Session(w, owner=recipient, token=secret, **options)
        except ValueError as exc:
            info.set(str(exc))
            return
        except OSError:
            info.set(text("Проверь файл профилей.", "Check the profiles file."))
            return
        status_only = narrow
        sync()
        if status_only:
            commands.configure(text=text(
                "Включены только статус и остановка. Для изменения прав нажми «Отключить».",
                "Only Status and Stop are enabled. Click Disconnect to change permissions."))
        info.set(text("Подключаюсь…", "Connecting…"))
        control.configure(text=text("Отключить", "Disconnect"), command=disconnect)
        threading.Thread(target=session.serve, daemon=True).start()
        tick(session)

    control = ttk.Button(panel, name="enable", text=text("Включить до закрытия окна", "Enable until closed"), command=enable)
    control.grid(row=17, columnspan=2, sticky="e")
    dialog.protocol("WM_DELETE_WINDOW", close)
    dialog.bind("<Destroy>", revoke)
    switch()
    if status_only and not device:
        status_only = False
    if minimal or status_only:
        enable()
    return session is not None
