**Updated in place:** background windows now default to Auto. Opening the window and starting the macro no longer force a size or a 16:9 viewport. A specific size is used only when explicitly selected. Hyprland may float the private display, but NLMacro no longer resizes or centers it.

- Fix Memory Match startup validation: park the pointer outside the cards after Start, so its glow does not prevent recognizing the closed-card grid. Regression-tested against the captured failure; a complete live game after the change is not yet confirmed.
- Add “Hyprland clicks”: evdev (default) or experimental ydotool, applied on the next run. Background mode and X11 retain XTEST coordinate clicks. This is for comparison and is **not a confirmed fix for missed Fish clicks**.

**ydotool setup:** install ydotool separately, start ydotoold as your user, and ensure access to its socket and /dev/uinput. NLMacro uses YDOTOOL_SOCKET when set, otherwise /run/user/<uid>/.ydotool_socket. ydotool is not included in the AppImage. Keyboard input and pointer positioning still use the existing backend.

307 automated tests and packaged installation checks passed. The selector was checked for saving both choices; ydotool and its daemon were checked on the laptop. A long gameplay comparison between click engines is still needed.

Background mode has only been tested on a 1920×1080 display; other resolutions may not work. Sleep, screen locking and display power-off may interrupt background runs; disable them during tests.

Close NLMacro, run this, then reopen **NLMacro Beta**. Settings are preserved; evdev remains the default.

```sh
curl -fsSL https://raw.githubusercontent.com/nonezy/NLMacro/v0.1.5-beta.30.1/install.sh | sh
```
