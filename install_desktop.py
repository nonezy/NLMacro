"""Register the optional XDG application menu entry."""
import os
from pathlib import Path
from localization import tr
from season import APP_ID, SUFFIX, VERSION
from runtime_paths import launcher_path, resource


def exec_path(path):
    escaped = str(path).replace("\\", "\\\\\\\\").replace('"', '\\\\"').replace("`", "\\\\`")
    escaped = escaped.replace("$", "\\\\$").replace("%", "%%")
    return '"' + escaped + '"'


def menu_entry():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return data / f"applications/nlmacro-{SUFFIX}.desktop"


def desktop_entry(launcher, icon, *, options=()):
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name=NLMacro {VERSION}\n"
        "GenericName=Nonezyy Linux Macro\n"
        "Comment=Fishing, biomes, and Discord alerts for Sol’s RNG\n"
        "Comment[ru]=Рыбалка, биомы и уведомления Discord для Sol’s RNG\n"
        f"Exec={' '.join((exec_path(launcher), *options, 'gui'))}\n"
        f"Icon={icon}\n"
        "Terminal=false\n"
        f"StartupWMClass={APP_ID}\n"
        "Categories=Game;\n"
        "Actions=Setup;\n\n"
        "[Desktop Action Setup]\n"
        "Name=NL Setup\n"
        f"Exec={' '.join((exec_path(launcher), *options, '--setup'))}\n"
    )


def register(launcher, icon, *, options=()):
    entry = menu_entry()
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(desktop_entry(launcher, icon, options=options), encoding="utf-8")
    print(tr("NLMacro добавлен в меню приложений. Файл ярлыка — {entry}", entry=entry))


def main():
    register(launcher_path().resolve(), resource("mmacro.png").resolve())


if __name__ == "__main__":
    main()
