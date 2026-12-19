# NLMacro Beta · 0.1.5-beta.30.1

**Linux x86_64** · [Русский](#установка) · [English](#english) · [GitHub Release](https://github.com/nonezy/NLMacro/releases/tag/v0.1.5-beta.30.1)

Открой терминал и выполни одну команду без `sudo`.

Run this command in a terminal as your regular user.

```sh
curl -fsSL https://raw.githubusercontent.com/nonezy/NLMacro/v0.1.5-beta.30.1/install.sh | sh
```

[Посмотреть установщик / Inspect the installer](install.sh)

**Обновление с beta.1.** В beta.2 исправили кнопку **Стоп**. Если старый сеанс завис на «Останавливается», сначала выполни [команду остановки](#stop). Закрой старое окно, повтори установку командой выше и открой **NLMacro Beta**. Внизу окна должна появиться версия `v0.1.5-beta.30.1`. Настройки сохранятся.

На вкладке [Сеанс](README.md#сеанс) следи за текущим действием, таймерами, занятыми местами на доске и недавними биомами.

Если игра медленно открывает меню, снизь [Темп ПК](README.md#темп-пк) до 0,8×.

[Фоновое окно](README.md#фоновое-окно) запускает игру в отдельном Xwayland. Можно пользоваться другими окнами. **Стоп** оставляет игру открытой. Выход из NLMacro закрывает и эту игру.

В [Статистике](README.md#статистика) выбери даты, проверь выручку у Flarg и найди биомы, которые встречались реже всего или ни разу не появлялись. В этом окне можно отключить запись.

Сохрани свои игровые настройки или выбери один из пяти готовых режимов на вкладке [Профили](README.md#профили).

Нажми **Диагностика** и переключись в игру в течение пяти секунд. [Как читать отчёт](README.md#диагностика)

На вкладке **Биомы** выбери, когда приостанавливать Biome Randomizer и Strange Controller. [Защита биомов](README.md#защита-биомов)

**Рыбалка.** На вкладке **Макрос** можно пропустить продажу при старте и ограничить число видов рыбы за визит. [Настройки продажи](README.md#продажа-рыбы)

**Memory Match.** На вкладке **Макрос** включи **Memory Match каждые 12 ч**. Макрос сам начнёт доступную партию и использует её ходы. [Как проходит партия](README.md#memory-match)

**Доска квестов.** На вкладке **Квесты** отдельно включи принятие заданий и сбор наград. Выбери типы заданий и добавь названия для пропуска в **Исключения**. Проверь VIP-маршрут во вкладке **Макрос** и оставь игру на английском. [Как проходит проверка доски](README.md#доска-квестов)

## Установка

Понадобятся `curl` и `sha256sum`. Установщик скачает AppImage этой версии, проверит SHA-256 и добавит **NLMacro Beta** в меню приложений текущего пользователя. Повторный запуск команды переустановит эту же версию. Стабильная версия сохранится.

1. Открой **NLMacro Beta**. Для игры установи Nightcap или Sober через Flatpak. В обычном режиме нужен доступ к `/dev/uinput`. [Как настроить права](README.md#доступ-к-устройствам).
2. На вкладке **Уведомления** включи **Отправлять в Discord**. В поле **Вебхук 1** вставь адрес личного канала. Если укажешь ссылку на приватный сервер Roblox, она появится в этом канале при начале биома и прибытии торговца.
3. В поле **Вебхук 2** вставь адрес второго канала. Он получит те же выбранные события **без ссылки на сервер**, даже если первое поле пустое. Для одного канала оставь другое поле пустым.
4. Нажми **Проверить** рядом с каждым адресом. Проверка не публикует сообщения. Выбери события, нажми **Сохранить настройки** и запусти новый сеанс. Не запускай оба макроса одновременно.

При первом запуске бета подхватит настройки стабильной версии. После сохранения она будет использовать отдельный файл `desktop-beta.json`. Храни адреса вебхуков, ссылку на сервер и файлы настроек в секрете.

Если команда установки не сработала, попробуй [ручную установку](README.md#appimage-для-linux-x86-64). Для проверки клиента, прав и системных утилит выполни [команду диагностики](#doctor). Для игры через SOCKS5 дополнительно понадобится доступ к `/dev/net/tun`.

## English

**Upgrading from beta.1.** Beta.2 fixes the **Stop** button. If the previous session is stuck on “Stopping”, use the [stop command](#stop) first. Close the old window, run the installer at the top and reopen **NLMacro Beta**. Check for `v0.1.5-beta.30.1` at the bottom of the window. Your settings are preserved.

Use [Session](README.en.md#session) to see the current action, countdowns, occupied quest slots and recent biomes.

If menus take time to open, try setting [PC speed](README.en.md#pc-speed) to 0.8×.

[Background mode](README.en.md#background-mode) runs the game on a private Xwayland display so you can use other apps. **Stop** leaves the game open. Quitting NLMacro also closes this game.

Open [Statistics](README.en.md#statistics) to select dates, check fish points earned at Flarg, find the least common or missing biomes and control local recording.

Save your gameplay settings or choose one of five quick presets under [Profiles](README.en.md#profiles).

Click **Diagnostics** and switch to the game within five seconds. [Reading the report](README.en.md#diagnostics)

Under **Biomes**, choose when to pause Biome Randomizer and Strange Controller. [Biome protection](README.en.md#biome-protection)

**Fishing.** Under **Macro**, skip the initial sale or limit how many fish types to sell per visit. [Fish sales](README.en.md#fish-sales)

**Memory Match.** Enable **Memory Match every 12 hours** under **Macro**. This starts an available game and uses its chances. [How it plays](README.en.md#memory-match)

**Quest Board.** Open **Quests** to enable acceptance and reward collection independently. Choose quest types and use **Exclusions** to skip specific titles. Check the VIP route on the **Macro** tab and use English in-game. [Quest Board behavior](README.en.md#quest-board)

You need `curl` and `sha256sum`. The command at the top downloads this version of the AppImage, checks its SHA-256 and adds **NLMacro Beta** to your application menu. Run it again to reinstall the same version. Your stable installation stays in place.

1. Open **NLMacro Beta**. To switch to English, select **Макрос → Язык / Language → English** and reopen the app. Install Nightcap or Sober via Flatpak. Foreground mode needs write access to `/dev/uinput`. See [device permissions](README.en.md#device-permissions).
2. Under **Notifications**, enable **Send to Discord**. Enter your personal channel URL in **Webhook 1**. If you enter a private Roblox server link, this channel receives it when a biome starts or a merchant arrives.
3. Enter a different URL in **Webhook 2** for the second channel. It gets the same selected events **without the server link**, even if the first field is empty. Leave either field blank to use just one channel.
4. Click **Check** next to each address to verify it without posting. Choose events, click **Save settings** and start a new session. Run only one macro at a time.

The beta reads your stable settings until the first save, then uses its own `desktop-beta.json`. Keep your webhook URLs, server link and settings files private.

If the command fails, try the [manual installation](README.en.md#appimage-for-linux-x86-64). Use [the diagnostic command](#doctor) to check your client, permissions and system tools. SOCKS5 also requires access to `/dev/net/tun`.

## Stop

Для beta.7 и новее используй установленный скрипт. Он убирает свою временную распаковку после выхода.

From beta.7 on, use the installed launcher. It removes its own temporary extraction on exit.

```sh
dir="${XDG_DATA_HOME:-$HOME/.local/share}/nlmacro-beta"
if [ -x "$dir/nlmacro-beta" ]; then
    "$dir/nlmacro-beta" stop
else
    "$dir/NLMacro-Beta-x86_64.AppImage" --appimage-extract-and-run stop
fi
```

## Doctor

```sh
"${XDG_DATA_HOME:-$HOME/.local/share}/nlmacro-beta/nlmacro-beta" --doctor
```

## Удаление / Uninstall

Закрой бета-версию. Эти команды удалят только её файлы и ярлык, сохранив настройки.

Close the beta first. These commands remove its files and menu entry and keep your settings.

```sh
data="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -f -- "$data/applications/nlmacro-beta.desktop" "$data/nlmacro-beta/NLMacro-Beta-x86_64.AppImage" "$data/nlmacro-beta/nlmacro.png" "$data/nlmacro-beta/nlmacro-beta"
rmdir -- "$data/nlmacro-beta"
```

## beta.30.1 · Memory Match и выбор инструмента клика

**Обновлено без смены версии:** фоновое окно по умолчанию запускается в Auto. Макрос больше не задаёт размер автоматически и не подгоняет игровое окно под 16:9 при старте. Конкретное разрешение применяется только при ручном выборе.

Перед проверкой готовности Memory Match указатель отводится от карт: после Start он мог перекрывать рисунок закрытой карты и блокировать начало ходов. Исправление проверено на кадре сбоя и регрессионным тестом; полноценное живое прохождение после изменения пока не подтверждено.

В настройках добавлен выбор «Клики Hyprland»: evdev (по умолчанию) или экспериментальный ydotool. Выбор применяется в следующем сеансе обычного Hyprland; фон и X11 продолжают использовать XTEST для кликов по координатам. Для ydotool нужны установленный ydotool, запущенный ydotoold, доступ к его сокету и /dev/uinput. Сам ydotool не входит в AppImage. Это инструмент сравнения; исправление несрабатывания Fish не подтверждено.

## beta.30.1 · Memory Match and click engine selection

**Updated in place:** background windows default to Auto. Opening the window and starting the macro no longer force a size or a 16:9 viewport; explicit sizes remain an optional manual choice.

Park the pointer outside the card grid before checking Memory Match readiness. After Start, the pointer could cover a closed card and prevent the first turn. Covered by the captured failure and a regression test; a complete live game after this change has not yet been confirmed.

Choose evdev (default) or experimental ydotool under “Hyprland clicks”. Changes apply to the next normal Hyprland session. Background mode and X11 retain XTEST coordinate clicks. ydotool requires an installed ydotool client, a running ydotoold, access to its socket and /dev/uinput; it is not bundled. This is a comparison option, not a confirmed fix for missed Fish clicks.

## beta.30 · Исправления фонового режима

**Ограничение разрешения:** тестировалось только на экране 1920×1080. Остальные разрешения в фоновом режиме могут не работать.

Исправлен запуск отдельного Xwayland, когда основной дисплей использует сокет с суффиксом: выбирается другой свободный номер дисплея. Для перемещения указателя в фоновом окне используется XTEST вместо WarpPointer, который мог сбрасывать определение окна под курсором и вызывать ошибку «Указатель вышел за границы игрового окна».

На ноутбуке с Caelestia исправление прошло 500 перемещений без ошибок проверки указателя. Последующий фоновый прогон за первые 15 минут прошёл Memory Match, доску квестов, оба контроллера, продажу у Flarg и 20 уловов без ошибок и предупреждений. Длительный тест продолжается. 298 автоматических тестов и проверка установки пакета прошли.

## beta.30 · Background mode fixes

**Resolution limitation:** tested only on a 1920×1080 display. Other resolutions in background mode may not work.

Fix separate Xwayland startup when the host display uses a suffixed socket by selecting a different available display number. Use XTEST motion in the background window instead of WarpPointer, which could clear pointer hit testing and cause “The pointer moved outside the game window.”

Validated 500 pointer movements on the Caelestia laptop. A subsequent background run passed Memory Match, Quest Board, both controllers, a Flarg sale and 20 catches during its first 15 minutes without errors or warnings. The longer run is still in progress. All 298 automated tests and packaged installation checks passed.

## beta.29.1 · Восстановление маршрута и обработка ошибок

После трёх неудачных подходов к Captain Flarg макрос повторяет этап через reset персонажа, сохраняя очередь продажи и счётчик улова. Исправлен TypeError в обработчике ошибок системных команд: теперь сохраняется исходная причина ошибки.

В прогоне предыдущей локальной 29.1 на Caelestia за 2 ч 7 мин было 179 успешных уловов и 8 продаж без крашей. Сбой подхода к Flarg в этом прогоне не возникал, поэтому восстановление проверено автоматическим тестом. Обработка ошибок команд проверена на русском и английском.

## beta.29.1 · Route recovery and command errors

After three missed approaches to Captain Flarg, restart the stage with a character reset while preserving the pending sale and catch count. Fix a TypeError in system command error reporting so the original failure reason is preserved.

The preceding local 29.1 completed a 2 h 7 min Caelestia run with 179 catches and 8 sales without a crash. No missed approach occurred in that run; recovery is covered by an automated test. Command errors are tested in Russian and English.

## beta.29 · Распознавание тусклого интерфейса

Исправлено распознавание крестика результата рыбалки при сниженной яркости. Перед нажатием проверяются заголовок результата и фон кнопки. Курсор перед поиском Фларга уходит влево, вне списка игроков. Исправлены перекрытие Equip курсором и ложное распознавание цветного пола как диалога.

В проверке Caelestia прозрачность немного снижала яркость захвата. Полную причину затемнения кадра сбоя пока не установили. Исправление проверено на сохранённых кадрах и закрытием окон в игре. Длительный прогон ещё нужен.

## beta.29 · Dim interface recognition

Fishing result close buttons can now be recognized when dim. The result title and dark button background are still required. The pointer parks clear of the player list before reading Captain Flarg. This release also fixes the pointer covering Equip and coloured scenery being mistaken for Flarg’s dialogue.

Caelestia window opacity slightly reduced captured brightness in our test. The full cause of the failing frame’s dimming is still unknown. Saved-frame tests and a live window-closing check passed. A longer run is still needed.

## beta.28 · Диагностика

При включённом Discord флажок «Краш-лог без личных данных» по умолчанию включён. Оба настроенных вебхука получают версию, тип исключения и до 12 кадров стека с именами файлов, функций и номерами строк. Для аварийного сигнала дочернего процесса интерфейс сообщает название сигнала. Потеря фокуса и обычная остановка не вызывают краш-лог. Текст исключения, локальные пути, ссылки и изображения в него не входят.

В «Игровые события и отчёты» можно отдельно включить этапы работы, уведомления о квестах и локальные снимки игрового окна (grim на Hyprland, X11 на XWayland). Кадры и журнал events.jsonl хранятся в `~/.local/state/mmacro-linux/beta-stages/` без автоудаления. Кадры могут содержать игровой чат. При потере фокуса кадр пропускается.

## beta.28 · Diagnostics

With Discord enabled, crash reports default to on. Both configured webhooks receive the version, exception type and up to 12 stack frames with filenames, functions and line numbers. The GUI reports fatal worker signals by name. Losing focus or stopping normally does not trigger a crash report. Exception messages, full paths, links and images are excluded.

Game events and reports offers optional stage updates, quest alerts and local game screenshots (grim on Hyprland, X11 on XWayland). Images and events.jsonl stay under `~/.local/state/mmacro-linux/beta-stages/` without automatic deletion. Images may include game chat. Capture skips unfocused windows.
