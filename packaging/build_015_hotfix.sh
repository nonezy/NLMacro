#!/usr/bin/env bash
# Keep the stable Python, native libraries and OCR models from v0.1.5.
set -euo pipefail
umask 022
if [[ $# != 2 || $1 != /* ]]; then
    echo "Usage: $0 /absolute/path/to/NLMacro-0.1.5-x86_64.AppImage OUTPUT_DIR" >&2
    exit 2
fi
project=$(cd "$(dirname "$0")/.." && pwd)
out=$(realpath -m -- "$2")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

# Check a private copy before executing any code from the base image.
base=NLMacro-0.1.5-x86_64.AppImage
install -m755 -- "$1" "$work/$base"
(
    cd "$work"
    sha256sum --check "$project/packaging/015/$base.sha256"
    "./$base" --appimage-extract >/dev/null
)

cd "$project"
root="$work/squashfs-root"
share="$root/usr/share/nlmacro"
install -m755 packaging/AppRun "$root/AppRun"
install -m755 packaging/nlmacro "$share/nlmacro"
install -m644 packaging/nlmacro.desktop "$root/nlmacro.desktop"
install -m644 mmacro.png "$root/nlmacro.png"
install -m644 README.md README.en.md NOTICE LICENSE gui_points.json mmacro.png "$share/"
install -Dm644 -t "$share/LICENSES" LICENSES/*
shopt -s nullglob
install -Dm644 -t "$share/ui" ui/*.html ui/*.js ui/*.css ui/*.py ui/LICENSE.lucide

python3 - "$root/usr/lib/nlmacro.pyz" <<'PY'
from pathlib import Path
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1], "w") as archive:
    for source in sorted(Path(".").glob("*.py")) + [Path("packaging/__main__.py")]:
        archive.writestr(zipfile.ZipInfo(source.name), source.read_bytes())
PY

image=NLMacro-0.1.5-hotfix-x86_64.AppImage
"${MKSQUASHFS:-mksquashfs}" "$root" "$work/fs" -noappend -all-root -no-xattrs \
    -all-time 1797552000 -mkfs-time 1797552000 -processors 4 -comp zstd -no-progress
offset=$("$work/$base" --appimage-offset)
head -c "$offset" "$work/$base" > "$work/$image"
cat "$work/fs" >> "$work/$image"
mkdir -p -- "$out"
install -m755 "$work/$image" "$out/$image"
cd "$out"
sha256sum "$image" > "$image.sha256"
sha256sum --check "$image.sha256"
