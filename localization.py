"""Localize user-facing NLMacro messages using the saved language."""
from functools import cache
import os

from desktop_config import LANGUAGES, load


@cache
def language():
    override = os.environ.get("NLMACRO_LANG")
    return override if override in LANGUAGES else load()["language"]


def tr(message, **values):
    text = ENGLISH.get(message, message) if language() == "en" else message
    return text.format(**values) if values else text


ENGLISH = {
    "Экипировка и снятие ауры": "Equip and unequip aura",
    "Проверка квестов": "Quest Board check",
    "Рыбалка и маршрут к воде": "Fishing and route to water",
    "Маршрут к Flarg и продажа": "Route to Flarg and selling",
    "Контроллеры биомов": "Biome controllers",
    "Скорость действий": "Action speeds",
    "Общий темп": "Use PC speed",
    "Клики Hyprland": "Hyprland clicks",
    "В фоне используется XTEST": "Background mode uses XTEST",
    "Для кликов ydotool установи ydotool и запусти ydotoold.":
        "For ydotool clicks, install ydotool and start ydotoold.",
    "Не удалось отправить клик через ydotool. Проверь ydotoold.":
        "Could not send a click through ydotool. Check ydotoold.",
    "Этапы работы макроса": "Macro stages",
    "Снимки этапов на диске (без автоудаления)": "Local stage screenshots (no automatic deletion)",
    "Краш-лог без личных данных": "Crash report (type and stack frames)",
    "Темп ПК · {speed}×": "PC speed · {speed}×",
    "темп работы с меню от 0.5 до 2.0 с шагом 0.1": "menu speed from 0.5 to 2.0 in steps of 0.1",
    "Фоновое окно": "Background",
    "Фоновое окно слишком мало для игры.": "The background window is too small for the game.",
    "Фоновое окно изменило размер. Запусти макрос ещё раз.":
        "The background window changed size. Start the macro again.",
    "Фон · {client}": "BG · {client}",
    "Фоновый режим · {client}": "Background mode · {client}",
    "Игра в отдельном окне": "Game in a separate window",
    "Клиент": "Client",
    "Размер окна": "Window size",
    "Войти по ссылке из «Уведомлений»": "Join via the link in Notifications",
    "Для Nightcap нужна прямая ссылка с privateServerLinkCode. "
    "Сними галочку и выбери приватный сервер в игре через Servers.":
        "Nightcap requires a direct link with privateServerLinkCode. "
        "Uncheck this option and choose your private server under Servers in game.",
    "Открой игру, войди в Sol’s RNG и запусти макрос в главном окне. Можно переключаться на другие приложения.":
        "Open the game, enter Sol’s RNG, then start the macro in the main window. You can switch to other apps.",
    "«Стоп» остановит макрос. При закрытии фонового окна или NLMacro игра завершится.":
        "Stop ends the macro session and leaves the game open. Closing the background window or NLMacro exits the game.",
    "Нужны Wayland, Xwayland и Flatpak. Запуск без SOCKS5.":
        "Requires Wayland, Xwayland and Flatpak. Connections are direct, without SOCKS5.",
    "Открыть игру": "Open game",
    "Закрыть игру": "Close game",
    "Готово": "Done",
    "Сначала останови макрос.": "Stop the macro first.",
    "Дождись завершения другого запуска.": "Wait until the other launch finishes.",
    "Открываю фоновое окно…": "Opening background window…",
    "Закрываю фоновое окно…": "Closing background window…",
    "Фоновое окно открыто. Запусти макрос после входа в Sol’s RNG.":
        "Background window open. Start the macro once you enter Sol’s RNG.",
    "Фоновое окно закрыто. Доступен обычный запуск.": "Background window closed. You can start normally now.",
    "Не удалось закрыть фоновое окно. Проверь игру.": "Could not close the background window. Check the game.",
    "Не удалось запустить игру в фоновом окне.": "Could not launch the game in the background window.",
    "Жду Sol’s RNG в фоновом окне.": "Waiting for Sol’s RNG in the background window.",
    "Проверяю фоновое окно…": "Checking the background window…",
    "Потеряно соединение с игровым окном.": "Lost the connection to the game window.",
    "Не удалось подтвердить отдельный дисплей. Ввод отключён.": "Could not verify the private display. Input disabled.",
    "В фоновом окне нет нужной клавиши.": "The background window cannot map the requested key.",
    "Не удалось открыть отдельное окно Xwayland.": "Could not open a separate Xwayland window.",
    "Проверь клиент и размер фонового окна.": "Check the selected client and background window size.",
    "Для фонового окна нужны Wayland и Xwayland.": "Background mode needs Wayland and Xwayland.",
    "Для запуска нужен Flatpak.": "Flatpak is required to launch the game.",
    "Выбранный клиент не установлен через Flatpak.": "The selected client is missing from Flatpak.",
    "Закрой открытый Sober или Nightcap перед запуском фонового окна.":
        "Close the running Sober or Nightcap before opening a background window.",
    "Игра закрылась при запуске фонового окна.": "The game exited while opening the background window.",
    "Sober или Nightcap в фоновом окне NLMacro": "Sober or Nightcap in the NLMacro background window",
    "Уловы без подтверждения": "Unconfirmed catches",
    "На доске · {n} из 3": "Quest slots · {n} of 3",
    "Сеанс": "Session",
    "Ожидаю игру": "Waiting for the game",
    "Жду возвращения в игру": "Waiting to rejoin",
    "Проверяю доску квестов": "Checking the Quest Board",
    "Проверяю Memory Match": "Checking Memory Match",
    "Использую Biome Randomizer": "Using Biome Randomizer",
    "Использую Strange Controller": "Using Strange Controller",
    "Иду к воде": "Walking to the water",
    "Иду к Flarg": "Heading to Flarg",
    "Возвращаюсь на спавн": "Returning to spawn",
    "Жду следующего действия": "Waiting for the next action",
    "Сеанс завершён": "Session ended",
    "Сейчас": "Now",
    "В очереди": "Queued",
    "Расписание": "Schedule",
    "За этот сеанс": "This session",
    "Время в биоме": "Time in biome",
    "Здесь появятся последние биомы.": "Recent biomes will appear here.",
    "Игровые события и отчёты": "Game events and reports",
    "Принятые задания и собранные награды": "Quests accepted and rewards claimed",
    "Результат Memory Match": "Memory Match results",
    "Успешное возвращение в игру": "Successful rejoins",
    "Итоги сеанса при остановке": "Session summary on stop",
    "Промежуточный отчёт": "Progress updates",
    "Выкл.": "Off",
    "Каждые {n} мин": "Every {n} min",
    "При включённом Discord выбранные события получат оба настроенных вебхука. "
    "Ссылка на сервер не отправляется. Снимки остаются на диске.":
        "When Discord is on, both configured webhooks receive the selected events. These messages omit the server link. Screenshots stay on disk.",
    "В отчёте — время работы и счётчики за текущий сеанс. Они работают и без записи статистики на диск. Для FP нужна запись.":
        "The report includes run time and counts from this session, even with local recording off. FP requires recording.",
    "Исключения · {n}": "Exclusions · {n}",
    "Проверь исключения": "Check exclusions",
    "Исключения для квестов": "Quest exclusions",
    "Всего исключений — {n}": "Excluded titles — {n}",
    "Какие задания отклонять": "Quests to dismiss",
    "При автоподборе макрос нажимает Dismiss для отмеченных предложений. Исключения не влияют на уже взятые задания и сбор наград.":
        "Auto-accept clicks Dismiss on offers you check here. Exclusions leave active quests and reward collection unchanged.",
    "Сбросить все": "Reset all",
    "Применить": "Apply",
    "Отмена": "Cancel",
    "Фильтр повреждён. Проверь все типы перед применением.": "Filter damaged. Review every category before applying.",
    "Проверь исключения на вкладке «Квесты».": "Check exclusions on the Quests tab.",
    "отклонять новое задание по названию при автоподборе. Можно повторять":
        "dismiss new offers with this title during auto-accept. May be repeated",
    "Отклоняю квест · {title}": "Dismissing quest · {title}",
    "Задание отклонено — {title}.": "Dismissed {title}.",
    "Выручка у Flarg — {gain} FP.": "Earned {gain} FP at Flarg.",
    "Не удалось подтвердить выручку у Flarg.": "Could not verify the fish points gain at Flarg.",
    "Выручка у Flarg, FP": "Earned at Flarg, FP",
    "Продаж без данных FP": "Sales with unknown FP",
    "Статистика": "Statistics",
    "Обновить": "Refresh",
    "С": "From",
    "по": "to",
    "ГГГГ-ММ-ДД · включительно": "YYYY-MM-DD · inclusive",
    "Выбрать даты": "Custom dates",
    "Встречено · {n} из {total}": "Seen · {n} of {total}",
    "Сначала частые": "Most frequent first",
    "Сначала редкие": "Least frequent first",
    "Не встречались": "Not seen",
    "Укажи обе даты в формате ГГГГ-ММ-ДД.": "Enter both dates as YYYY-MM-DD.",
    "Дата начала позже даты окончания.": "The start date is after the end date.",
    "Выбери дни или готовый период.": "Choose either calendar dates or a preset period.",
    "первый день статистики": "first day to include in statistics",
    "последний день статистики": "last day to include in statistics",
    "список биомов в статистике": "biome list in statistics",
    "Даты и список биомов доступны в команде stats.": "Dates and biome lists are available with the stats command.",
    "Итоги": "Totals",
    "Последний сеанс": "Last session",
    "Последний час": "Last hour",
    "Сегодня": "Today",
    "За 7 дней": "Last 7 days",
    "За 30 дней": "Last 30 days",
    "За всё время": "All time",
    "Сеансы": "Sessions",
    "Время работы": "Run time",
    "Уловы": "Catches",
    "Уловов в час": "Catches per hour",
    "Срывы": "Failed catches",
    "Проверки доски": "Board checks",
    "Принято заданий": "Quests accepted",
    "Собрано наград": "Rewards claimed",
    "Партий Memory Match": "Memory Match games",
    "Найдено пар": "Matched pairs",
    "Возвраты в игру": "Rejoins",
    "Последние биомы": "Recent biomes",
    "период статистики": "statistics period",
    "не записывать статистику этого сеанса": "skip recording statistics for this session",
    "Статистика недоступна. Макрос продолжит работу без записи.":
        "Statistics unavailable. The macro will continue without recording.",
    "Не удалось прочитать статистику.": "Could not read statistics.",
    "Темп ловли учитывает всё время работы, включая походы к доске.":
        "Catch rate includes the full run time, including board visits.",
    "Нет записей за этот период.": "No records for this period.",
    "Сохранять статистику новых сеансов на этом компьютере": "Save new session statistics on this computer",
    "Настройка сохранена и вступит в силу со следующего запуска.": "Saved. The change applies to the next session.",
    "Профили": "Profiles",
    "Наблюдение": "Monitor",
    "Быстрый выбор": "Quick presets",
    "Свои профили": "Saved profiles",
    "Загрузить": "Load",
    "Сохранить": "Save",
    "Удалить": "Delete",
    "Выбери профиль из списка или введи новое название.": "Select a saved profile or type a new name.",
    "Наблюдение не требует игрового ввода. Другие режимы включают Anti-AFK. Контроллеры и сбор наград включай отдельно.":
        "Monitor sends no game input. Other presets enable Anti-AFK. Enable controllers and reward collection separately.",
    "Профиль хранит игровые настройки. Язык, окружение, прокси и уведомления остаются общими. Чтобы применить выбор, сохрани настройки или запусти макрос.":
        "Profiles store gameplay settings. Language, desktop mode, proxy and notifications stay shared. Save settings or start the macro to apply your selection.",
    "Проверь настройки профиля.": "Check the profile settings.",
    "Введи название профиля от 1 до 30 символов.": "Enter a profile name with 1 to 30 characters.",
    "Файл профилей повреждён. Проверь profiles.json.": "Invalid profiles file. Check profiles.json.",
    "Можно сохранить до 30 профилей.": "You can save up to 30 profiles.",
    "Выбери сохранённый профиль.": "Choose a saved profile.",
    "Не удалось прочитать профили.": "Could not read the profiles.",
    "Не удалось обновить профили.": "Could not update the profiles.",
    "Выбран режим «{name}». Проверь настройки перед запуском.": "Selected “{name}”. Review settings before starting.",
    "Заменить профиль «{name}»?": "Replace profile “{name}”?",
    "Удалить профиль «{name}»?": "Delete profile “{name}”?",
    "Профиль «{name}» сохранён.": "Saved profile “{name}”.",
    "Профиль «{name}» удалён.": "Deleted profile “{name}”.",
    "Загружен профиль «{name}». Проверь настройки перед запуском.": "Loaded “{name}”. Review settings before starting.",
    "запустить с сохранённым игровым профилем": "run with a saved gameplay profile",
    "Профиль можно указать только для run.": "Use a profile with run only.",
    "Диагностика": "Diagnostics",
    "Проверка использует сохранённое окружение. В отчёт входят только сведения об окне, доступе к вводу и счётчики журналов.":
        "Uses the saved desktop mode. The report includes window details, input access and log counts only.",
    "Проверить ещё раз": "Check again",
    "Скопировать отчёт": "Copy report",
    "Скопировано": "Copied",
    "Переключись в игру в течение 5 секунд. Проверка не нажимает клавиши.":
        "Switch to the game within 5 seconds. This check sends no input.",
    "Не удалось выполнить диагностику. Повтори проверку.": "Diagnostics failed. Please try again.",
    "нет прав на запись": "no write access",
    "журнал не найден": "log not found",
    "нет доступа к журналу": "log unavailable",
    "другой источник": "custom source",
    "{source} · {age} с назад\nBiome RPC {rpc} · Join {joins} · Merchant {merchants}":
        "{source} · {age} s ago\nBiome RPC {rpc} · Join {joins} · Merchant {merchants}",
    "Окно игры недоступно. Проверь рабочее окружение.": "Game window unavailable. Check your desktop mode.",
    "Активное окно · {client} · {width}×{height}": "Active window · {client} · {width}×{height}",
    "В игре · ": "In game · ",
    "Наблюдение · ": "Monitoring · ",
    "Переключись в Sober или Nightcap и повтори проверку.": "Switch to Sober or Nightcap and check again.",
    "Счётчики учитывают последние 2 МиБ каждого журнала.": "Counts cover the last 2 MiB of each log.",
    "Биомы": "Biomes",
    "Когда приостановить контроллеры": "When to pause controllers",
    "Отметь биомы, в которых макрос должен отложить Biome Randomizer и Strange Controller. Рыбалка и квесты продолжатся.":
        "Select biomes where Biome Randomizer and Strange Controller should wait. Fishing and quests will continue.",
    "Редкие и неизвестные биомы всегда защищены. Когда биом сменится, макрос снова проверит доступные контроллеры.":
        "Rare and unknown biomes are always protected. When the biome changes, the macro checks for ready controllers again.",
    "Выбрать все": "Select all",
    "Снять все": "Clear all",
    "Контроллеры на паузе до смены биома {name}.": "Controllers paused until the biome changes from {name}.",
    "(неизвестный)": "(unknown)",
    "приостановить оба контроллера в выбранном биоме. Можно повторять для {names}":
        "pause both controllers in this biome. Repeat for any of {names}",
    "Снимать ауру один раз за сеанс": "Unequip aura once per session",
    "не снимать ауру перед рыбалкой": "keep the equipped aura when fishing",
    "Раскладка": "Keyboard layout",
    "раскладка клавиатуры для поиска предметов": "keyboard layout for item searches",
    "Продать рыбу при старте": "Sell fish on startup",
    "Видов за продажу": "Fish types per visit",
    "0 — продать все виды рыбы": "0 — sell all fish types",
    "Укажи от 0 до 100 видов рыбы за продажу.": "Enter 0 to 100 fish types per visit.",
    "пропустить продажу рыбы при запуске": "skip the initial fish sale",
    "видов рыбы за один визит к Фларгу, 0 — все": "fish types per visit to Flarg, 0 for all",
    "играть в Memory Match каждые 12 часов": "play Memory Match every 12 hours",
    "Memory Match каждые 12 ч": "Memory Match every 12 hours",
    "На экране уже есть партия Memory Match. Заверши её перед запуском.":
        "A Memory Match round is already open. Finish the round before starting.",
    "Memory Match · ход {turn} из 10, найдено пар — {pairs}.":
        "Memory Match · turn {turn} of 10, pairs matched — {pairs}.",
    "Иду к Memory Match. Попытка {attempt} из 2.": "Walking to Memory Match. Attempt {attempt} of 2.",
    "Не удалось распознать окно Memory Match. Проверь игру.": "Could not recognize Memory Match. Check the game.",
    "Не удалось дойти до Memory Match. Повторю через 15 минут.":
        "Could not reach Memory Match. Retrying in 15 minutes.",
    "Не удалось закрыть окно Memory Match.": "Could not close the Memory Match window.",
    "Memory Match пока недоступна. Проверю через {minutes} мин.":
        "Memory Match is on cooldown. Checking again in {minutes} min.",
    "Не удалось подтвердить конец Memory Match. Проверь поле и заверши партию вручную.":
        "Could not verify the end of Memory Match. Check the board and finish the game manually.",
    "Memory Match завершена. Найдено пар — {pairs} из 10.": "Memory Match finished. Matched {pairs} of 10 pairs.",
    "Квесты": "Quests",
    "Доска квестов": "Quest Board",
    "Автоматически принимать задания": "Automatically accept quests",
    "Забирать награды за все выполненные задания": "Claim rewards for all completed board quests",
    "Макрос проверяет доску при запуске и затем раз в час. Если у тебя есть VIP, включи VIP-маршрут на вкладке «Макрос».":
        "Checks the board at startup and once an hour. If you have VIP, enable the VIP route on the Macro tab.",
    "Какие задания принимать": "Quests to accept",
    "Охота за аурами": "Aura Hunt",
    "Прорыв в биоме": "Biome Breakthrough",
    "Медитация": "Meditation",
    "Рыбалка": "Fishing",
    "Доставка": "Delivery",
    "Резонанс": "Resonance",
    "Охота на игроков": "Player Hunt",
    "Клевер": "Clovers",
    "Джестер": "Jester",
    "При автоподборе макрос нажимает Dismiss для невыбранных типов и исключённых названий. Уже взятые задания сохраняются. Лимит — три активных задания.":
        "Auto-accept clicks Dismiss on offers from unchecked categories and excluded titles. Active quests stay in place. You can have up to three.",
    "Выбери хотя бы один тип задания на вкладке «Квесты».": "Select at least one quest type on the Quests tab.",
    "принимать задания выбранных типов. Доступны {kinds}": "accept selected quest types. Choices include {kinds}",
    "забирать награды на доске квестов": "claim rewards from the Quest Board",
    "Задание принято — {title}.": "Accepted {title}.",
    "Награда получена — {title}.": "Claimed the reward for {title}.",
    "Доска не подтвердила действие с заданием «{title}».": "Could not confirm the action on {title}.",
    "Занято мест на доске — {count} из {limit}.": "Active board quests — {count} of {limit}.",
    "Не удалось закрыть окно перед походом к доске.": "Could not close the open window before visiting the board.",
    "Иду к доске квестов. Попытка {attempt} из 2.": "Walking to the Quest Board. Attempt {attempt} of 2.",
    "Не удалось подтвердить закрытие доски квестов.": "Could not verify that the Quest Board closed.",
    "Доска проверена. Следующий визит через час.": "Checked the board. Next scheduled visit in one hour.",
    "Не удалось проверить всю доску. Повторю через 15 минут.": "Could not check the whole board. Retrying in 15 minutes.",
    "Не удалось распознать окно Quests.": "Could not recognize the Quests menu.",
    "Не удалось закрыть окно Quests.": "Could not close the Quests menu.",
    "Не удалось безопасно завершить работу с хранилищем аур.": "Could not safely finish the Aura Storage operation.",
    "Не удалось безопасно закрыть Aura Storage после перезапуска.": "Could not safely close Aura Storage after restarting.",
    "Aura Storage закрыто. Продолжаю рыбалку с текущей аурой до конца сеанса.":
        "Aura Storage was closed. Fishing will continue with the current aura for the rest of the session.",
    "Сбой Aura Storage: {reason} Перезапускаю NLMacro ({attempt}/{limit}).":
        "Aura Storage error: {reason} Restarting NLMacro ({attempt}/{limit}).",
    "Язык / Language": "Language",
    "ожидаю запись Sol’s RNG":
        "Waiting for a Sol’s RNG log entry",
    "Открой Sol’s RNG в Sober или Nightcap и переключись на окно игры.":
        "Open Sol’s RNG in Sober or Nightcap, then switch to the game window.",
    "не виден":
        "not visible",
    "нет записи Sol’s RNG":
        "no Sol’s RNG log entry",
    "Окно игры найдено. Жду первую запись о биоме в журнале клиента.":
        "Game window found. Waiting for the first biome entry in the client log.",
    "Открой Sol’s RNG. В журнале клиента не появилось записи о биоме за {seconds} с.":
        "Open Sol’s RNG. No biome appeared in the client log within {seconds}s.",
    "Биом подтверждён. Переключись обратно на окно Sol’s RNG в течение {seconds} с.":
        "Biome confirmed. Switch back to the Sol’s RNG window within {seconds}s.",
    "Игровое окно потеряло фокус":
        "The game window lost focus.",
    "Рыбалка остановлена: не удалось вернуться на спавн.":
        "Fishing stopped: could not return to spawn.",
    "Не удалось подтвердить загрузку Sol’s RNG. Проверь журнал клиента.":
        "Could not verify that Sol’s RNG loaded. Check the client log.",
    "Журнал клиента сменился. Запусти макрос заново после входа в игру.":
        "The client log changed. Restart the macro after joining the game.",
    "Roblox переподключается. Жду загрузки игры и проверяю сервер.":
        "Roblox is reconnecting. Waiting for the game to load and checking the server.",
    "Roblox переподключается. Жду загрузки игры.":
        "Roblox is reconnecting. Waiting for the game to load.",
    "Roblox снова в игре. Возобновляю Anti-AFK.":
        "Roblox is back in-game. Resuming Anti-AFK.",
    "Roblox не закончил загрузку. Anti-AFK остановлен.":
        "Roblox did not finish loading. Anti-AFK stopped.",
    "Anti-AFK включён. Интервал прыжков {seconds} с.":
        "Anti-AFK enabled. Jump interval {seconds} s.",
    "Интервал прыжков, с":
        "Jump interval, s",
    "Укажи интервал Anti-AFK целым числом секунд от 1.":
        "Enter an Anti-AFK interval of at least one whole second.",
    "Прежний экземпляр сервера подтверждён. Возобновляю работу.":
        "The previous server instance is verified. Resuming automation.",
    "В новом экземпляре есть другие игроки. Жду подходящего переподключения.":
        "The new instance has other players. Waiting for a suitable reconnect.",
    "В списке игроков виден только текущий игрок. Возобновляю работу.":
        "Only the current player is visible in the player list. Resuming automation.",
    "Не удалось подтвердить прежний сервер или игру в одиночку. Макрос остановлен.":
        "Could not verify the previous server or solo play. Automation stopped.",
    "Пропускаю контроллер: окно результата рыбалки ещё открыто.":
        "Skipping the controller because the fishing result window is still open.",
    "Рыбалка остановлена: три попытки не дали результата. Проверь маршрут, удочку и VIP-режим.":
        "Fishing stopped: three attempts failed. Check the route, rod, and VIP setting.",
    "Макрос уже запущен.":
        "The macro is already running.",
    "NLMacro для Sober и Nightcap в Hyprland, KDE Plasma и labwc":
        "NLMacro for Sober and Nightcap on Hyprland, KDE Plasma, and labwc",
    "VIP-маршрут рыбалки":
        "use the VIP fishing route",
    "продавать после N уловов или при полной сумке; 0 = только при полной сумке":
        "sell after N catches or when the bag is full (0: sell only when full)",
    "время на переключение на окно игры":
        "time allowed to switch to the game window",
    "каталог Roblox Player logs":
        "Roblox Player log directory",
    "журнал Sober, Nightcap или Roblox Player":
        "Sober, Nightcap, or Roblox Player log file",
    "отключить оба контроллера":
        "disable both controllers",
    "отключить Biome Randomizer":
        "disable Biome Randomizer",
    "отключить Strange Controller":
        "disable Strange Controller",
    "отключить рыбалку и продажу":
        "disable fishing and selling",
    "--sell-every и --wait должны быть неотрицательными":
        "--sell-every and --wait must be non-negative",
    "Макрос не запущен.":
        "The macro is not running.",
    "Не найдены команды: ":
        "Missing commands: ",
    "Макрос остановлен.":
        "The macro stopped.",
    "Начало биома":
        "Biome started",
    "Окончание биома":
        "Biome ended",
    "Прибытие Мари (Mari)":
        "Mari arrives",
    "Прибытие Рин (Rin)":
        "Rin arrives",
    "Прибытие Джестера (Jester)":
        "Jester arrives",
    "Успешное использование Biome Randomizer":
        "Biome Randomizer used successfully",
    "Успешное использование Strange Controller":
        "Strange Controller used successfully",
    "Запуск и остановка макроса":
        "Macro started or stopped",
    "Авто":
        "Auto",
    "Готов к запуску":
        "Ready",
    "Текущий биом":
        "Current biome",
    "Уловов за сеанс":
        "Catches this session",
    "Продано групп":
        "Batches sold",
    "Макрос":
        "Macro",
    "Уведомления":
        "Notifications",
    "Автоматизация":
        "Automation",
    "Рыбалка и автопродажа":
        "Fishing and auto-sell",
    "VIP-маршрут":
        "VIP route",
    "Уловов до продажи":
        "Catches before selling",
    "0 — продавать при полной сумке":
        "0 = sell only when the bag is full",
    "Рабочее окружение":
        "Desktop environment",
    "Отправлять в Discord":
        "Send to Discord",
    "Вебхук 1":
        "Webhook 1",
    "Вебхук 2 (необязательно)":
        "Webhook 2 (optional)",
    "Ссылка на приватный сервер уходит только в вебхук 1.":
        "Only webhook 1 receives the private server link.",
    "Приватный сервер (по желанию)":
        "Private server (optional)",
    "Проверить":
        "Check",
    "Проверяю…":
        "Checking…",
    "Доступен":
        "Reachable",
    "Повторить":
        "Retry",
    "События":
        "Events",
    "Обнаружение торговцев проверено только в Nightcap.\n"
    "В Sober распознавание открытого чата через OCR экспериментальное.":
        "Merchant detection is verified only in Nightcap.\n"
        "Sober detection from open chat via OCR is experimental.",
    "Резерв: распознавать открытый чат (OCR)":
        "Fallback: read open chat (OCR)",
    "Запустить":
        "Start",
    "Стоп":
        "Stop",
    "Сохранить настройки":
        "Save settings",
    "Открыть Sober":
        "Open Sober",
    "Открыть Nightcap":
        "Open Nightcap",
    "Порт SOCKS5":
        "SOCKS5 port",
    "Sober через прокси":
        "Sober via proxy",
    "Nightcap через прокси":
        "Nightcap via proxy",
    "Журнал сеанса":
        "Session log",
    "Показать настройки":
        "Show settings",
    "Скрыть настройки":
        "Hide settings",
    "Укажи число уловов от 0 и выше.":
        "Enter a catch count of 0 or greater.",
    "Не удалось сохранить настройки.":
        "Could not save settings.",
    "Настройки сохранены.":
        "Settings saved.",
    "Проверяю вебхук {number} без публикации…":
        "Checking webhook {number} without posting…",
    "Открываю приватный сервер в Sober…":
        "Opening the private server in Sober…",
    "Подтверди вход в браузере и дождись Sol’s RNG.":
        "Confirm the launch in your browser and wait for Sol’s RNG.",
    "Не удалось запустить Sober.":
        "Could not start Sober.",
    "Не удалось сохранить рабочее окружение.":
        "Could not save the desktop environment.",
    "Открываю Nightcap с диагностикой торговцев…":
        "Opening Nightcap with merchant diagnostics…",
    "Не удалось запустить Nightcap.":
        "Could not start Nightcap.",
    "Не удалось сохранить порт SOCKS5.":
        "Could not save the SOCKS5 port.",
    "Проверяю SOCKS5 и поднимаю туннель…":
        "Checking SOCKS5 and starting the tunnel…",
    "Не удалось запустить NLMacro.":
        "Could not start NLMacro.",
    "Сеанс запущен":
        "Session running",
    "Переключись на окно Sol’s RNG в течение 30 секунд.":
        "Switch to the Sol’s RNG window within 30 seconds.",
    "Отслеживаю события Sol’s RNG.":
        "Monitoring Sol’s RNG events.",
    "Останавливается…":
        "Stopping…",
    "Ошибка NLMacro:":
        "NLMacro error:",
    "Активное окно":
        "No active game window",
    "Не найдены команды:":
        "Missing commands:",
    "Открой Sol’s RNG":
        "Open Sol’s RNG",
    "Рыбалка остановлена:":
        "Fishing stopped:",
    "Вебхук {number} доступен.":
        "Webhook {number} is reachable.",
    "Остановлен":
        "Stopped",
    "Сеанс завершился с ошибкой":
        "Session ended with an error",
    "Последние события доступны в журнале.":
        "Recent events are available in the session log.",
    "Не удалось открыть графическое окно. Запусти NLMacro из графического сеанса Linux.":
        "Could not open the window. Start NLMacro from a Linux desktop session.",
    "Вставь HTTPS-адрес Discord-вебхука из настроек канала.":
        "Enter the HTTPS Discord webhook URL from the channel settings.",
    "нет ответа от Discord":
        "no response from Discord",
    "Укажи хотя бы один вебхук Discord.":
        "Enter at least one Discord webhook.",
    "Вебхук {number} · {error}":
        "Webhook {number} · {error}",
    "Вебхук указан дважды. Укажи разные адреса или оставь один.":
        "Duplicate webhook. Enter different URLs or leave just one.",
    "Очередь заполнена, уведомление пропущено.":
        "Notification skipped because the queue is full.",
    "Уведомление отправлено.":
        "Notification sent.",
    "Очередь не успела завершиться.":
        "The notification queue did not finish in time.",
    "ошибка отправки":
        "delivery error",
    "Жду кнопку Fish после закрытия результата или загрузки панели.":
        "Waiting for the Fish button after closing the result or loading the panel.",
    "Не удалось закрыть окно результата рыбалки.":
        "Could not close the fishing result window.",
    "Кнопка Fish не появилась после маршрута. Делаю короткий шаг вперёд.":
        "The Fish button did not appear at the end of the route. Taking a short step forward.",
    "Заброс подтверждён. Жду поклёвку.":
        "Cast confirmed. Waiting for a bite.",
    "Не удалось подтвердить заброс.":
        "Could not confirm the cast.",
    "Не удалось вернуться к рыбалке после повторных проходов маршрута.":
        "Could not resume fishing after retrying the route.",
    "После продажи сумка всё ещё полная.":
        "The bag is still full after selling.",
    "Окно Daily Rewards закрыто.":
        "Closed the Daily Rewards window.",
    "Ежедневная награда получена.":
        "Daily reward claimed.",
    "Не удалось обработать окно ежедневной награды.":
        "Could not handle the Daily Rewards window.",
    "Не удалось убрать леску. Персонаж оставлен у воды.":
        "Could not reel in the line. The character is still by the water.",
    "Не удалось открыть или закрыть Collection для выравнивания камеры.":
        "Could not open or close Collection to align the camera.",
    "Не удалось найти подсказку Captain Flarg по пути к воде.":
        "Could not find the Captain Flarg prompt on the way to the water.",
    "Не удалось дойти до Captain Flarg и открыть диалог.":
        "Could not reach Captain Flarg and open the dialogue.",
    "Не удалось закрыть магазин. Персонаж оставлен у Captain Flarg.":
        "Could not close the shop. The character is still at Captain Flarg.",
    "Не удалось закрыть диалог. Персонаж оставлен у Captain Flarg.":
        "Could not close the dialogue. The character is still at Captain Flarg.",
    "Маршрут к воде завершён. Проверяю панель рыбалки.":
        "Reached the water. Checking the fishing panel.",
    "Леска несколько раз исчезла после заброса. Персонаж оставлен у воды.":
        "The line disappeared after several casts. The character is still by the water.",
    "Нет поклёвки после нескольких забросов. Персонаж оставлен у воды.":
        "No bites after several casts. The character is still by the water.",
    "Выполнение остановлено":
        "Execution stopped.",
    "Нет доступа на запись к /dev/uinput":
        "Cannot write to /dev/uinput.",
    "Устройство ввода ещё не запущено":
        "The input device has not started yet.",
    "Указатель вышел за границы игрового окна":
        "The pointer moved outside the game window.",
    "Игровое окно должно быть на переднем плане":
        "The game window must be in the foreground.",
    "Размер снимка не совпал с геометрией Hyprland":
        "The screenshot size did not match Hyprland’s window geometry.",
    "Запуск Nightcap с диагностикой торговцев":
        "Start Nightcap with merchant diagnostics",
    "порт локального прокси SOCKS5 с UDP":
        "local SOCKS5 proxy port with UDP support",
    "Закрой уже запущенный Nightcap перед запуском через SOCKS5.":
        "Close Nightcap before starting it through SOCKS5.",
    "Nightcap уже открыт. Чтобы начать новый сеанс с диагностикой, закрой его и нажми кнопку снова.":
        "Nightcap is already open. Close it and click the button again to start a new session with diagnostics.",
    "Не найдена Flatpak-версия Nightcap.":
        "The Nightcap Flatpak is not installed.",
    "Nightcap завершился сразу после запуска.":
        "Nightcap exited immediately after launch.",
    "Для запуска Nightcap нужен Flatpak.":
        "Flatpak is required to start Nightcap.",
    "Nightcap запущен с диагностикой торговцев. Войди в Sol’s RNG и запусти NLMacro.":
        "Nightcap started with merchant diagnostics. Join Sol’s RNG and then start NLMacro.",
    "Вставь HTTPS-ссылку Roblox на приватный сервер во вкладке «Уведомления».":
        "Enter the HTTPS Roblox private server link on the Notifications tab.",
    "Нужна ссылка «Share Server» или ссылка Sol’s RNG с privateServerLinkCode.":
        "Use a Share Server link or a Sol’s RNG link with privateServerLinkCode.",
    "Найден пользовательский ярлык Sober. Сохрани его под другим именем перед настройкой.":
        "A custom Sober launcher was found. Save it under a different name before continuing.",
    "В браузере настроен другой обработчик Roblox. Выбери NLMacro Sober Link Handler.":
        "Your browser uses a different Roblox link handler. Select NLMacro Sober Link Handler.",
    "Закрой уже запущенный Sober перед входом через прокси.":
        "Close Sober before starting it through SOCKS5.",
    "Ссылка берётся из поля «Приватный сервер» в настройках NLMacro.":
        "NLMacro uses the link in the Private server field.",
    "Sober уже запущен. Закрой его, затем снова нажми «Открыть Sober».":
        "Sober is already running. Close it and click Open Sober again.",
    "Не удалось запустить Sober через SOCKS5.":
        "Could not start Sober through SOCKS5.",
    "Не удалось открыть приватный сервер через браузер и Sober.":
        "Could not open the private server in Sober through your browser.",
    "Укажи порт SOCKS5 от 1 до 65535.":
        "Enter a SOCKS5 port from 1 to 65535.",
    "Нужен локальный SOCKS5 без авторизации.":
        "A local SOCKS5 proxy without authentication is required.",
    "Локальный SOCKS5 не принимает игровой UDP (UDP ASSOCIATE).":
        "The local SOCKS5 proxy does not support UDP ASSOCIATE.",
    "Для режима SOCKS5 нужен tun2proxy-bin. См. инструкцию в README.":
        "SOCKS5 mode requires tun2proxy-bin. See the README.",
    "Нет доступа к XWayland. Запусти NLMacro из графического сеанса.":
        "Cannot access XWayland. Start NLMacro from a desktop session.",
    "Игровое окно исчезло или изменило размер во время захвата":
        "The game window closed or resized during capture.",
    "XWayland вернул неожиданный формат снимка игры":
        "XWayland returned an unexpected screenshot format.",
    "Биом: ":
        "Biome: ",
    "Захват окна: {width}×{height}, диапазон яркости {low}–{high}.":
        "Window capture: {width}×{height}, brightness range {low}–{high}.",
    "Интерфейс рыбалки: {state}.":
        "Fishing interface: {state}.",
    "Устройство ввода и OCR доступны. Биом: {biome}.":
        "Input device and OCR are available. Biome: {biome}.",
    "Переключись на окно Sol’s RNG в течение {seconds} с. Для остановки Ctrl+C или ./mmacro stop.":
        "Switch to the Sol’s RNG window within {seconds}s. Press Ctrl+C or run ./mmacro stop to stop.",
    "Активное окно игры не найдено. Нужно окно {window}.":
        "No active game window found. Switch to {window}.",
    "Рыбалка остановлена: {reason}":
        "Fishing stopped: {reason}",
    "Торговец прибыл: {name}":
        "Merchant arrived: {name}",
    "Ошибка NLMacro: {error}":
        "NLMacro error: {error}",
    "Не удалось запустить {client} через SOCKS5.":
        "Could not start {client} through SOCKS5.",
    "Прокси-сеанс {client} завершён.":
        "The {client} proxy session ended.",
    "Вебхук {number} недоступен ({error}).":
        "Webhook {number} is unreachable ({error}).",
    "Уведомление не отправлено ({error}).":
        "Notification could not be sent ({error}).",
    "NLMacro добавлен в меню приложений. Файл ярлыка — {entry}":
        "NLMacro was added to the application menu. Launcher saved to {entry}",
    "{command} завершился с кодом {code}: {detail}":
        "{command} exited with code {code}: {detail}",
    "Торговцы: чтение чата недоступно ({error}).":
        "Merchants: chat recognition is unavailable ({error}).",
    "Локальный SOCKS5 на 127.0.0.1:{port} не ответил.":
        "The local SOCKS5 proxy did not respond at 127.0.0.1:{port}.",
    "Не удалось создать виртуальную сеть для {client}.":
        "Could not create an isolated network for {client}.",
    "Не удалось направить DNS внутри {client} через SOCKS5.":
        "Could not route DNS for {client} through SOCKS5.",
    "Туннель SOCKS5 завершился до запуска {client}.":
        "The SOCKS5 tunnel stopped before {client} started.",
    "{client} запущен через SOCKS5 на порту {port}.":
        "{client} started through SOCKS5 on port {port}.",
    "Туннель SOCKS5 закрыт. Прокси-сеанс {client} завершён.":
        "The SOCKS5 tunnel closed. The {client} proxy session ended.",
    "{client} завершился с ошибкой. Проверь прокси и журнал {client}.":
        "{client} exited with an error. Check the proxy and the {client} log.",
    "Не удалось сохранить язык.":
        "Could not save the language setting.",
    "Sober или Nightcap":
        "Sober or Nightcap",
    "Sober или Nightcap в XWayland. Используй кнопки запуска NLMacro.":
        "Sober or Nightcap under XWayland. Use a launch button in NLMacro.",
}
