#!/usr/bin/env bash
# Keep the signed-off beta.16 runtime, dependencies and models byte-for-byte.
set -euo pipefail
umask 022
project=$(cd "$(dirname "$0")/.." && pwd)
out=$(realpath "${1:?output directory}")
cd "$out"
fetch() {
    if [[ ! -f "$1" ]]; then curl -fsSL --retry 3 "$2" -o "$1"; fi
    echo "$3  $1" | sha256sum -c -
    chmod +x "$1"
}
fetch base https://github.com/nonezy/NLMacro/releases/download/v0.1.5-beta.16/NLMacro-Beta-x86_64.AppImage b9423261b6ee75d6678bf97596a31f26a9b7e351cf58291c3ec8a14c066f972f
fetch tool https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage e8c1169c4af66c3184d7ee110713d4be04befe671fa358e2c1591ee840553b03
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
"$out/tool" --appimage-extract >/dev/null
mv squashfs-root tools
"$out/base" --appimage-extract >/dev/null
root=$work/squashfs-root
res="$root/usr/share/nlmacro"
rm -f "$res/BETA.md" "$res/nlmacro-beta"
install -m 755 "$project/packaging/nlmacro" "$res/nlmacro"
install -m 755 "$project/packaging/AppRun" "$root/AppRun"
install -m 644 "$project/packaging/nlmacro.desktop" "$root/nlmacro.desktop"
cp "$project/mmacro.png" "$root/nlmacro.png"
cp "$project"/{mmacro.png,LICENSE,NOTICE} "$res/"
cp "$project"/packaging/015/README*.md "$project/gui_points.json" "$root/usr/share/nlmacro/"
"$root/usr/python/bin/python3.12" -EsB - "$project" "$root" <<'PY'
from pathlib import Path
import sys, zipfile
project, root = map(Path, sys.argv[1:])
with zipfile.ZipFile(root / 'usr/lib/nlmacro.pyz', 'w') as archive:
    for source in sorted(project.glob('*.py')) + [project/'packaging/__main__.py']:
        archive.writestr(zipfile.ZipInfo(source.name), source.read_bytes())
PY
image=NLMacro-0.1.5-x86_64.AppImage
tools/usr/bin/mksquashfs "$root" bundle -noappend -all-root -all-time 1797552000 -mkfs-time 1797552000 \
    -no-xattrs -processors 2 -comp zstd -no-progress
head -c "$("$out/base" --appimage-offset)" "$out/base" > "$out/$image"
cat bundle >> "$out/$image"
cd "$out"
chmod +x "$image"
sha256sum "$image" | tee "$image.sha256"
