"""Wire equipped-aura detection, private replay and single-slot restore to a run."""
from aura_watch import AuraWatch
from localization import tr
from season import AURA_FLOORS as FLOORS


def validate(args):
    slot = getattr(args, "keep_aura", 0)
    clip = getattr(args, "clip_aura", 0)
    floor = getattr(args, "aura_floor", 1_000_000)
    if (type(slot) is not int or not 0 <= slot <= 16 or type(clip) is not int
            or clip not in (0, *FLOORS) or type(floor) is not int or floor not in FLOORS):
        raise ValueError(tr("Проверь ячейку и пороги редкости аур."))
    if getattr(args, "eden_watch", False) and (
            args.mode != "run" or not args.background_window or args.log_file or args.log_dir):
        from eden_watch import text
        raise ValueError(text("Eden требует фоновое окно NLMacro и обычный журнал игры.",
                              "Eden requires the NLMacro background window and live game log."))
    if not (slot or clip):
        return
    if args.mode != "run":
        raise ValueError(tr("Для настройки ауры выбери run."))
    if clip and (not args.background_window or args.log_file or args.log_dir):
        raise ValueError(tr("Для клипов нужно фоновое окно NLMacro и обычный журнал игры."))
    if slot and (args.log_file or args.log_dir):
        raise ValueError(tr("Для возврата ауры нужен обычный журнал игры."))


def start(args, stop, log, report, notifier, events, *, desktop=False, on_equip=None):
    threshold = getattr(args, "aura_floor", 1_000_000)
    clip = getattr(args, "clip_aura", 0)
    notify = "notify_aura" in events
    eden = getattr(args, "eden_watch", False)
    eden_clip = eden and getattr(args, "clip_eden", False)
    if not (eden or desktop or notify or clip or on_equip or getattr(args, "keep_aura", 0)):
        return None
    recorder = None
    if clip or eden_clip:
        from aura_clips import Recorder
        recorder = Recorder(stop, log, report)
        recorder.start()
        if clip:
            report(tr("Клипы аур включены. Записываю только игру в фоновом окне, без звука."))

    def announce(name, odds):
        if stop.is_set():
            return
        if clip and recorder and odds >= clip:
            recorder.request(name)
        if notify and odds >= threshold:
            report(tr("Аура · {name} · примерно 1 к {odds}", name=name, odds=f"{odds:,}"))
            if notifier:
                notifier.emit_aura(name, odds)

    def changed(index, biome):
        if not stop.is_set():
            on_equip(index, biome, threshold)

    log.auras = AuraWatch(min(clip, threshold) if clip else threshold, announce,
                          on_change=changed if on_equip else None)
    if eden:
        from eden_watch import Watcher, Workers, text
        watch = Watcher(stop, log, report, notifier if "notify_eden" in events else None,
                        recorder if eden_clip else None)
        watch.start()
        report(text("Eden · наблюдаю за фоновым окном.", "Eden · watching the background window."))
        return Workers(watch, recorder)
    return recorder


def make_keeper(slot, log, client, report):
    from biome import live_game
    from keep_aura import Keeper, supported

    equipped = log.auras.current
    target = live_game(log, client)
    if not (equipped and target):
        raise RuntimeError(tr("Надень выбранную ауру в Sol’s RNG и запусти макрос ещё раз."))
    if not supported(equipped):
        raise RuntimeError(tr("Для этой ауры не удаётся проверить название или редкость. Выбери «Оставить как есть»."))
    keeper = Keeper(equipped, slot, client, target[2])
    report(tr("Запомнил ауру {name} на этот сеанс. Ячейка {slot}.", name=keeper.name, slot=slot))
    return keeper
