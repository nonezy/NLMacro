const app = document.getElementById("nl-setup");
const $ = (s) => app.querySelector(s), $$ = (s) => [...app.querySelectorAll(s)];
const icon = (name, cls = "") => `<svg aria-hidden="true" class="ic ${cls}"><use href="#nl-${name}"/></svg>`;

const release = JSON.parse(document.getElementById("release").textContent);
const state = {
  page: "home", mode: "normal", faq: -1, row: -1,
  lang: release.language === "en" ? "en" : "ru",
  theme: release.theme === "light" ? "light" : "dark",
};
const tr = (ru, en) => state.lang === "ru" ? ru : en;
const lang = () => tr("Русский", "English");
const links = release.links;
const page = $("#nl-page");
function sky() {
  let seed = 501;
  const rnd = () => {
    seed = seed * 16807 % 2147483647;
    return seed / 2147483647;
  };
  $(".stars").innerHTML = Array.from(
    { length: 100 },
    () =>
      `<circle cx="${Math.round(210 + rnd() * 490)}" cy="${Math.round(rnd() * 260)}" r="${
        (.28 + rnd() ** 3 * 1.14).toFixed(2)
      }" opacity="${(.16 + rnd() * .68).toFixed(2)}"/>`,
  ).join("");
  $(".waves g").innerHTML = Array.from(
    { length: 17 },
    (_, i) =>
      `<path opacity="${(.76 - i * .032).toFixed(3)}" d="M-50 ${148 + i * 8} C120 ${212 + i * 3} 270 ${
        299 + i * 6
      } 436 ${173 + i * 5} S650 ${58 + i * 4} 760 ${106 + i * 4}"/>`,
  ).join("");
}
function nav() {
  const tabs = [
    ["home", "download", tr("Установка", "Install")],
    ["guide", "rocket", tr("Первый запуск", "First launch"), tr("Запуск", "Launch")],
    ["news", "spark", tr("Что нового", "What’s new"), tr("Релиз", "Release")],
    ["faq", "help", "FAQ"],
    ["support", "chat", tr("Поддержка", "Support")],
  ];
  const active = state.page === "command" ? "home" : state.page;
  const fill = (t) =>
    icon(t[1]) + `<span class="long">${t[2]}</span>` + (t[3] ? `<span class="mini">${t[3]}</span>` : "");
  $(".sections").innerHTML = tabs.slice(0, 4).map((t) =>
    `<button class="navitem" aria-label="${t[2]}" data-go="${t[0]}">${fill(t)}</button>`
  ).join("");
  const support = $(".sidebottom .navitem");
  support.innerHTML = fill(tabs[4]);
  support.setAttribute("aria-label", tabs[4][2]);
  $$(".navitem").forEach((b) =>
    b.dataset.go === active ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")
  );
  $("h1").textContent = state.page === "command"
    ? tr("Через терминал", "Install via terminal")
    : tabs.find((t) => t[0] === active)[2];
  $(".language").setAttribute("aria-label", tr("Сменить язык", "Change language"));
  $(".language").innerHTML = icon("globe") +
    `<span class="long">${lang()}</span><span class="mini">${state.lang.toUpperCase()}</span>` +
    icon("down", "chev");
  $$("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.lang === state.lang));
  document.documentElement.lang = state.lang;
  setTheme();
}
function setTheme() {
  document.documentElement.style.colorScheme = state.theme;
  const dark = state.theme === "dark";
  $(".theme").dataset.turn = dark ? "light" : "dark";
  $(".theme").innerHTML = icon(dark ? "sun" : "moon");
  $(".theme").setAttribute(
    "aria-label",
    dark ? tr("Светлая тема", "Light theme") : tr("Тёмная тема", "Dark theme"),
  );
}

let report = null, checking = false, progress = null, stopping = false, error = "";
function post(action) {
  globalThis.webkit.messageHandlers.setup.postMessage(action);
}
function failure(code) {
  return {
    platform: tr("Для этой сборки нужен Linux x86_64.", "This build requires Linux x86_64."),
    root: tr("Открой NL Setup без sudo.", "Run NL Setup as a regular user."),
    conflict: tr(
      "Путь установки занят другой сборкой или ссылкой. Существующие файлы сохранены.",
      "The installation path contains a different build or a symbolic link. Existing files are unchanged.",
    ),
    source: tr(
      "Для установки открой AppImage NLMacro. Из исходников можно перейти в макрос.",
      "Open the NLMacro AppImage to install. You can run the macro from this checkout.",
    ),
    busy: tr(
      "Установка уже идёт. Дождись её завершения и нажми «Проверить снова».",
      "Another installation is in progress. Wait for it to finish, then click Check again.",
    ),
    checksum: tr(
      "Размер или SHA-256 не совпадает. Проверь исходный AppImage и повтори установку.",
      "Size or SHA-256 mismatch. Check the original AppImage and try again.",
    ),
    storage: tr(
      "Проверь свободное место и права на запись в домашнюю папку.",
      "Check available space and write permissions in your home folder.",
    ),
    install: tr(
      "AppImage не удалось установить. Проверь права на запуск в домашней папке.",
      "AppImage installation failed. Check that execution is allowed in your home folder.",
    ),
    scan: tr(
      "Не удалось проверить систему. Нажми «Проверить снова».",
      "Could not inspect the system. Click Check again.",
    ),
  }[code] || "";
}
function status() {
  const installation = report?.installation;
  const installed = installation === "installed";
  const blocked = report?.root
    ? "root"
    : report && !report.supported
    ? "platform"
    : ["conflict", "source"].includes(installation)
    ? installation
    : "";
  const openLabel = release.fromMacro
    ? tr("Вернуться к макросу", "Back to macro")
    : installed
    ? tr("Открыть NLMacro", "Open NLMacro")
    : tr("Открыть без установки", "Run without installing");
  const label = installation === "repair"
    ? tr("Восстановить и открыть", "Repair and open")
    : installation === "update"
    ? tr("Обновить и открыть", "Update and open")
    : tr("Установить и открыть", "Install and open");
  $(".channel").textContent = release.version.replace(/-beta-(\d+)$/, " Beta $1");
  $(".size").hidden = !release.size;
  $(".size b").textContent = Math.round(release.size / 1e6) + tr(" МБ", " MB");
  $(".subtitle").textContent = installed
    ? tr("NLMacro уже в меню приложений", "NLMacro is in your app menu")
    : installation === "update"
    ? tr("Обновление с сохранением настроек", "Update and keep your settings")
    : report?.alongside && installation === "absent"
    ? tr("Stable 0.1.5 и Beta 1 останутся на месте", "Stable 0.1.5 and Beta 1 are kept")
    : tr("Макрос для Sol’s RNG на Linux", "A Sol’s RNG macro for Linux");
  const open = $("[data-act=open]");
  open.innerHTML = icon(release.fromMacro ? "back" : "rocket") + openLabel;
  open.hidden = installed && state.page === "home";
  open.disabled = !!progress || (!release.fromMacro && (checking || ["root", "platform"].includes(blocked)));
  $(".primary").innerHTML = installed
    ? icon(release.fromMacro ? "back" : "rocket") + openLabel
    : icon("download") + label;
  $(".primary").disabled = checking || !report || !!blocked || !!progress;
  $(".secondary").innerHTML = icon("cmd") + tr("Одна команда", "One command");
  $(".secondary").disabled = !release.command || !!progress;
  $(".hero .actions").hidden = !!progress;
  $(".launch-progress").hidden = !progress;
  $("[data-act=cancel]").setAttribute("aria-label", tr("Отменить установку", "Cancel installation"));
  $(".track").setAttribute("aria-label", tr("Установка NLMacro", "Installing NLMacro"));
  $(".section-head h2").textContent = tr("Проверка системы", "System check");
  $(".error").hidden = !(blocked || error);
  $(".error").textContent = failure(blocked || error);
  $(".refresh").disabled = checking || !!progress;
  if (progress) drawProgress();
}
function drawProgress() {
  const { stage, percent } = progress;
  $(".track div").style.width = percent + "%";
  $(".track").setAttribute("aria-valuenow", percent);
  $(".pct").textContent = percent + "%";
  const stages = {
    verify: tr("Проверяем SHA-256", "Checking SHA-256"),
    copy: tr("Копируем AppImage", "Copying AppImage"),
    install: tr("Добавляем в меню", "Creating shortcut"),
  };
  const step = stopping && stage !== "install" ? tr("Отменяем…", "Cancelling…") : stages[stage];
  $("[data-act=cancel]").disabled = stopping || stage === "install";
  if ($(".step").textContent !== step) $(".step").textContent = step;
}
function startInstall() {
  if (progress || checking || !report) return;
  if (report.installation === "installed") return post("open");
  progress = { stage: "verify", percent: 0 };
  error = "";
  stopping = false;
  status();
  post("install");
}
function recheck() {
  if (progress || checking) return;
  error = "";
  checking = true;
  status();
  checks();
  post("check");
}
globalThis.onSetupEvent = ({ event, data }) => {
  if (event === "copied") return copied(data);
  if (event === "report") {
    checking = false;
    report = data;
    if (!data) error = "scan";
    if (data) state.row = data.launchable ? -1 : 2;
    $(".live").textContent = data ? tr("Проверка завершена", "Check complete") : failure("scan");
    checks();
  } else if (event === "progress") {
    if (!progress) return;
    progress = data;
    drawProgress();
    return;
  } else if (event === "finished") {
    if (!progress) return;
    progress = null;
    if (data === "success") {
      report.installation = "installed";
      $(".live").textContent = tr("Установка завершена", "Installation complete");
      status();
      return post("open");
    } else if (data === "cancelled") {
      $(".live").textContent = tr("Установка отменена", "Installation cancelled");
    } else {
      error = data;
    }
  }
  status();
};

function clientHelp() {
  return tr(
    "Для Nightcap макрос сначала ищет Flatpak, затем команду nightcap или mocktail. Фоновое окно, прокси и Auto Rejoin требуют Flatpak. Установка оставляет игровые клиенты без изменений.",
    "For Nightcap, NLMacro checks Flatpak first, then looks for the nightcap or mocktail command. Background mode, proxy support and Auto Rejoin require Flatpak. Setup leaves game clients unchanged.",
  );
}
function clientLabel(client) {
  const labels = {
    foreign: tr("AUR / локальный", "AUR / local"),
    pacman: "pacman",
    native: tr("Нативный", "Native"),
    flatpak: "Flatpak",
  };
  return client.name + " · " + labels[client.source];
}
function clientDetails(clients) {
  if (!clients.length) {
    return tr(
      "Установи Nightcap через Flatpak либо нативный Nightcap и повтори проверку. Сам макрос можно установить уже сейчас.",
      "Install Nightcap from Flatpak, or use native Nightcap, then check again. You can install NLMacro now.",
    );
  }
  const packages = clients.map((c) => [c.package, c.version].filter(Boolean).join(" ")).join("  ·  ");
  let detail = packages ? packages + ". " : "";
  if (clients.some((c) => c.source === "foreign")) {
    detail += tr(
      "Пометка «AUR / локальный» означает, что pacman не нашёл пакет в подключённых репозиториях. ",
      "Packages outside pacman’s configured repositories may come from the AUR or a local build. ",
    );
  }
  return detail + clientHelp();
}
function checks() {
  const refresh = $(".refresh");
  refresh.innerHTML = icon("refresh", checking ? "spin" : "") +
    `<span class="long">${
      checking ? tr("Проверяем…", "Checking…") : tr("Проверить снова", "Check again")
    }</span><span class="mini">${checking ? tr("Проверяем…", "Checking…") : tr("Повторить", "Recheck")}</span>`;
  const { clients = [], desktop = {}, system = "", arch = "", supported, launchable, input = {} } = report || {};
  const session = { wayland: "Wayland", x11: "X11" }[desktop.session];
  const unknown = tr("Не определено", "Unknown");
  const env = [desktop.name, session].filter(Boolean).join(" · ") || unknown;
  const missing = desktop.missing?.length
    ? tr("Проверь ", "Check ") + desktop.missing.join(", ") + ". "
    : "";
  const rows = [
    [
      "arch",
      tr("Система", "System"),
      system + " " + arch,
      supported,
      tr(
        "В AppImage для Linux x86_64 входят Python для макроса, OpenCV и модели распознавания текста.",
        "The Linux x86_64 AppImage includes the macro’s Python runtime, OpenCV and text recognition models.",
      ),
    ],
    [
      "screen",
      tr("Рабочее окружение", "Desktop"),
      env,
      desktop.supported,
      missing + (desktop.backend === "Hyprland"
        ? tr(
          "Для Hyprland нужны hyprctl, grim и доступ к /dev/uinput. Для окна макроса нужен DISPLAY. В «Подключении» можно выбрать XWayland.",
          "Hyprland uses hyprctl, grim and /dev/uinput. The macro window needs DISPLAY. You can choose XWayland under Connection.",
        )
        : tr(
          "На X11 макрос работает напрямую, на Wayland использует XWayland. Для окна макроса нужен DISPLAY. На niri проверь xwayland-satellite, на Sway — xwayland enable.",
          "The macro uses X11 directly or XWayland on Wayland. Its window requires DISPLAY. Check xwayland-satellite on niri or xwayland enable on Sway.",
        )),
    ],
    [
      "pad",
      clients.length > 1 ? tr("Клиенты Roblox", "Roblox clients") : tr("Клиент Roblox", "Roblox client"),
      clients.length ? clients.map(clientLabel).join("\n") : tr("Не найден", "Not found"),
      launchable,
      clientDetails(clients),
    ],
    [
      "keys",
      tr("Клавиатура и мышь", "Keyboard and mouse"),
      input.name === "/dev/uinput" && desktop.backend === "XWayland" ? "XTEST + /dev/uinput" : input.name || unknown,
      input.supported,
      desktop.backend === "Hyprland"
        ? tr(
          "В обычном режиме Hyprland нужен доступ на запись в /dev/uinput. В режиме XWayland можно использовать XTEST.",
          "Native Hyprland requires write access to /dev/uinput. XWayland can use XTEST instead.",
        )
        : tr(
          "На X11 и XWayland для ввода нужно расширение XTEST. Доступ к /dev/uinput в этих режимах необязателен.",
          "X11 and XWayland require the XTEST extension for input. Access to /dev/uinput is optional in these modes.",
        ),
      2,
    ],
  ];
  const group = $(".checks");
  group.replaceChildren();
  rows.forEach(([sym, label, value, ready, details, help], i) => {
    const busy = checking || !report, open = state.row === i && !busy;
    const flag = checking ? "loader" : ready && !busy ? "ok" : "bad";
    const unit = document.createElement("div");
    unit.className = "unit" + (!checking && !ready ? " problem" : "");
    unit.innerHTML =
      `<button class="row checkline" data-row="${i}" aria-expanded="${open}" aria-controls="nl-row${i}" ${
        busy ? "disabled" : ""
      }>
    <span class="sym">${icon(sym)}</span><span>${label}</span>
    <span class="value"></span>
    <span class="flag">${icon(flag, checking ? "spin" : "")}</span>
    <span class="sro">${
        busy ? "" : ready ? tr("Готово", "Ready") : tr("Нужна настройка", "Setup needed")
      }</span>
   </button><div class="more" id="nl-row${i}" ${open ? "" : "hidden"}></div>`;
    // Local package names, versions and session identifiers are data, never markup.
    unit.querySelector(".value").textContent = checking
      ? tr("Проверяем…", "Checking…")
      : report
      ? value
      : unknown;
    const more = unit.querySelector(".more");
    more.textContent = details;
    if (!ready && help !== undefined) {
      more.insertAdjacentHTML(
        "beforeend",
        `<button class="quiet" data-help="${help}">${icon("help")}${
          tr("Как настроить", "Setup guide")
        }</button>`,
      );
    }
    group.append(unit);
  });
}
function copyButton(id, label) {
  return `<button class="copy" data-copy="${id}">${icon("copy")}${label || tr("Копировать", "Copy")}</button>`;
}
const back = () =>
  `<button class="quiet" data-go="home">${icon("back")}${tr("К установке", "Back to install")}</button>`;
const foot = (html) => `<div class="foot">${html}${back()}</div>`;
function displayCommand() {
  page.innerHTML = `<p class="intro">${
    tr(
      "Для установки без окна скопируй команду и выполни её в терминале без sudo. Оставь этот AppImage на месте до завершения установки.",
      "For a terminal install, copy and run this command without sudo. Keep this AppImage in place until the installation finishes.",
    )
  }</p>
 <div class="copyframe"><div class="cap"><strong>${icon("cmd")}Linux x86_64</strong>${
    copyButton("install", tr("Копировать команду", "Copy command"))
  }</div>
 <code id="nl-install" dir="ltr"></code></div>
 <div class="notice">${icon("shield")}<span>${
    tr(
      "Команда установит этот AppImage, проверит SHA-256 и добавит NLMacro в меню приложений. Интернет для установки не требуется.",
      "The command installs this AppImage, verifies SHA-256 and adds NLMacro to the app menu. Installation works offline.",
    )
  }</span></div>
 ${
    foot(
      `<button class="action" data-go="guide">${icon("rocket")}${tr("Первый запуск", "First launch")}</button>`,
    )
  }`;
  $("#nl-install").textContent = release.command;
}
function infoList(items, ordered = false) {
  const tag = ordered ? "ol" : "ul";
  return `<${tag} class="group sheet">` +
    items.map(([sym, title, text], i) =>
      `<li class="info unit">${
        ordered ? `<span class="num" aria-hidden="true">${i + 1}</span>` : icon(sym)
      }<div><h3>${title}</h3><p>${text}</p></div></li>`
    ).join("") + `</${tag}>`;
}
function guide() {
  const bg = state.mode === "background";
  page.innerHTML = `<div class="radio" role="group" aria-label="${tr("Режим игры", "Play mode")}">
 <button data-mode="normal" aria-pressed="${!bg}">${tr("Обычный режим", "Foreground")}</button>
 <button data-mode="background" aria-pressed="${bg}">${tr("Фоновое окно", "Background")}</button></div>` +
    infoList([
      [
        "",
        tr("Подготовь клиент Roblox", "Prepare Roblox"),
        bg
          ? tr(
            "Установи Nightcap через Flatpak. Для фонового окна на X11 нужен Xephyr, на Wayland — Xwayland. В обоих случаях требуется XTEST.",
            "Install Nightcap from Flatpak. Background mode uses Xephyr on X11 or Xwayland on Wayland. Both require XTEST.",
          )
          : tr(
            "Подойдёт Nightcap из Flatpak, а также нативный Nightcap. Выбери английский язык игры и английскую раскладку.",
            "Use Nightcap from Flatpak, or native Nightcap. Set the game language and keyboard layout to English.",
          ),
      ],
      [
        "",
        tr("Настрой подключение", "Set up the connection"),
        bg
          ? tr(
            "В разделе «Подключение» включи «Играть в отдельном окне». Нажми «Открыть Nightcap». Войди в Sol’s RNG с английским интерфейсом.",
            "Under Connection, enable Play in a separate window. Click Open Nightcap. Join Sol’s RNG with the game language set to English.",
          )
          : tr(
            "В разделе «Подключение» оставь для рабочего окружения «Авто». Открой Nightcap из макроса и войди в Sol’s RNG.",
            "Under Connection, leave Desktop on Auto. Launch Nightcap from NLMacro and join Sol’s RNG.",
          ),
      ],
      [
        "",
        tr("Запусти сеанс", "Start a session"),
        bg
          ? tr(
            "Выбери «Профили → Наблюдение» и нажми «Запустить». Оставь окно игры открытым. Можно переключаться между приложениями.",
            "Choose Profiles → Monitoring and click Start. Keep the game open. You can now switch to other apps.",
          )
          : tr(
            "Сначала выбери «Профили → Наблюдение» и нажми «Запустить». Затем проверь игровые действия по одному. Для них окно игры должно оставаться на переднем плане.",
            "Start with Profiles → Monitoring and click Start. Then try game actions one at a time. Keep the game in the foreground for those actions.",
          ),
      ],
    ], true) + foot(`<button class="action" data-go="faq">${icon("help")}FAQ</button>`);
}
function news() {
  page.innerHTML = `<p class="intro">${
    tr(
      release.version.replace("-beta-", " Beta ") + " • В разработке · рыбалка при 2496 × 1664, ночные сценарии, покупки у Jester, расход последнего Drive и управление с телефона. Проверь их перед долгим запуском. Для фонового режима, прокси и Auto Rejoin нужен Nightcap Flatpak.",
      release.version.replace("-beta-", " Beta ") + " • In development · fishing at 2496 × 1664, overnight scenarios, Jester purchases, using the last Drive and phone control. Check them before a long run. Background mode, proxy support and Auto Rejoin require Nightcap Flatpak.",
    )
  }</p>` + infoList([
    ...(release.version === "0.2.2" ? [[
      "spark",
      tr("Катсцены аур", "Aura cutscenes"),
      tr(
        "Когда макрос замечает катсцену, он отпускает клавиши движения и ждёт возвращения интерфейса. Он не нажимает Skip или Equip. Если управление не вернулось за 45 секунд, ввод останавливается.",
        "When the macro detects a cutscene, it releases movement keys and waits for the controls to return. It never presses Skip or Equip during the cutscene. If the controls stay hidden for 45 seconds, input stops.",
      ),
    ], [
      "refresh",
      tr("Расписание Biome Selector", "Biome Selector schedule"),
      tr(
        "0 означает первую возможность после запуска. Если на экране видна перезарядка, макрос откладывает попытку до выбора Drive. Для смены на 30-й минуте следующую можно назначить с 90-й.",
        "0 means the first opportunity after launch. If a cooldown is visible, the macro waits before selecting a Drive. If you schedule a change at minute 30, the next one can start at minute 90 or later.",
      ),
    ], [
      "spark",
      tr("Зимний режим Biome Selector", "Biome Selector winter mode"),
      tr(
        "Во время XMAS включи зимний режим в разделе «Биомы». Сними защиту SNOWY и убери его из целей. После события отключи зимний режим. По умолчанию макрос ждёт NORMAL.",
        "During XMAS, enable winter mode in Biomes. Remove the SNOWY hold and any SNOWY targets. Turn winter mode off after the event. By default the macro waits for NORMAL.",
      ),
    ]] : []),
    [
      "spark",
      tr("Сценарии и торговцы", "Scenarios and merchants"),
      tr(
        "Сохраняй цепочки действий с остановкой по часам. Добавь отдельную продажу у Flarg, доску и Memory Match. Экспериментальный Merchant Teleporter требует отдельного разрешения.",
        "Save sequences with a clock deadline. Add a sale at Flarg, a board visit and Memory Match. Experimental Merchant Teleporter requires separate permission.",
      ),
    ],
    [
      "refresh",
      tr("Auto Pop и управление", "Auto Pop and controls"),
      tr(
        "После Auto Pop макрос проверяет, можно ли продолжить рыбалку на месте. Команда /stats показывает доход, расход и итог FP. После потери связи с личным ботом разреши запуск заново на ПК.",
        "After Auto Pop the macro checks whether it can keep fishing in place. Use /stats for revenue, spending and net FP. Re-enable Start on the PC if your personal bot loses its connection.",
      ),
    ],
    [
      "screen",
      release.version.includes("-beta-")
        ? tr("Обновление с Beta 2, 3, 4 и 5", "Updating from Beta 2, 3, 4 and 5")
        : tr("Обновление с 0.2.0, 0.2.1 и Beta 2, 3, 4, 5 и 6", "Updating from 0.2.0, 0.2.1 and Beta 2, 3, 4, 5 and 6"),
      tr(
        "Закрой прежнюю версию и выбери «Обновить и открыть». Сохранятся ярлык, профили, калибровка и история. Проверь разрешённые действия. Маршруты Resonance и Auto Chalice остаются экспериментальными.",
        "Close the previous version and select Update and open. Your shortcut, presets, calibration and history stay in place. Review enabled actions. Resonance and Auto Chalice routes remain experimental.",
      ),
    ],
  ]) +
    foot(
      `<button class="action" data-help="5">${icon("flask")}${
        tr("Настройки прошлой версии", "Previous settings")
      }</button>`,
    );
}
function faq() {
  const items = [
    [tr("Какие клиенты можно запускать из NLMacro?", "Which clients can NLMacro launch?"), clientHelp()],
    [
      tr("Нужны ли Python, FUSE или sudo?", "Do I need Python, FUSE or sudo?"),
      tr(
        "Для окна нужны системный Python 3.11 или новее с PyGObject, GTK и WebKitGTK. Макрос и модели OCR входят в AppImage. Если FUSE недоступен, файл распакуется автоматически. Запускай от обычного пользователя.",
        "The window needs system Python 3.11 or newer with PyGObject, GTK and WebKitGTK. The macro and OCR models are bundled. The AppImage extracts automatically if FUSE is unavailable. Run it as a regular user.",
      ),
    ],
    [
      tr("Как настроить ввод с клавиатуры и мыши?", "How do I enable keyboard and mouse input?"),
      tr(
        "На X11 и XWayland проверь DISPLAY и расширение XTEST. В режиме Hyprland нужен доступ к /dev/uinput. Выполни шаги из инструкции или выбери XWayland в «Подключении» и заново открой игру через макрос.",
        "On X11 and XWayland, check DISPLAY and the XTEST extension. Native Hyprland needs access to /dev/uinput. Follow the guide or select XWayland under Connection and relaunch the game from NLMacro.",
      ),
    ],
    [
      tr("Почему курсор промахивается?", "Why are clicks missing their targets?"),
      tr(
        "Проверь язык игры и раскладку. Для обоих выбери английский. Попробуй размер окна Roblox 1920 × 1080 и масштаб экрана 100 %. Нажми «Диагностика» и за пять секунд вернись в игру.",
        "Use English for the game and keyboard. Try a 1920 × 1080 Roblox window with 100% display scaling. Click Diagnostics and return to the game within five seconds.",
      ),
    ],
    [
      tr("Можно ли свернуть игру?", "Can I minimize the game?"),
      tr(
        "При сворачивании игра может перестать отрисовываться. Для работы в других приложениях используй фоновое окно и оставь его открытым. В обычном режиме игра должна оставаться на переднем плане.",
        "Minimizing can stop rendering. To use other apps, keep the background window open. In foreground mode the game needs focus.",
      ),
    ],
    [
      tr("Что будет с настройками прошлой версии?", "What happens to my previous settings?"),
      tr(
        "NL Setup обновляет версию начиная с Beta 2 и сохраняет настройки, включая разрешённые покупки и расход предметов. Stable 0.1.5 и Beta 1 остаются отдельными приложениями.",
        "NL Setup updates Beta 2 and later and keeps your settings, including purchases and item use you enabled. Stable 0.1.5 and Beta 1 remain separate.",
      ),
    ],
    [
      tr("Где найти NLMacro после установки?", "Where will I find NLMacro?"),
      tr(
        `В меню приложений выбери NLMacro ${release.version}. Прежний ярлык обновится на месте.`,
        `Select NLMacro ${release.version} in the app menu. Your previous shortcut updates in place.`,
      ),
    ],
  ];
  page.innerHTML = '<div class="group">' + items.map(([q, a], i) => {
    const open = i === state.faq;
    const extra = i === 2
      ? `<code id="nl-manual" class="url"></code>${
        copyButton("manual", tr("Скопировать ссылку на инструкцию", "Copy permissions guide link"))
      }`
      : "";
    return `<div class="unit"><button class="row question" data-qa="${i}" aria-expanded="${open}" aria-controls="nl-a${i}">${q}${
      icon("down", "chev")
    }</button><div class="more answer" id="nl-a${i}" ${open ? "" : "hidden"}>${a}${extra}</div></div>`;
  }).join("") + "</div>" +
    foot(`<button class="action" data-go="support">${icon("chat")}${tr("Поддержка", "Support")}</button>`);
  $("#nl-manual").textContent = links.manual;
}
function support() {
  const cards = [
    [
      "discord",
      "chat",
      "Discord",
      tr(
        "Вопросы по настройке и тестовым версиям можно задать на сервере NLMacro.",
        "Ask about setup or testing in the NLMacro community.",
      ),
    ],
    [
      "github",
      "code",
      "GitHub",
      tr(
        "На странице проекта доступны документация и публичные выпуски NLMacro.",
        "The project page has documentation and public NLMacro releases.",
      ),
    ],
  ];
  page.innerHTML =
    cards.map(([id, sym, title, desc]) =>
      `<div class="group contact"><div class="cap"><h3>${icon(sym)}${title}</h3>${
        copyButton(id, tr("Копировать ссылку", "Copy link"))
      }</div><p>${desc}</p><code class="url" id="nl-${id}"></code></div>`
    ).join("") +
    `<div class="notice">${icon("info")}<span>${
      tr(
        "Для разбора ошибки укажи версию NLMacro, окружение и клиент Roblox. Скрой ссылки на приватный сервер и вебхуки.",
        "Include your NLMacro version, desktop and Roblox client. Keep private server links and webhook URLs private.",
      )
    }</span></div>` + foot(`<button class="action" data-go="faq">${icon("help")}FAQ</button>`);
  for (const [id] of cards) $("#nl-" + id).textContent = links[id];
}
function show() {
  nav();
  status();
  const home = state.page === "home";
  page.hidden = home;
  $("#nl-home").hidden = !home;
  if (home) {
    checks();
  } else ({ command: displayCommand, guide, news, faq, support })[state.page]();
}
function go(name) {
  globalThis.scrollTo(0, 0);
  state.page = name;
  show();
  const el = name === "home" ? $("#nl-home") : page;
  el.classList.remove("pop");
  void el.offsetWidth;
  el.classList.add("pop");
}
function closeMenus() {
  $$(".menu").forEach((menu) => {
    menu.hidden = true;
    menu.previousElementSibling.setAttribute("aria-expanded", "false");
  });
}
function copied(id) {
  const button = $('[data-copy="' + id + '"]');
  if (!button || button.disabled) return;
  const original = button.innerHTML;
  button.disabled = true;
  button.innerHTML = icon("tick") + tr("Скопировано", "Copied");
  $(".live").textContent = tr("Скопировано", "Copied");
  setTimeout(() => {
    button.innerHTML = original;
    button.disabled = false;
  }, 1750);
}
function refocus(sel, event) {
  if (!event.detail) $(sel)?.focus({ preventScroll: true });
}
app.addEventListener("click", (event) => {
  const b = event.target.closest("button");
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (b.matches(".language")) {
    const menu = b.nextElementSibling, open = menu.hidden;
    closeMenus();
    if (open) {
      menu.hidden = false;
      b.setAttribute("aria-expanded", "true");
    }
    return;
  }
  closeMenus();
  if (d.copy) return post("copy:" + d.copy);
  if (d.go) {
    go(d.go);
    refocus(".navitem[aria-current]", event);
    return;
  }
  if (d.help !== undefined) {
    state.faq = Number(d.help);
    go("faq");
    refocus("[data-qa='" + state.faq + "']", event);
    return;
  }
  if (d.turn) {
    state.theme = d.turn;
    setTheme();
    post("theme:" + state.theme);
  }
  if (d.lang) {
    state.lang = d.lang;
    show();
    post("language:" + d.lang);
    refocus(".language", event);
  }
  if (d.act === "open" && !progress) post("open");
  if (d.act === "install") startInstall();
  if (d.act === "cancel") {
    stopping = true;
    status();
    post("cancel");
  }
  if (d.act === "refresh") recheck();
  if (d.mode) {
    state.mode = d.mode;
    guide();
    refocus("[data-mode='" + d.mode + "']", event);
  }
  if (d.qa !== undefined) {
    state.faq = state.faq === Number(d.qa) ? -1 : Number(d.qa);
    $$("[data-qa]").forEach((el) => {
      const yes = Number(el.dataset.qa) === state.faq;
      el.setAttribute("aria-expanded", yes);
      el.nextElementSibling.hidden = !yes;
    });
  }
  if (d.row !== undefined) {
    state.row = state.row === Number(d.row) ? -1 : Number(d.row);
    $$("[data-row]").forEach((el) => {
      const yes = Number(el.dataset.row) === state.row;
      el.setAttribute("aria-expanded", yes);
      el.nextElementSibling.hidden = !yes;
    });
  }
});
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest("[data-pop]")) closeMenus();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    const menu = $(".menu:not([hidden])");
    if (menu) {
      menu.previousElementSibling.focus();
      closeMenus();
    } else if (state.page === "command") go("home");
  }
});
app.addEventListener("focusout", (e) => {
  if (e.target.closest("[data-pop]") && e.relatedTarget && !e.relatedTarget.closest("[data-pop]")) closeMenus();
});
sky();
nav();
recheck();
