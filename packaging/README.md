# Building the x86-64 AppImage

Install `uv`, a C compiler, `strip` from binutils and Linux input headers. Use `uv python install 3.12.16` to install the relocatable Python distribution used for the build. Download the x86-64 binaries for [appimagetool](https://github.com/AppImage/appimagetool/releases/continuous) and [tun2proxy 0.8.7](https://github.com/tun2proxy/tun2proxy/releases/tag/v0.8.7) and mark them executable.

```sh
NLMACRO_TUN2PROXY=/path/to/tun2proxy-bin \
  bash packaging/build_appimage.sh /path/to/appimagetool-x86_64.AppImage ./NLMacro-Beta-x86_64.AppImage
sha256sum NLMacro-Beta-x86_64.AppImage > NLMacro-Beta-x86_64.AppImage.sha256
```

The script packages a pinned Python dependency set, headless OpenCV, Tcl/Tk, RapidOCR models, the NLMacro sources as a Python zipapp, and tun2proxy. NLMacro ships under GPL-3.0 with the upstream notices. The Python runtime and wheels retain their bundled license files, and tun2proxy's MIT notice is included with its executable.

For a new beta tag, update the version in the app and documentation before building. Pin the version and the SHA-256 of the final AppImage in `install.sh` before tagging. The installer lives outside the AppImage. Publish the exact file you hashed along with its checksum and installer.

## Check the packaged session

Run the app's own Tk window against a temporary profile and a simulated Nightcap log. This tests the packaged runner, including Stop, immediate cancellation, restart and window close. It requires Xvfb and xauth and sends no game input or Discord messages.

```sh
xvfb-run -a python3 tests/verify_appimage_session.py ./NLMacro-Beta-x86_64.AppImage
python3 tests/verify_installed.py ./NLMacro-Beta-x86_64.AppImage
```

The second check installs into a temporary home. It verifies private extraction cleanup on
success and failure, runs diagnostics alongside a monitor-only session and stops that session
through the installed launcher. Each installed process owns its extraction for its lifetime.
