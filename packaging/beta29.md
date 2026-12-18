- Recognize dim fishing result close buttons while still checking the result title and dark background. Verified against captured failures and by closing the result in a live Nightcap session.
- Move the pointer away from Aura Storage button text before the final OCR check.
- Park the pointer on the left before reading Captain Flarg, clear of the player list and its profile popups.
- Check the order of Captain Flarg’s dialogue choices so red and green scenery does not look like an open dialogue.

Window opacity slightly reduced captured brightness in our Caelestia test. It did not explain the full dimming seen in the failing frame. This update handles dim result buttons without requiring a transparency setting change. A longer Caelestia run is still needed.

```sh
curl -fsSL https://raw.githubusercontent.com/nonezy/NLMacro/v0.1.5-beta.29/install.sh | sh
```
