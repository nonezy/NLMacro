Fix for native Nightcap (AUR) installations. Fishing and Biome Randomizer could stop after 90 seconds because the macro only checked the Flatpak Player log directory. Startup and diagnostics now check native logs too.

```sh
curl -fsSL https://raw.githubusercontent.com/nonezy/NLMacro/v0.1.5-beta.18/install.sh | sh
```
