Major fixes for background mode:

- Fix “Could not open a separate Xwayland window” when the host display uses a suffixed socket. Select a different available display number while preserving private-display checks.
- Fix intermittent “The pointer moved outside the game window” errors by using XTEST motion instead of WarpPointer within the private Xwayland display. Foreground-window and server-identity checks remain in place.

**Resolution limitation:** tested only on a 1920×1080 display. Other resolutions in background mode may not work.

Validation: 298 automated tests and packaged installation checks passed; 500 pointer movements passed on the Caelestia laptop. The latest background run passed Memory Match, Quest Board, both controllers, a Flarg sale and 20 catches during its first 15 minutes without errors or warnings. The longer run is still in progress.

Close NLMacro, run the installer, then reopen **NLMacro Beta**. Settings are preserved.

```sh
curl -fsSL https://raw.githubusercontent.com/nonezy/NLMacro/v0.1.5-beta.30/install.sh | sh
```
