"""Non-graphical setup actions share the installer's checks and transaction."""
import argparse
import json
import sys
import threading

from . import release
from .system import check


def main(argv=None):
    parser = argparse.ArgumentParser(prog="NLMacro --setup", description=f"NL Setup · NLMacro {release.VERSION}")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="показать сведения о системе и клиентах в JSON")
    group.add_argument("--install", action="store_true", help=f"установить NLMacro {release.VERSION} без окна")
    group.add_argument("--rollback", action="store_true", help="вернуть предыдущую локальную сборку без запуска")
    args = parser.parse_args(argv)
    if args.check:
        print(json.dumps(dict(version=release.VERSION, **check()), indent=2, ensure_ascii=False))
        return 0

    def progress(stage, percent):
        if sys.stderr.isatty():
            print(f"\rNL Setup · {stage:<10} {percent:3}%", file=sys.stderr, end="", flush=True)

    try:
        version = release.install(progress, threading.Event(), rollback=args.rollback)
    except release.InstallError as exc:
        print(f"\nNL Setup: {exc.code}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    if sys.stderr.isatty():
        print(file=sys.stderr)
    print(f"NLMacro {version} · {release.installed_image()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
