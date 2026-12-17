#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
    echo "Usage: $0 APPIMAGETOOL OUTPUT.AppImage" >&2
    exit 2
fi

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
appimagetool=$(realpath -- "$1")
output=$(realpath -m -- "$2")
python=$(uv python find --managed-python 3.12.16)
prefix=$("$python" -c 'import sys; print(sys.base_prefix)')
tun2proxy=${NLMACRO_TUN2PROXY:-"$project/.bin/tun2proxy-bin"}
if [[ ! -x "$tun2proxy" ]]; then
    echo "Set NLMACRO_TUN2PROXY to an executable tun2proxy-bin (see packaging/README.md)." >&2
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
appdir="$work/NLMacro.AppDir"
resources="$appdir/usr/share/nlmacro"
packages="$appdir/usr/lib/nlmacro"
mkdir -p "$resources/.bin" "$packages" "$work/modules" "$(dirname "$output")"

cp -a -- "$prefix" "$appdir/usr/python"
rm -rf -- "$appdir/usr/python/include" "$appdir/usr/python/lib/python3.12/test" \
    "$appdir/usr/python/lib/python3.12/ensurepip" "$appdir/usr/python/lib/pkgconfig" \
    "$appdir/usr/python/lib/python3.12/site-packages/pip" "$appdir/usr/python/share/terminfo"
find "$appdir/usr/python" -type f -name '*.a' -delete
uv pip install --no-deps --link-mode=copy --python "$python" --target "$packages" \
    -r "$project/packaging/runtime-requirements.txt"

# Drop unused CLI wrappers and compiler paths from the build host.
rm -rf -- "$packages/bin"
strip --strip-debug "$packages"/evdev/*.so
# uv writes its local Python prefix into sysconfig. Resolve it at launch instead.
"$python" - "$appdir/usr/python" <<'PY'
from pathlib import Path
import sys

for config in Path(sys.argv[1], "lib/python3.12").glob("_sysconfigdata_*.py"):
    source = config.read_text(encoding="utf-8").replace(sys.base_prefix, "@BUNDLE_PREFIX@")
    config.write_text(source + """
import sys
for key, value in build_time_vars.items():
    if isinstance(value, str):
        build_time_vars[key] = value.replace("@BUNDLE_PREFIX@", sys.base_prefix)
""", encoding="utf-8")
PY

cp -- "$project"/*.py "$project/packaging/__main__.py" "$work/modules/"
"$python" -m zipapp "$work/modules" -o "$appdir/usr/lib/nlmacro.pyz"
install -m 755 "$project/packaging/AppRun" "$appdir/AppRun"
install -m 755 "$project/packaging/nlmacro-beta" "$resources/nlmacro-beta"
install -m 644 "$project/packaging/nlmacro.desktop" "$appdir/nlmacro.desktop"
install -m 644 "$project/mmacro.png" "$appdir/nlmacro.png"
ln -s nlmacro.png "$appdir/.DirIcon"
cp -- "$project"/{gui_points.json,mmacro.png,LICENSE,NOTICE,README.md,README.en.md,BETA.md} "$resources/"
cp -r -- "$project/LICENSES" "$resources/"
install -m 755 "$tun2proxy" "$resources/.bin/tun2proxy-bin"
install -m 644 "$project/.bin/tun2proxy-LICENSE" "$resources/.bin/tun2proxy-LICENSE"
find "$appdir/usr" -depth -type d -name '__pycache__' -exec rm -rf -- {} +
chmod -R a+rX "$appdir"

ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$appimagetool" --no-appstream \
    --mksquashfs-opt=-processors --mksquashfs-opt=4 "$appdir" "$output"
