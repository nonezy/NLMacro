# Building the x86-64 AppImage

## Beta 6 and 0.2.1 with NL Setup

Run `packaging/build_beta.sh /path/to/NLMacro-0.1.5-x86_64.AppImage ./dist` with Python 3.11+ and `mksquashfs`. This checks the base image and reuses its Python and OCR dependencies. The builder checks the SHA-256 of [uruntime 0.8.5](https://github.com/VHSgunzo/uruntime/releases/tag/v0.8.5) before prepending it to the filesystem. For offline builds set `NLMACRO_URUNTIME` to the downloaded `uruntime-appimage-squashfs-lite-x86_64` file. Otherwise the script checks `$XDG_CACHE_HOME/nlmacro-build/uruntime/v0.8.5/` (default cache in `~/.cache`) and downloads it if missing.

Append `--release` after the destination to package 0.2.1 from the same checkout. Without the flag the build reports 0.1.6-beta-6. Both reuse the Beta 2 settings and installation directory. The version is embedded in the zipapp. Start from a clean checkout to record the revision. In an exported source archive the builder reads `../src-commit.txt`.

The resulting file includes the macro and the installer. Use `./nlsetup --check` to inspect the built image. The [Beta 6 verification commands](../BETA-016.md) exercise the UI, CLI, installation and a test session. The isolated window tests need bubblewrap, D-Bus, Xvfb and the system GTK/WebKit bindings. Browser layout tests use Playwright and Chromium.

## Rebuild Python dependencies from scratch

Install `uv`, a C compiler and Linux input headers. Use `uv python install 3.12.16` to install the relocatable Python distribution used for the build. Download the x86-64 binaries for [appimagetool](https://github.com/AppImage/appimagetool/releases/continuous) and [tun2proxy 0.8.7](https://github.com/tun2proxy/tun2proxy/releases/tag/v0.8.7) and mark them executable.

```sh
NLMACRO_TUN2PROXY=/path/to/tun2proxy-bin \
  bash packaging/build_appimage.sh /path/to/appimagetool-x86_64.AppImage ./NLMacro-x86_64.AppImage
```

The script packages a pinned Python dependency set, headless OpenCV, Tcl/Tk, RapidOCR models, the NLMacro sources as a Python zipapp, and tun2proxy. NLMacro ships under GPL-3.0 with the upstream notices. The Python runtime and wheels retain their bundled license files, and tun2proxy's MIT notice is included with its executable.
