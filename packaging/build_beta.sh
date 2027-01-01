#!/usr/bin/env bash
# Reuse the audited Python and OCR environment and add the offline setup UI.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
base=$(realpath "${1:?path to NLMacro-0.1.5-x86_64.AppImage}")
out=$(realpath -m "${2:?output directory}")
[[ $# -eq 2 || ( $# -eq 3 && $3 == --release ) ]] || exit 2
export PYTHONDONTWRITEBYTECODE=1
channel=beta
if [[ ${3:-} == --release ]]; then channel=release; fi
revision=
if [[ -e .git ]]; then
    revision=$(git rev-parse --short=7 HEAD)
    if [[ -n "$(git status --porcelain)" ]]; then revision="$revision-dirty"; fi
elif [[ -f ../src-commit.txt ]]; then
    revision=$(head -c 7 ../src-commit.txt)
    [[ $revision =~ ^[0-9a-f]{7}$ ]] || exit 2
fi
expected=$(cut -d' ' -f1 packaging/015/NLMacro-0.1.5-x86_64.AppImage.sha256)
printf '%s  %s\n' "$expected" "$base" | sha256sum --check -
mkdir -p "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
# The original launcher exits before AppRun on systems that deny FUSE mounts.
# Pin the unmodified SquashFS runtime with automatic extraction fallback.
runtime_name=uruntime-appimage-squashfs-lite-x86_64
runtime=${NLMACRO_URUNTIME:-"${XDG_CACHE_HOME:-$HOME/.cache}/nlmacro-build/uruntime/v0.8.5/$runtime_name"}
if [[ ! -f "$runtime" && -z "${NLMACRO_URUNTIME:-}" ]]; then
    runtime="$work/$runtime_name"
    curl -q --fail --location --silent --show-error --proto '=https' --max-time 60 \
        "https://github.com/VHSgunzo/uruntime/releases/download/v0.8.5/$runtime_name" -o "$runtime"
fi
printf '%s  %s\n' 95fcae18298788ee08e8fc29c4e33ac85dcd2b01fb631dda33d60b8ab8e5b4a5 "$runtime" | sha256sum --check -
(cd "$work"; "$base" --appimage-extract >/dev/null)
root="$work/squashfs-root"
share="$root/usr/share/nlmacro"
install -m755 packaging/AppRun "$root/AppRun"
install -m755 packaging/nlmacro "$share/nlmacro"
install -m644 NOTICE LICENSE README*.md gui_points.json "$share/"
install -m644 BETA-016.md VISION.md RELEASE-020.md RELEASE-021.md RELEASE-022.md "$share/"
install -Dm644 -t "$share/LICENSES" LICENSES/*
install -m644 installer/README.md "$share/NL-Setup.md"
mkdir -p "$share/ui"
install -m644 ui/*.{html,js,py,css} ui/LICENSE.lucide "$share/ui/"
if [[ $channel == release ]]; then
    version=$(python3 -c 'import season; print(season.RELEASE_VERSION)')
    app_id=io.nlmacro.NLMacro020
else
    version=$(python3 -c 'import season; print(season.VERSION)')
    app_id=$(python3 -c 'import season; print(season.APP_ID)')
fi
name="NLMacro-$version-x86_64.AppImage"
sed -E "s/^Name=.*/Name=NLMacro $version/; s/^StartupWMClass=.*/StartupWMClass=$app_id/" packaging/nlmacro.desktop > "$root/nlmacro.desktop"
python3 - "$root" "$channel" "$revision" <<'PYTHON'
from pathlib import Path
import sys, zipfile
target = Path(sys.argv[1]) / 'usr/lib/nlmacro.pyz'
with zipfile.ZipFile(target,'w') as archive:
    archive.writestr('_nlmacro_build.py', f"RELEASE = {sys.argv[2] == 'release'}\nREVISION = {sys.argv[3]!r}\n")
    for source in sorted(Path('.').glob('*.py')) + [Path('packaging/__main__.py')]:
        archive.write(source, source.name)
    for source in sorted(Path("installer").iterdir()):
        if source.suffix in {".py", ".css", ".js", ".html"}:
            archive.write(source, source.as_posix())
PYTHON
test "$("$root/AppRun" --version | tail -1 | grep -F "$version")"
"${MKSQUASHFS:-mksquashfs}" "$root" "$work/fs" -noappend -all-root -no-xattrs -processors 4 -comp zstd -no-progress -quiet
cat "$runtime" "$work/fs" > "$out/$name.partial"
chmod 700 "$out/$name.partial"
mv "$out/$name.partial" "$out/$name"
(cd "$out"; sha256sum "$name" > "$name.sha256"; sha256sum --check "$name.sha256")
