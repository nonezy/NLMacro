## NLMacro 0.1.5-hotfix · Linux x86-64 · Sober / Nightcap

[Скачать AppImage / Download AppImage](https://github.com/nonezy/NLMacro/releases/download/v0.1.5-hotfix/NLMacro-0.1.5-hotfix-x86_64.AppImage) · [SHA-256](https://github.com/nonezy/NLMacro/releases/download/v0.1.5-hotfix/NLMacro-0.1.5-hotfix-x86_64.AppImage.sha256)

### Что изменилось

- **Рыбалка при 2496×1664.** Исправили поиск крестика в окнах **Fish Caught!** и **Fishing Failed**. Макрос повторно проверяет цель после наведения. Уточнили положение индикатора поклёвки, обеих шкал вываживания и значка инвентаря под **Quests**. Исправление включается автоматически по размеру окна игры. В фоновом режиме теперь тоже можно выбрать 2496×1664.
- **Скорость действий.** В разделе **Макрос → Скорость действий** можно отдельно настроить работу с аурами, Memory Match, доску квестов, рыбалку, продажу у Captain Flarg и контроллеры биомов. Оставь **Общий темп** или выбери скорость от 0,5× до 2,0× с шагом 0,1. Меняются паузы в меню и скорость курсора. Длительность маршрутов и игровые таймеры сохраняются.
- **Новое окно.** В разделе **Сеанс** видны расписание и последние события. В разделе **Подключение** можно выбрать клиент, рабочее окружение и общий темп. Существующие настройки и профили сохраняются.

В AppImage встроен контроллер на Tk. Новому окну нужны системный `/usr/bin/python3`, PyGObject и GTK 4 с WebKitGTK 6.0 либо GTK 3 с WebKit2 4.1. Если эти компоненты недоступны, NLMacro автоматически откроет окно Tk. Чтобы сразу использовать Tk, добавь `NLMACRO_UI=tk` перед командой запуска.

### What changed

- **Fishing at 2496×1664.** NLMacro now locates the close button on **Fish Caught!** and **Fishing Failed** and rechecks the target after moving the pointer. The update also corrects the bite indicator, both reeling bars and the inventory icon below **Quests**. It applies automatically when the game window is 2496×1664. You can now also select this size in background mode.
- **Action speeds.** Under **Macro → Action speeds**, adjust aura changes, Memory Match, Quest Board checks, fishing, selling at Captain Flarg and biome controllers individually. Keep **Use PC speed** or choose 0.5× to 2.0× in 0.1 increments. The setting affects menu delays and pointer speed. Route durations and game timers stay the same.
- **New desktop window.** Open **Session** for the schedule and recent events. Choose your client, desktop environment and general speed under **Connection**. Existing settings and profiles stay in place.

The AppImage includes the Tk controller. The new window uses the system’s `/usr/bin/python3`, PyGObject and either GTK 4 with WebKitGTK 6.0 or GTK 3 with WebKit2 4.1. If these components are unavailable, NLMacro opens the Tk window automatically. To select Tk directly, prefix the launch command with `NLMACRO_UI=tk`.

### Проверка и запуск / Verify and run

Сохрани оба файла в одной папке и открой в ней терминал.

Save both files in the same folder and open a terminal there.

```sh
sha256sum -c NLMacro-0.1.5-hotfix-x86_64.AppImage.sha256 &&
chmod +x NLMacro-0.1.5-hotfix-x86_64.AppImage &&
./NLMacro-0.1.5-hotfix-x86_64.AppImage --appimage-extract-and-run gui
```

[Инструкция](https://github.com/nonezy/NLMacro/blob/v0.1.5-hotfix/README.md) · [English guide](https://github.com/nonezy/NLMacro/blob/v0.1.5-hotfix/README.en.md)
