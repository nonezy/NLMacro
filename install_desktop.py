"""Register the optional XDG application menu entry."""
import os
from pathlib import Path
from localization import tr
from runtime_paths import launcher_path, resource


def exec_path(path):
    escaped = str(path).replace("\\", "\\\\\\\\").replace('"', '\\\\"').replace("`", "\\\\`")
    escaped = escaped.replace("$", "\\\\$").replace("%", "%%")
    return '"' + escaped + '"'


def register(launcher, icon, *, options=()):
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    entry = data / "applications/nlmacro-beta.desktop"
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=NLMacro Beta\n"
        "GenericName=Nonezyy Linux Macro\n"
        "Comment=Fishing, biomes, and Discord alerts for Sol’s RNG\n"
        "Comment[ru]=Рыбалка, биомы и уведомления Discord для Sol’s RNG\n"
        f"Exec={' '.join((exec_path(launcher), *options, 'gui'))}\n"
        f"Icon={icon}\n"
        "Terminal=false\n"
        "StartupWMClass=Nlmacro\n"
        "Categories=Game;\n",
        encoding="utf-8",
    )
    print(tr("NLMacro Beta добавлен в меню приложений. Файл ярлыка — {entry}", entry=entry))


def main():
    register(launcher_path().resolve(), resource("mmacro.png").resolve())


if __name__ == "__main__":
    main()
