- Retry the Captain Flarg stage with a fresh character reset after three missed approaches instead of stopping fishing. Preserve the pending sale and catch count; user cancellation still stops recovery.
- Fix a TypeError when reporting failed system commands, preserving the original error in Russian and English.

The preceding local 29.1 completed a 2 h 7 min Caelestia run with 179 catches and 8 sales without a crash. No missed approach occurred during that run; route recovery and command errors have automated regression coverage.

Close NLMacro, run the installer, then reopen **NLMacro Beta**:

```sh
curl -fsSL https://raw.githubusercontent.com/nonezy/NLMacro/v0.1.5-beta.29.1/install.sh | sh
```
