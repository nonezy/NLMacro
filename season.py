"""Version, build identity and cumulative feature groups for NLMacro."""
BETA = 6
STAGE = 6
BETA_VERSION = f"0.1.6-beta-{BETA}"
RELEASE_VERSION = "0.2.2"
# Packaging pins the channel in the zipapp. Environment variables cannot turn
# a beta download into a stable build, or silently change a user's channel.
RELEASE, REVISION = False, ""
if getattr(__loader__, "archive", None):
    try:
        from _nlmacro_build import RELEASE, REVISION
    except ModuleNotFoundError:
        pass  # Older zipapp recipes carry no channel metadata.
VERSION = RELEASE_VERSION if RELEASE else BETA_VERSION
# Patch updates keep the application ID of the first stable 0.2 release.
APP_ID = "io.nlmacro.NLMacro020" if RELEASE else f"io.nlmacro.Beta016v{BETA}"
# Beta 2 established the 0.1.6 update channel. Preserve the existing
# launcher, pinned desktop ID, settings, session history and active buffs.
# Only VERSION and the UI identifier change when we ship another update.
SUFFIX = "016-beta2"
AURA_FLOORS = (1, 10_000, 100_000, 1_000_000, 10_000_000, 100_000_000, 1_000_000_000)
ITEM_ACTIONS = ("auto_pop", "auto_craft", "auto_heavenly_fp", "merchant_buy")
QUEST_ACTIONS = ("auto_delivery", "auto_resonance", "auto_chalice")
RESOURCE_ACTIONS = ITEM_ACTIONS + QUEST_ACTIONS + ("auto_selector",)
FEATURES = {
    2: dict(notify_aura=False, aura_floor=1_000_000, clip_aura=0, keep_aura=0),
    3: dict(auto_play=False, auto_rejoin=False, stop_minutes=0),
    4: dict(auto_pop=False, pop_rules="", notify_unknown=False, notify_times=False,
            second_webhook_link=False,
            local_biome_images=False, notify_connection=False),
    # The old auto_heavenly was craft-only. Spending FP requires a fresh opt-in.
    5: dict(auto_craft=False, craft_route=False, auto_heavenly_fp=False, merchant_buy=False, merchant_auto=False,
            merchant_expchat=False, craft_rules="", craft_single="", buy_rules="", buy_budget=0, jester_budget=0),
    6: dict(daily_rewards=False, eden_watch=False, notify_eden=False, clip_eden=False, memory_skip="",
            auto_selector=False, selector_snowy=False, selector_schedule="", performance_mode=False, background_fps=0,
            auto_delivery=False, auto_resonance=False, auto_chalice=False, chalice_biomes="",
            grail_check_inventory=False, grail_vip_checks=False),
}
DEFAULTS = {k: v for group in FEATURES.values() for k, v in group.items()}


def allowed(number=STAGE):
    return {k: v for n, group in FEATURES.items() if n <= number for k, v in group.items()}


def sanitize(settings, number=STAGE):
    """Inactive features never inherit a switch from a later build."""
    for n, group in FEATURES.items():
        for key, default in group.items():
            if n > number or type(settings.get(key)) is not type(default):
                settings[key] = default
    for key, valid in (("aura_floor", AURA_FLOORS), ("clip_aura", (0, *AURA_FLOORS)),
                       ("keep_aura", range(17)), ("stop_minutes", range(1441))):
        if settings[key] not in valid:
            settings[key] = DEFAULTS[key]
    return settings


def validate(settings):
    """Tk keeps numeric entry values as strings until Save."""
    for key, default in DEFAULTS.items():
        if type(default) is int:
            if type(settings[key]) not in (str, int) or not str(settings[key]).isascii() or not str(settings[key]).isdigit():
                raise ValueError(f"{key} · требуется целое число / integer required")
            settings[key] = int(settings[key])
    if sanitize(settings.copy()) != settings:
        raise ValueError("Проверь настройки беты / Check beta settings")
    if settings["merchant_auto"] and not settings["merchant_buy"]:
        raise ValueError("Для телепорта к торговцу включи покупки / Enable merchant purchases first.")
    if settings["merchant_expchat"] and not settings["merchant_auto"]:
        raise ValueError("Для поездок по журналу ExpChat включи автотелепорт / Enable automatic merchant trips first.")
    if settings["performance_mode"] or settings["background_fps"]:
        from performance_mode import validate as validate_performance
        validate_performance(settings)
    if settings["auto_selector"]:
        from biome_selector import validate as validate_selector
        validate_selector(settings)
    if settings["memory_skip"]:
        from memory_rewards import parse
        parse(settings["memory_skip"])
    if any(settings[key] for key in QUEST_ACTIONS):
        from quest_actions import validate as validate_quests
        validate_quests(settings)
    if any(settings[key] for key in ITEM_ACTIONS):
        from event_actions import validate as validate_actions
        validate_actions(settings)
    if any(settings[key] for key in RESOURCE_ACTIONS):
        if settings["auto_rejoin"]:
            raise ValueError("Отключи Auto Rejoin для расходных действий / Disable Auto Rejoin for spending actions")


def runner_options(args, config):
    """Keep normal CLI and monitor invocations independent of desktop opt-ins."""
    settings = sanitize({k: config.get(k, v) for k, v in DEFAULTS.items()})
    if args.mode != "run":
        settings = DEFAULTS.copy()
    for key, value in settings.items():
        setattr(args, key, value)
    args.event_settings = settings if any(settings[key] for key in RESOURCE_ACTIONS) else {}
