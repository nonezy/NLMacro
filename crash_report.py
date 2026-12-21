"""Small, structured Discord diagnostics. No exception text, paths or source."""
from pathlib import Path
import signal

from discord_notify import RED, embed_message
from runtime_paths import VERSION


def describe(error):
    frames = []
    tb = error.__traceback__
    while tb:
        code = tb.tb_frame.f_code
        module = Path(code.co_filename).name
        if module.endswith(".py") and module[:-3].isidentifier() and code.co_name.isidentifier():
            frames.append(f"{module}:{tb.tb_lineno} · {code.co_name}")
        tb = tb.tb_next
    kind = type(error).__name__
    return "\n".join([kind, *frames[-12:]])[:1500]


def payload(detail):
    return embed_message(f"NLMacro {VERSION} · Crash", RED, f"```\n{detail}\n```")


def fatal_signal(code):
    if code in (-signal.SIGSEGV, -signal.SIGABRT, -signal.SIGBUS, -signal.SIGILL, -signal.SIGFPE):
        return signal.Signals(-code).name
    return None
