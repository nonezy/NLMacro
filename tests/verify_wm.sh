#!/usr/bin/env bash
# Keep the test servers off the host's X11 sockets, even for abstract sockets.
set -euo pipefail
cd "$(dirname "$0")/.."
runtime=${NLMACRO_WM_RUNTIME:-}
tools=${NLMACRO_WM_TOOLS:-/usr}
python="$PWD/.venv/bin/python"
extra=()
if [[ -n "$runtime" ]]; then
    extra+=(--ro-bind "$runtime" "$runtime" --setenv PYTHONPATH "$runtime/usr/lib/nlmacro")
    python="$runtime/usr/python/bin/python3.12"
fi
if [[ "$tools" != /usr ]]; then
    extra+=(--ro-bind "$tools" "$tools" --setenv LD_LIBRARY_PATH "$tools/lib")
    if [[ ${NLMACRO_WM_OVERLAY:-0} == 1 ]]; then
        extra+=(--overlay-src /usr/share --overlay-src "$tools/share" --ro-overlay /usr/share
                --overlay-src /usr/lib --overlay-src "$tools/lib" --ro-overlay /usr/lib
                --ro-bind /usr/share/glib-2.0/schemas/gschemas.compiled /usr/share/glib-2.0/schemas/gschemas.compiled)
    fi
fi
# Only the explicit MangoWM test needs hardware rendering. Never bind a
# primary DRM node, host display, input devices, login bus or modeset device.
if [[ ${NLMACRO_WM_RENDER:-0} == 1 ]]; then
    [[ "$1" == tests/verify_wlroots_session.py && "${2:-}" == --mango ]]
    extra+=(--dev-bind /dev/dri/renderD128 /dev/dri/renderD128 --ro-bind /sys /sys
            --setenv WLR_RENDER_DRM_DEVICE /dev/dri/renderD128)
    if [[ -c /dev/nvidia0 && -c /dev/nvidiactl ]]; then
        extra+=(--dev-bind /dev/nvidia0 /dev/nvidia0 --dev-bind /dev/nvidiactl /dev/nvidiactl
                --setenv GBM_BACKEND nvidia-drm)
    fi
elif [[ -f /usr/share/glvnd/egl_vendor.d/10_nvidia.json ]]; then
    extra+=(--ro-bind /dev/null /usr/share/glvnd/egl_vendor.d/10_nvidia.json)
fi
test -x "$python"
exec env -i HOME=/tmp/user LANG=C.UTF-8 PATH=/usr/bin bwrap --die-with-parent --unshare-all --new-session \
    --ro-bind /usr /usr --ro-bind /etc /etc --symlink usr/lib /lib --symlink usr/lib /lib64 \
    --symlink usr/bin /bin --symlink usr/bin /sbin --ro-bind "$PWD" "$PWD" --chdir "$PWD" \
    --proc /proc --dev /dev --tmpfs /tmp --tmpfs /run --dir /tmp/user --perms 01777 --dir /tmp/.X11-unix \
    --setenv NLMACRO_WM_TEST 1 --setenv PATH "$tools/bin:/usr/bin" "${extra[@]}" -- "$python" -B "$@"
