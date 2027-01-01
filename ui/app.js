(() => {
  const root = document.getElementById("nlm"),
    q = (s) => root.querySelector(s),
    icon = (n) => '<i data-lucide="' + n + '"></i>';
  const pages = {
    Сеанс: "activity",
    Макрос: "fish",
    Сценарии: "workflow",
    Ауры: "sparkles",
    Зелья: "flask-conical",
    Квесты: "scroll-text",
    Биомы: "mountain",
    Уведомления: "bell",
    Телефон: "smartphone",
    Профили: "layers",
    Статистика: "chart-no-axes-column",
    Журнал: "logs",
    Подключение: "monitor",
  };
  q("nav").innerHTML = Object.entries(pages)
    .map(
      ([p, i]) => '<button data-page="' + p + '">' + icon(i) + p + "</button>",
    )
    .join("");
  const config = {
    page: "Сеанс",
    running: false,
    limit: 25,
    theme: "dark",
    on: [],
  };
  Object.assign(config, {
    size: "Авто",
    report: "30 мин",
    period: "За всё время",
    layout: "QWERTY",
    engine: "evdev",
  });
  const quests = {
    "Охота за аурами": ["Basic", "Epic", "Unique", "Legendary", "Mythic"].map(
      (x) => x + " Hunt",
    ),
    "Прорыв в биоме": [
      "Windy",
      "Snowy",
      "Rainy",
      "Sandstorm",
      "Hell",
      "Starfall",
      "Corruption",
      "Null",
      "Heaven",
    ].map((x) => x + " Breakthrough"),
    Медитация: ["Meditation I", "Meditation II"],
    Рыбалка: [
      "River Angler",
      "Minnow Rookie",
      "Deep-Sea Hunter",
      "Legendary Fisher",
    ],
    Доставка: ["I", "II", "III", "IV", "V"].map((x) => "Delivery " + x),
    Резонанс: [
      "Wind",
      "Frost",
      "Sea",
      "Sand",
      "Flame",
      "Star",
      "Darkness",
      "Corruption",
    ].map((x) => "Resonance of " + x),
    "Охота на игроков": ["Player Hunt"],
    Клевер: ["A symbol of luck"],
    Джестер: ["Finding a person"],
  };
  const kinds = Object.keys(quests),
    titles = Object.values(quests).flat(),
    holds = [
      "Normal",
      "Windy",
      "Rainy",
      "Snowy",
      "Sand Storm",
      "Hell",
      "Starfall",
      "Corruption",
      "Null",
      "Heaven",
    ];
  const switches = [
    "Рыбалка и автопродажа",
    "Проверять Memory Match раз в час",
    "Принимать задания",
    "Забирать награды",
    "Biome Randomizer",
    "Strange Controller",
    "Anti-AFK",
  ];
  const difficulties = Array.from({ length: 5 }, (_, i) => "★".repeat(i + 1));
  const fishingGoals = {
    "River Angler": "★ Поймать 5 обычных рыб",
    "Minnow Rookie": "★★ Выловить 5 предметов мусора",
    "Deep-Sea Hunter": "★★★ Поймать 5 необычных рыб",
    "Legendary Fisher": "★★★★ Поймать 5 редких рыб",
  };
  const gameKeys = [
    ...switches,
    "VIP-маршрут",
    "Продать рыбу при старте",
    "Снять ауру один раз за сеанс",
    ...kinds,
    ...holds,
    ...difficulties,
    "Ловить без перерывов до продажи",
  ];
  function maxCatches(enabled = (key) => s.on.includes(key)) {
    return enabled(switches[0]) && switches.slice(1, 6).some(enabled) &&
      !enabled("Ловить без перерывов до продажи") ? 45 : Number.MAX_SAFE_INTEGER;
  }
  const catchTarget = () => Math.min(s.limit, maxCatches());
  function catchHint() {
    return maxCatches() === 45
      ? "С проверками во время рыбалки — до 45 уловов. Для длинной серии включи «Ловить без перерывов до продажи». 0 — при полной сумке."
      : "0 — продавать при полной сумке";
  }
  const presets = {
    Наблюдение: [],
    "Anti-AFK": [6],
    Рыбалка: [0, 6],
    Квесты: [2, 6],
    "Memory Match": [1, 6],
  };
  Object.assign(config, {
    jump: 60,
    species: 0,
    port: 2080,
    desktop: "auto",
    speed: "1.0×",
    language: "Русский",
    kind: kinds[0],
    skip: [],
    profiles: [],
    filter: "Сначала частые",
    profile: "",
  });
  let editing = false,
    confirming = "",
    message = "",
    draft = "",
    selected = -1;
  const esc = (x) =>
    String(x)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  const btn = (a, t, c = "action") =>
    '<button class="' + c + '" data-act="' + a + '">' + t + "</button>";
  const hint = (t) => '<div class="hint">' + t + "</div>",
    head = (t) => '<h2 class="heading">' + t + "</h2>";
  const num = (name, key, min, help = "", max = Number.MAX_SAFE_INTEGER) =>
    '<label class="row"><span>' +
    name +
    "<small>" +
    help +
    '</small></span><input aria-label="' +
    name +
    '" type="number" inputmode="numeric" min="' +
    min +
    '" max="' +
    max +
    '" required step="1" data-number="' +
    key +
    '" value="' +
    (key === "limit" ? catchTarget() : s[key]) +
    '"></label>';
  const check = (n, help = "") =>
    '<label class="row"><span>' +
    n + (help ? "<small>" + help + "</small>" : "") +
    '</span><input type="checkbox" role="switch" data-key="' +
    n +
    '" ' +
    (s.on.includes(n) ? "checked" : "") +
    "></label>";
  const grid = (a) =>
    box('<div class="columns">' + a.map(n => check(n)).join("") + "</div>");
  const pack = () => [
    s.limit,
    s.jump,
    s.species,
    gameKeys.map((k) => +s.on.includes(k)).join(""),
    titles.map((k) => +s.skip.includes(k)).join(""),
  ];
  function unpack([limit, jump, species, flags, skips]) {
    Object.assign(s, {
      limit,
      jump,
      species,
      skip: titles.filter((_, i) => skips[i] === "1"),
    });
    gameKeys.forEach((k, i) => toggle(k, flags[i] === "1"));
  }
  const invalidQuest = () =>
    s.on.includes("Принимать задания") && !kinds.some((k) => s.on.includes(k));
  function profileSummary([limit, jump, species, flags, skips]) {
    const enabled = (key) => flags[gameKeys.indexOf(key)] === "1";
    const actions = switches.filter(enabled);
    const details = [];
    if (enabled(switches[0])) {
      const target = Math.min(limit, maxCatches(enabled));
      details.push(target ? text("Уловов до продажи", "Catches before sale") + " " + target :
        text("Продажа при полной сумке", "Sell when the bag is full"));
      if (species) details.push(text("Видов за продажу", "Species per sale") + " " + species);
    }
    if (enabled("Anti-AFK"))
      details.push(text("Интервал прыжков", "Jump interval") + " " + jump + text(" с", " s"));
    if (enabled("Принимать задания") && skips.includes("1"))
      details.push(text("Исключено заданий", "Excluded quests") + " " + skips.replaceAll("0", "").length);
    return "<small>" + (actions.join(" · ") || "Наблюдение") + "</small>" +
      (details.length ? "<small>" + esc(details.join(" · ")) + "</small>" : "");
  }
  function profileRow([name, data], i) {
    const action = (id, label, danger = false) =>
      '<button class="action' + (danger ? ' profile-danger' : '') + '" data-act="' + id +
      '" translate="no" aria-label="' + esc(label + " · " + name) + '">' + esc(label) + "</button>";
    const tools = selected === i && confirming
      ? (confirming === "remove"
          ? action("yes", text("Подтвердить удаление", "Confirm deletion"), true)
          : action("yes", text("Заменить настройки", "Replace settings"))) +
        action("cancel", text("Отмена", "Cancel"))
      : action("load" + i, text("Загрузить", "Load")) +
        action("update" + i, text("Обновить", "Update")) +
        action("remove" + i, text("Удалить", "Delete"));
    return '<div class="row flexrow profile-row"><span class="profile-info"><strong translate="no">' +
      esc(name) + "</strong>" + profileSummary(data) + '</span><div class="tools profile-actions">' +
      tools + "</div></div>";
  }
  function focusProfile(action) {
    // A deleted row may have been the last one in the list.
    const target = content.querySelector('[data-act="' + action + '"]') ||
      content.querySelector('[data-act="load' + (s.profiles.length - 1) + '"]') ||
      content.querySelector('[data-act="new"]');
    target?.focus();
  }
  function profiles() {
    const extras = ext.active();
    return (
      head("Быстрый выбор") +
      '<div class="tools">' +
      Object.keys(presets)
        .map((p, i) => {
          const active = !extras.length && switches.every(
            (k, j) => s.on.includes(k) === presets[p].includes(j),
          );
          return '<button class="' + (active ? "chosen" : "action") + '" data-act="preset' +
            i + '" aria-pressed="' + active + '">' + p + "</button>";
        })
        .join("") +
      "</div>" +
      hint(
        "Наблюдение работает без игрового ввода. Остальные режимы включают Anti-AFK.",
      ) +
      head("Свои профили · " + s.profiles.length + " из 30") +
      box(
        '<div class="summary"><strong>Текущие настройки</strong>' + profileSummary(pack()) +
          (extras.length ? '<small class="profile-extras">' +
            text("В профиль не входят", "Not saved in this profile") + " · " + esc(extras.join(" · ")) +
            "</small><small>" + text("При выборе режима или профиля эти функции отключатся",
              "Selecting a preset or loading a profile turns these features off") + "</small>" : "") +
          "</div>",
      ) +
      (editing
        ? '<div class="tools profile-create"><label for="newName">Название профиля</label>' +
          '<input type="text" id="newName" maxlength="30" value="' +
          esc(draft) +
          '">' +
          btn("create", "Сохранить", "primary") +
          btn("cancel", "Отмена") +
          "</div>"
        : '<div class="tools">' +
          btn("new", icon("plus") + "Создать профиль", "primary") +
          "</div>") +
      (s.profiles.length ? box(s.profiles.map(profileRow).join("")) : "") +
      hint(
        "Профиль хранит игровые настройки и исключения. Язык, подключение и Discord остаются общими.",
      )
    );
  }
  let s = { ...config };
  const box = (x) => '<div class="box">' + x + "</div>",
    group = (t, a) =>
      head(t) +
      box(
        a
          .map(
            (n) =>
              '<label class="row"><span>' +
              n +
              '</span><input type="checkbox" role="switch" data-key="' +
              n +
              '" ' +
              (s.on.includes(n) ? "checked" : "") +
              "></label>",
          )
          .join(""),
      );
  const pick = (label, key, list, names = {}) =>
    '<label class="row"><span>' +
    label +
    '</span><select data-select="' +
    key +
    '">' +
    list
      .map(
        (x) =>
          '<option value="' + esc(x) + '" ' + (s[key] == x ? "selected" : "") + ">" +
          esc(names[x] ?? x) + "</option>",
      )
      .join("") +
    "</select></label>";
  const links = ["", "", ""];
  const secret = (i, name) =>
    '<div class="row flexrow"><span id="secretLabel' + i + '">' +
    name +
    '</span><input aria-label="' +
    name +
    '" type="password" autocomplete="off" placeholder="URL" data-secret="' +
    i +
    '" value="' +
    esc(links[i]) +
    '">' +
    (i < 2 ? '<button class="action" data-act="test' + i + '" aria-describedby="secretLabel' +
      i + '">Проверить</button>' : "") +
    "</div>";
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const fields = [
    ...gameKeys,
    "Отправлять в Discord",
    "Начало биома",
    "Окончание биома",
    "Появление Mari",
    "Появление Rin",
    "Появление Jester",
    "Запуск и остановка",
    "Использование Biome Randomizer",
    "Использование Strange Controller",
    "Краш-лог без личных данных",
    "Читать чат для уведомлений (OCR)",
    "Этапы работы макроса",
    "Снимки этапов на диске",
    "Квесты и награды",
    "Результат Memory Match",
    "Возвращение в игру",
    "Итоги сеанса",
    "Сохранять статистику на этом ПК",
  ];
  const ids =
    "fishing memory_match quest_board quest_claim biome_randomizer strange_controller anti_afk vip sell_on_start unequip_once quest_aura quest_biome quest_meditation quest_fishing quest_delivery quest_resonance quest_player quest_clovers quest_jester hold_normal hold_windy hold_rainy hold_snowy hold_sand_storm hold_hell hold_starfall hold_corruption hold_null hold_heaven skip_stars_1 skip_stars_2 skip_stars_3 skip_stars_4 skip_stars_5 finish_batch discord notify_biome_start notify_biome_end notify_mari notify_rin notify_jester notify_status notify_br notify_sc notify_crash merchant_chat_ocr notify_stages capture_stages notify_quests notify_memory notify_rejoin notify_summary record_stats".split(
      " ",
    );
  let desktop = {modes: {auto: "Авто"}, session: "—", backends: {}};
  function environmentSettings() {
    const background = live.background || s.on.includes("Играть в отдельном окне");
    const backend = desktop.backends[s.desktop];
    const path = background ? desktop.background : backend;
    const help = background
      ? ext.text("В фоновом окне используется XTEST без SOCKS5.", "Background mode uses XTEST without SOCKS5.")
      : backend === "XWayland"
        ? ext.text("Открой игру через NLMacro, чтобы она использовала XWayland.",
                   "Launch the game from NLMacro to use XWayland.")
        : "";
    return head("Окружение и ввод") +
      box(pick("Рабочее окружение", "desktop", Object.keys(desktop.modes), desktop.modes) +
        pick("Раскладка", "layout", ["QWERTY", "QWERTZ"]) +
        (path === "Hyprland" ? pick("Клики Hyprland", "engine", ["evdev", "ydotool"]) : "") +
        pick("Темп ПК", "speed", paceOptions)) +
      hint('<span id="desktopStatus">' + ext.text("Сеанс", "Session") + " · " +
        esc(desktop.session) + " → " + esc(path || "—") + "</span>" + (help ? "<br>" + help : ""));
  }
  const reports = {
    "Выкл.": 0,
    "15 мин": 15,
    "30 мин": 30,
    "1 ч": 60,
    "2 ч": 120,
  };
  const reverse = (o, v) => Object.keys(o).find((k) => o[k] === v);
  const post = (data) =>
    window.webkit.messageHandlers.nlmacro.postMessage(JSON.stringify(data));
  const text = (ru, en) => s.language === "English" ? en : ru;
  const preview = (ru, en, controls) =>
    '<div class="dev-note" role="note" translate="no" data-for="' + esc(controls) + '"><strong>' +
    text("В разработке", "In development") + '</strong> · ' + esc(text(ru, en)) + '</div>';
  const studio = scenarioStudio({preview, post, esc, icon, text, draw, q});
  let phone = {}, openStudio = location.hash === "#scenarios";
  const calibration = calibrationDialog(q("#calibration"), post);
  const paceLabels = {
    aura: "Экипировка и снятие ауры",
    memory: "Memory Match",
    board: "Проверка квестов",
    fishing: "Рыбалка и маршрут к воде",
    sale: "Маршрут к Flarg и продажа",
    controllers: "Контроллеры биомов",
  };
  const paceOptions = Array.from({ length: 16 }, (_, i) => ((i + 5) / 10).toFixed(1) + "×");
  const paceDefault = "Общий темп";
  let paceExpanded = false;
  function paceSettings() {
    return '<div class="tools">' +
      btn("action-paces", paceExpanded ? "Скрыть скорость действий" : "Скорость действий") +
      "</div>" +
      (paceExpanded
        ? box(Object.entries(paceLabels).map(([key, label]) =>
            pick(label, "pace_" + key, [paceDefault, ...paceOptions])).join("")) +
          hint("Темп меняет паузы интерфейса и движение мыши. Маршруты и игровые таймеры сохраняют свои интервалы.")
        : "");
  }
  for (const key of Object.keys(paceLabels)) s["pace_" + key] = paceDefault;
  const ext = seasonControls({preview, head, hint, box, btn, esc});
  let stage = 0, rewards = [], heavenlyOrder, buildLabel = "";
  const updateState = {busy: false, version: null, rollback: false, message: ""};
  function updatePanel() {
    if (stage < 6) return "";
    const u = updateState;
    return head(ext.text("Публичные версии", "Public releases")) +
      (buildLabel ? hint(esc(buildLabel)) : "") +
      (u.busy ? hint(ext.text("Проверяю файлы…", "Checking files…")) :
        '<div class="tools">' + btn("release-check", ext.text("Проверить обновления", "Check for updates")) +
        (u.version ? btn("release-install", ext.text("Установить отдельно", "Install separately") + " · " + esc(u.version)) : "") +
        (u.rollback ? btn("release-rollback", ext.text("Откатить установку", "Roll back install")) : "") +
        "</div>") +
      hint(esc(u.message || ext.text("Отдельная копия AppImage. Текущая версия и её настройки сохранятся.",
                                "Separate AppImage. The current version and its settings are preserved.")));
  }
  function memorySettings() {
    if (!rewards.length) return "";
    const skip = new Set(ext.values.memory_skip.split(",").map(x => x.trim()).filter(Boolean));
    return head(ext.text("Исключения Memory Match", "Memory Match exclusions")) +
      '<details data-fold="rewards"><summary><span>' +
      ext.text("Какие награды пропускать", "Rewards to skip") +
      '</span> · <span id="rewardCount">' + skip.size + '</span></summary>' +
      hint(ext.text("Включи то, что не хочешь собирать. Макрос избегает этих пар, когда уже знает обе карты.",
        "Switch on rewards you don’t want. The macro avoids those pairs once it knows both cards.")) +
      box('<div class="columns">' + rewards.map((name, i) =>
        '<label class="row"><span translate="no">' + esc(name) +
        '</span><input type="checkbox" data-reward="' + i + '"' +
        (skip.has(name) ? ' checked' : '') + '></label>').join("") + '</div>') +
      hint(ext.text("Первое случайное совпадение возможно.", "A first accidental match is possible.")) +
      '</details>';
  }
  function settings() {
    return {
      ...ext.values,
      ...Object.fromEntries(ids.map((id, i) => [id, s.on.includes(fields[i])])),
      language: s.language === "English" ? "en" : "ru",
      theme: s.theme,
      desktop_mode: s.desktop,
      launch_client: "Nightcap",
      pc_speed: parseFloat(s.speed),
      ...Object.fromEntries(Object.keys(paceLabels).map((key) =>
        ["pace_" + key, parseFloat(s["pace_" + key]) || 0])),
      keyboard_layout: s.layout,
      click_engine: s.engine,
      sell_every: s.limit,
      sell_limit: s.species,
      anti_afk_interval: s.jump,
      quest_skip: s.skip.join(","),
      summary_minutes: reports[s.report],
      webhook_url: links[0],
      webhook_url_2: links[1],
      private_server: links[2],
      proxy_port: String(s.port),
    };
  }
  function send(action, extra = {}) {
    post({ action, settings: settings(), ...extra });
  }
  function readSettings(v) {
    Object.assign(s, {
      on: fields.filter((_, i) => v[ids[i]]),
      language: v.language === "en" ? "English" : "Русский",
      theme: v.theme === "light" ? "light" : "dark",
      desktop: Object.hasOwn(desktop.modes, v.desktop_mode) ? v.desktop_mode : "auto",
      speed: v.pc_speed.toFixed(1) + "×",
      layout: v.keyboard_layout,
      engine: v.click_engine,
      limit: v.sell_every,
      species: v.sell_limit,
      jump: v.anti_afk_interval,
      skip: v.quest_skip
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean),
      report: reverse(reports, v.summary_minutes),
      port: Number(v.proxy_port) || 2080,
    });
    for (const key of Object.keys(paceLabels)) {
      const speed = v["pace_" + key];
      s["pace_" + key] = speed ? speed.toFixed(1) + "×" : paceDefault;
    }
    links.splice(0, 3, v.webhook_url, v.webhook_url_2, v.private_server);
  }
  // The controller omits unchanged logs. Other missing fields belong to the
  // current snapshot and must not show values left over from the previous run.
  function snapshot(state, logs = []) {
    return {
      ...state,
      logs: state.logs ?? logs,
      clocks: state.clocks ?? {},
      counts: {...state.counts, net: (state.counts?.points ?? 0) - (state.counts?.spent ?? 0)},
      status: state.status || (state.running ? "Макрос запущен" : "Готов к запуску"),
      biome: state.biome || "—",
      sold: state.sold ?? 0,
      caught: state.caught ?? 0,
      feedback: state.feedback ?? "",
    };
  }
  let live = snapshot({}), report = null;
  const periods = {
    "Последний сеанс": "last", "Последний час": "hour", "Сегодня": "today",
    "За 7 дней": "week", "За 30 дней": "month", "За всё время": "all", "Выбрать даты": "custom",
  };
  const biomeOrders = {"Сначала частые": "seen", "Сначала редкие": "least", "Не встречались": "missing"};
  function requestStats() {
    const period = periods[s.period];
    // The controller uses local calendar days. The window can stay open overnight.
    const now = new Date();
    const today = [now.getFullYear(), now.getMonth() + 1, now.getDate()]
      .map(value => String(value).padStart(2, "0")).join("-");
    if (period === "custom") {
      s.from ??= today;
      s.until ??= today;
    }
    report = null;
    post({
      action: "stats",
      period,
      order: biomeOrders[s.filter],
      since: s.from ?? today,
      until: s.until ?? today,
    });
  }
  function stats() {
    const filters = box(
      pick("Период", "period", Object.keys(periods)) +
        (periods[s.period] === "custom"
          ? ["from", "until"]
              .map(
                (k) =>
                  '<label class="row">' +
                  (k === "from" ? "С" : "По") +
                  '<input style="width:160px" type="date" aria-describedby="statsDates" data-date="' +
                  k +
                  '" value="' +
                  esc(s[k]) +
                  '"></label>',
              )
              .join("") + '<div class="hint" id="statsDates">' +
              ext.text("Обе даты включительно, по местному времени", "Both dates included, in local time") + '</div>'
          : "") +
        pick("Биомы", "filter", Object.keys(biomeOrders)),
    );
    return filters + '<div data-stats-report>' + statsResult() + "</div>" +
      group("Хранение", ["Сохранять статистику на этом ПК"]);
  }
  function statsResult() {
    const status = label => '<div class="hint" role="status">' + label + "</div>";
    if (!report) return status(ext.text("Загружаем статистику…", "Loading statistics…"));
    if (report.error) {
      const errors = [
        ["Укажи обе даты в формате ГГГГ-ММ-ДД.", "Enter both dates as YYYY-MM-DD."],
        ["Дата начала позже даты окончания.", "The start date is after the end date."],
        ["Не удалось прочитать статистику.", "Could not read statistics."],
      ];
      const error = errors.find(pair => pair.includes(report.error));
      const fixDates = periods[s.period] === "custom" && (!s.from || !s.until || s.from > s.until);
      return '<div class="hint" role="alert">' + esc(error ? text(...error) : report.error) + "</div>" +
        (fixDates ? "" : btn("stats-retry", ext.text("Повторить запрос", "Retry")));
    }
    if (!report.runs)
      return status(periods[s.period] === "all" ?
        ext.text("Здесь появятся данные сохранённых сеансов", "Saved sessions will appear here") :
        ext.text("Нет записей за этот период. Выбери другой период.", "No records for this period. Choose another period."));
    const empty = ext.text("За этот период биомы не зафиксированы", "No biomes recorded for this period");
    return (
      '<div class="stats">' +
      report.metrics.concat(report.fp || [])
        .map(
          (v, i) =>
            "<div><small>" +
            ["Время работы", "Уловы", "Уловов в час", "Выручка у Flarg, FP", "Расходы, FP", "Итог, FP", "Продаж без данных FP"][i] +
            "</small><strong>" +
            esc(v) +
            "</strong></div>",
        )
        .join("") +
      "</div>" +
      (report.recent.length ? head("Последние биомы") +
        box('<div class="row">' + esc(report.recent.join(" ← ")) + "</div>") : "") +
      head(s.filter === "Не встречались"
        ? ext.text("Не встречались за этот период", "Not encountered this period")
        : ext.text("Появления биомов", "Biome appearances")) +
      (report.rows.length ? box(report.rows.map(([k, v]) =>
        '<div class="log">' + esc(k) + '<span style="margin-left:auto">' + esc(v) + "</span></div>"
      ).join("")) : status(s.filter === "Не встречались"
        ? ext.text("Все известные биомы встречались за этот период", "All known biomes were encountered this period")
        : empty))
    );
  }
  // Leave the active date field, keyboard focus and the storage switch in place.
  function updateStatsResult() {
    const target = q("#bodyNL [data-stats-report]");
    if (!target) return;
    target.innerHTML = statsResult();
    localize(target);
  }
  function detailsStats() {
    const c = live.counts;
    return box(
      '<div class="schedule">' +
        Object.entries({
          "Уловов в час": live.clocks.rate ?? "—",
          Срывы: c.failed,
          "Выручка у Flarg, FP": c.points,
          "Расходы, FP": c.spent,
          "Итог, FP": c.net,
          "Продаж без данных FP": c.unpriced,
          "Собрано наград": c.claimed,
          "Принято заданий": c.accepted,
          "Найдено пар": c.memory,
          "Проверки доски": c.board,
          "Уловы без подтверждения": c.uncertain,
        })
          .map(
            ([k, v], i) => "<div>" + k +
              (i === 0 ? '<span data-clock="rate">' : '<span data-count data-live="' +
                ["failed","points","spent","net","unpriced","claimed","accepted","memory","board","uncertain"][i - 1] + '">') +
              esc(v ?? 0) + "</span></div>",
          )
          .join("") +
        "</div>",
    );
  }
  const logLimit = 100;
  const emptyLog = '<div class="row log-empty">Пока нет событий</div>';
  function log(n) {
    return '<div class="' + (n === logLimit ? "box" : "session-events") + '" data-log>' + (
      live.logs
        .slice(0, n)
        .map((x) => '<div class="log" translate="no">' + esc(x) + "</div>")
        .join("") || emptyLog
    ) + "</div>";
  }
  function updateClocks(clocks) {
    if (s.page !== "Сеанс") return;
    for (const node of content.querySelectorAll("[data-clock]")) {
      const key = node.dataset.clock;
      setLiveText(node, clocks[key] ?? (key === "elapsed" ? "00:00:00" : "—"));
    }
  }
  function setLiveText(node, raw) {
    const value = String(raw);
    const text = s.language === "English" ? translate(value) : value;
    if (node.textContent !== text) node.textContent = text;
    if (node.firstChild) originals.set(node.firstChild, value);
  }
  function saleProgress(state) {
    const fish = s.on.includes(switches[0]);
    const target = state.running && Number.isSafeInteger(state.bagTarget) && state.bagTarget > 0
      ? state.bagTarget : catchTarget();
    const bag = Number.isSafeInteger(state.bag) && state.bag > 0 ? state.bag : 0;
    return {fish, target, part: Math.min(bag, target)};
  }
  function saleSegments(target, part) {
    if (target > 50)
      return '<span class="on" style="flex:' + part + '"></span><span style="flex:' +
        (target - part) + '"></span>';
    return Array.from({length: target}, (_, i) =>
      '<span class="' + (i < part ? "on" : "") + '"></span>').join("");
  }
  function updateBag(old) {
    if (old.bag === live.bag && old.bagTarget === live.bagTarget) return true;
    const {fish, target, part} = saleProgress(live);
    if (!fish) return true;
    const before = saleProgress(old);
    if (!target || !before.target) return target === before.target;
    if (target === before.target && before.part === part) return true;
    const bar = content.querySelector(".bar");
    if (!bar || bar.children.length !== (before.target <= 50 ? before.target : 2)) return false;
    setLiveText(content.querySelector("[data-sale-left]"), "До продажи осталось · " + (target - part));
    setLiveText(content.querySelector("[data-sale-count]"), part + " / " + target);
    bar.setAttribute("aria-valuenow", part);
    if (target !== before.target) {
      bar.setAttribute("aria-valuemax", target);
      bar.innerHTML = saleSegments(target, part);
    } else if (target <= 50) {
      for (let i = Math.min(before.part, part); i < Math.max(before.part, part); i++)
        bar.children[i].classList.toggle("on", i < part);
    } else {
      bar.children[0].style.flex = String(part);
      bar.children[1].style.flex = String(target - part);
    }
    return true;
  }
  const boardSummary = () => "За этот сеанс · На доске " + (live.slots ?? "—") + " из 3";
  function sceneContents() {
    if (live.biome === "—")
      return '<b data-live="status">' + esc(live.status) + '</b><div class="status idle">Биом пока неизвестен</div>';
    return '<b data-live="biome">' + esc(live.biome) + '</b><div class="status' +
      (s.running ? "" : " idle") + '"><span data-live="status">' + esc(live.status) +
      '</span><span>В биоме <span data-clock="biome">' + esc(live.clocks.biome || "—") + '</span></span></div>';
  }
  // Keep the log, focus and open details attached while counters change.
  function updateLive(old) {
    const session = s.page === "Сеанс";
    if ((!session && s.page !== "Журнал") || lastPage !== s.page ||
        old.running !== live.running || old.busy !== live.busy ||
        old.background !== live.background) return false;
    if (session && (Boolean(old.performance) !== Boolean(live.performance) ||
        Boolean(old.clocks.stop) !== Boolean(live.clocks.stop) ||
        JSON.stringify(old.grail) !== JSON.stringify(live.grail) || !updateBag(old))) return false;
    if (session && (old.biome === "—") !== (live.biome === "—")) {
      const scene = content.querySelector(".scene");
      scene.innerHTML = sceneContents();
      localize(scene);
    }
    if (session && old.slots !== live.slots)
      setLiveText(content.querySelector("[data-board-summary]"), boardSummary());
    if (old.feedback !== live.feedback) setLiveText(q("#notice"), message || "");
    if (old.logs !== live.logs) {
      const rows = content.querySelector("[data-log]");
      if (!rows) return false;
      const entries = live.logs.slice(0, session ? 3 : logLimit);
      if (entries.length) {
        if (!rows.firstElementChild?.classList.contains("log")) rows.replaceChildren();
        while (rows.children.length > entries.length) rows.lastElementChild.remove();
        entries.forEach((value, i) => {
          let row = rows.children[i];
          if (!row) {
            row = document.createElement("div");
            row.className = "log";
            row.setAttribute("translate", "no");
            rows.append(row);
          }
          if (row.textContent !== value) row.textContent = value;
        });
      } else if (old.logs.length) {
        rows.innerHTML = emptyLog;
        localize(rows);
      }
    }
    if (session) {
      for (const node of content.querySelectorAll("[data-live]")) {
        const key = node.dataset.live;
        // The tray's live.failed flag is separate from the number of lost catches.
        const source = node.hasAttribute("data-count") ? live.counts : live;
        setLiveText(node, key === "aura" ? live.aura || "—" : source[key] ?? 0);
      }
      updateClocks(live.clocks);
    }
    return true;
  }
  let nativeNotify = false;
  window.receive = (data) => {
    if (data.studio || data.scenarioRun) {
      studio.receive(data);
      if (s.page === "Сценарии") draw();
      return;
    }
    if (data.phone) {
      phone = data.phone;
      if (s.page === "Телефон") draw();
      return;
    }
    if (data.native) {
      nativeNotify = !!data.native.notify;
      if (s.page === "Подключение") draw();
      return;
    }
    if (data.calibration) {
      calibration.update(data.calibration);
      return;
    }
    if (data.appearance) {
      s.theme = data.appearance.theme === "light" ? "light" : "dark";
      s.language = data.appearance.language === "en" ? "English" : "Русский";
      send("language");
      draw();
      return;
    }
    if (data.clocks) {
      live.clocks = data.clocks;
      updateClocks(data.clocks);
      return;
    }
    if (data.settings) {
      stage = data.stage;
      heavenlyOrder = data.heavenly_order;
      desktop = data.desktop || desktop;
      rewards = data.rewards || [];
      const version = data.version || "0.1.6-beta-" + data.beta;
      const badge = version + (data.revision ? " · " + data.revision : "");
      buildLabel = "NLMacro " + badge;
      root.style.setProperty("--beta-version", JSON.stringify(badge));
      q('[data-page="Зелья"]').hidden = stage < 4;
      for (const page of ["Сценарии", "Телефон"]) q('nav [data-page="' + page + '"]').hidden = stage < 6;
      for (const k of data.features) ext.values[k] = data.settings[k];
      ext.plans.load(data.catalog);
      readSettings(data.settings);
      if (openStudio && stage >= 6) {
        openStudio = false;
        s.page = "Сценарии";
        studio.open();
      }
    }
    const profileFocus = data.profiles && s.page === "Профили" && document.activeElement?.dataset.act;
    if (data.profiles)
      s.profiles = Object.entries(data.profiles).map(([name, v]) => [
        name,
        [
          v.sell_every,
          v.anti_afk_interval,
          v.sell_limit,
          gameKeys.map((_, i) => +v[ids[i]]).join(""),
          titles
            .map(
              (t) =>
                +v.quest_skip
                  .split(",")
                  .map((x) => x.trim())
                  .includes(t),
            )
            .join(""),
        ],
      ]);
    if (data.updates) Object.assign(updateState, data.updates);
    if (data.stats) {
      report = data.stats;
      if (Object.keys(data).length === 1) return updateStatsResult();
    }
    if (data.error || data.notice) message = data.error || data.notice;
    if (data.live) {
      const old = live;
      live = snapshot(data.live, old.logs);
      s.running = live.running;
      if (old.feedback !== live.feedback) message = live.feedback;
      if (
        !["Сеанс", "Журнал"].includes(s.page) &&
        old.running === live.running &&
        old.busy === live.busy && old.background === live.background
      ) {
        q("#notice").textContent = message;
        localize(q("#notice"));
        return;
      }
      if (updateLive(old)) return;
    }
    draw();
    if (profileFocus) focusProfile(profileFocus);
    if (data.notice || data.error) q("#notice")?.scrollIntoView({block: "nearest"});
  };

  const nav = q("nav"), sectionDialog = q("#sectionDialog");
  const content = q("#bodyNL");
  let lastPage = "";
  function revealSection() {
    nav.querySelector('[aria-current="page"]')?.scrollIntoView({block:"nearest",inline:"nearest"});
  }
  new ResizeObserver(() => {
    if (sectionDialog.open && !q("#sections").getClientRects().length) {
      sectionDialog.close();
      nav.querySelector('[aria-current="page"]')?.focus();
    }
    revealSection();
  }).observe(nav);

  function openSections() {
    // The full list uses the same visibility rules and order as the desktop sidebar.
    q(".section-list").innerHTML = [...nav.querySelectorAll("button:not([hidden])")].map(b =>
      '<button data-jump="' + b.dataset.page + '" aria-current="' + b.getAttribute("aria-current") +
      '">' + icon(pages[b.dataset.page]) + b.dataset.page + '</button>').join("");
    localize(sectionDialog);
    drawIcons();
    q("#sections").focus({preventScroll:true});
    sectionDialog.showModal();
    sectionDialog.querySelector('[aria-current="page"]')?.focus();
  }
  function drawIcons() {
    globalThis.lucide?.createIcons({attrs:{width:16, height:16, "aria-hidden":"true"}});
  }

  // Rebuild only for structural changes. Keep focus on the same form control
  // if a controller reply refreshes the form while it is being edited.
  function renderSections(html) {
    const changed = lastPage !== s.page;
    const active = document.activeElement;
    let focusKey = "";
    if (!changed && content.contains(active) && !active.closest(".studio")) {
      const field = ["data-number","data-key","data-select","data-season","data-amount",
        "data-reward","data-skip","data-offering","data-date","data-pick","data-secret",
        "data-act","data-plan","data-page"].find(k => active.hasAttribute(k));
      if (field) focusKey = '[' + field + '="' + CSS.escape(active.getAttribute(field)) + '"]';
      else if (active.id) focusKey = '#' + CSS.escape(active.id);
      else if (active.matches("summary")) {
        const name = active.closest("details").dataset.fold;
        focusKey = name ? 'details[data-fold="' + CSS.escape(name) + '"] > summary' : "details:not([data-fold]) > summary";
      }
    }
    const selection = focusKey && active.selectionStart != null
      ? [active.selectionStart, active.selectionEnd] : null;
    // A redraw (quantity, language or live status) must not replace an
    // invalid draft with the previous price, budget or timer and allow Start.
    const invalid = changed ? [] : [...content.querySelectorAll("input:invalid")].map(el => {
      const field = ["data-amount", "data-season", "data-number"].find(k => el.hasAttribute(k));
      return field && [field, el.getAttribute(field), el.value];
    }).filter(Boolean);
    const opened = new Set(changed ? [] : [...content.querySelectorAll("details[open]")].map(d => d.dataset.fold ?? ""));
    window.closeNLMenu?.(content);
    content.innerHTML = html;
    content.firstElementChild.textContent = message;
    if (changed) content.scrollTop = 0;
    for (const [field, key, value] of invalid) {
      const input = content.querySelector('input[' + field + '="' + CSS.escape(key) + '"]');
      if (input) input.value = value;
    }
    for (const el of content.querySelectorAll("details")) {
      if (opened.has(el.dataset.fold ?? "")) el.open = true;
    }
    lastPage = s.page;
    return () => {
      if (focusKey) {
        const field = content.querySelector(focusKey);
        field?.focus({preventScroll:true});
        if (field && selection && field.selectionStart != null) field.setSelectionRange(...selection);
      }
    };
  }
  function draw() {
    root.style.colorScheme = s.theme;
    q("h1").textContent = s.page;
    q("#theme").title = s.theme === "light"
      ? text("Включить тёмную тему", "Use dark theme") : text("Включить светлую тему", "Use light theme");
    q(".langNL select").value = s.language;
    q("#launch").innerHTML = icon(live.background ? "x" : "external-link") +
      (live.background ? "Закрыть игру" : "Открыть Nightcap");
    q("#launch").disabled = s.running || live.busy;
    const run = q("#run");
    const inStudio = s.page === "Сценарии";
    q("header").classList.toggle("studio-header", inStudio);
    run.disabled = false;
    run.hidden = s.page === "Телефон" && !s.running;
    q("#launch").hidden = s.page === "Телефон" || (inStudio && live.background);
    const key = s.running ? "F2" : "F1";
    run.innerHTML = (s.running ? icon("square") + "Стоп" : icon("play") + "Запустить") +
      (stage >= 3 ? '<kbd aria-hidden="true">' + key + '</kbd>' : "");
    if (stage >= 3) {
      run.setAttribute("aria-keyshortcuts", key);
      run.title = s.language === "English"
        ? "F1 to start, F2 to stop while NLMacro is focused"
        : "F1 — запустить, F2 — остановить, когда активно окно NLMacro";
    }
    if (inStudio && !s.running) {
      q("#launch").innerHTML = icon("external-link") + text("Открыть в фоне", "Open background game");
      run.innerHTML = icon("play") + "<span>" + text("Запустить", "Run") +
        '<span class="st-run-kind">' + text(" сценарий", " scenario") + "</span></span>";
      run.disabled = !studio.canStart(live);
      run.removeAttribute("aria-keyshortcuts");
      run.title = studio.reason(live);
    }
    root
      .querySelectorAll("nav button")
      .forEach((b) =>
        b.setAttribute(
          "aria-current",
          b.dataset.page === s.page ? "page" : "false",
        ),
      );
    const {fish, target, part} = saleProgress(live);
    const schedule = () =>
      ["board", "memory", "br", "sc", "selector"]
        .map(
          (k, i) =>
            "<div>" +
            [
              "Доска квестов",
              "Memory Match",
              "Biome Randomizer",
              "Strange Controller",
              "Biome Selector",
            ][i] +
            '<span data-clock="' + k + '">' +
            esc(live.clocks[k] || "—") +
            "</span></div>",
        )
        .join("");
    let view = "";
    switch (s.page) {
      case "Ауры":
        view = ext.aura();
        break;
      case "Зелья":
        view = ext.plans.items(heavenlyOrder);
        break;
      case "Сеанс":
        view =
          (!s.running ? ext.sessionOptions() : "") +
          '<div class="forest"><div class="landscape">' + forestArt() +
          '</div><div class="scene">' + sceneContents() + '</div></div>' +
          '<div class="stats"><div><small>Время сеанса</small><strong id="timerNL" data-clock="elapsed">' +
          esc(live.clocks.elapsed || "00:00:00") +
          '</strong></div><div><small>Уловов за сеанс</small><strong data-live="caught">' +
          esc(live.caught) +
          '</strong></div><div><small>Продано групп</small><strong data-live="sold">' +
          esc(live.sold) +
          "</strong></div></div>" +
          box(
            '<div class="row"><span><strong>' +
              (fish ? "Продажа у Captain Flarg" : "Рыбалка выключена") +
              "</strong><small data-sale-left>" +
              (fish
                ? target
                  ? "До продажи осталось · " + (target - part)
                  : "При полной сумке"
                : "Автопродажа выключена") +
              '</small></span><button class="link" data-page="Макрос" aria-label="Настроить рыбалку и продажу">' +
              (fish && target ? "<span data-sale-count>" + part + " / " + target + "</span>" : "Макрос") +
              icon("chevron-right") +
              "</button></div>" +
              (fish && target
                ? '<div class="bar" role="progressbar" aria-label="Уловов до продажи" aria-valuemin="0" aria-valuemax="' +
                  target + '" aria-valuenow="' + part + '">' +
                  saleSegments(target, part) + "</div>"
                : "") +
            '<button class="row link aura-link" data-page="Ауры"><span>Экипированная аура</span><strong data-live="aura">' +
            esc(live.aura || "—") + '</strong>' + icon("chevron-right") + '</button>' +
            (live.grail?.length ? '<div class="row grail-buff"><span>Эффект Грааля<small translate="no">' +
              esc(live.grail.join(" · ")) + '</small></span><strong data-clock="grail">' +
              esc(live.clocks.grail || "—") + '</strong></div>' : "") +
            (live.clocks.stop ? '<div class="row">До остановки<span data-clock="stop">' +
            esc(live.clocks.stop) + '</span></div>' : "")) +
          (live.performance ? hint('<span data-live="performance">' + esc(live.performance) + '</span>') : "") +
          '<h2 class="heading">Расписание</h2>' +
          box('<div class="schedule">' + schedule() + "</div>") +
          '<div class="heading"><h2>Последние события</h2><button data-page="Журнал">Открыть журнал' +
          icon("arrow-up-right") +
          "</button></div>" +
          log(3) +
          '<details class="session-metrics"><summary>Показатели сеанса <small data-board-summary>' +
          esc(boardSummary()) + '</small></summary>' +
          detailsStats() +
          "</details>";
        break;
      case "Макрос":
        view =
          head("Рыбалка и продажа") +
          preview("В окне 2496×1664 проверь начисление FP и следующий заброс после продажи. Длинные серии продаж ещё тестируются.",
                  "At 2496×1664, check your FP and the next cast after selling. Long runs with repeated sales are still being tested.",
                  '[data-key="Рыбалка и автопродажа"]') +
          box(
            check(switches[0]) +
              num(
                "Уловов до продажи",
                "limit",
                0,
                catchHint(),
                maxCatches(),
              ) +
              num(
                "Видов за продажу",
                "species",
                0,
                "От 0 до 100. При нуле продаются все виды",
                100,
              ) +
              check("Ловить без перерывов до продажи",
                "Доска квестов, Memory Match и контроллеры подождут до продажи. При нуле уловов серия длится до заполнения сумки.") +
              check("Продать рыбу при старте") +
              check("VIP-маршрут"),
          ) +
          paceSettings() +
          ext.run() +
          memorySettings() +
          head("Anti-AFK") +
          box(
            check("Anti-AFK") +
              num("Интервал прыжков, с", "jump", 1, "Укажи от 1 секунды. При 1 200 с и больше Roblox может отключиться до прыжка."),
          ) +
          head("Автоматизация") +
          preview("Memory Match без видимого таймера может неверно рассчитать время следующей попытки.",
                  "If the timer is hidden, Memory Match may schedule the next attempt incorrectly.",
                  '[data-key="Проверять Memory Match раз в час"]') +
          grid([
            "Biome Randomizer",
            "Strange Controller",
            switches[1],
            "Снять ауру один раз за сеанс",
          ]) +
          '<div class="tools">' +
          btn("save", "Сохранить настройки", "primary") +
          '<button data-page="Профили">Профили' +
          icon("chevron-right") +
          "</button></div>";
        break;
      case "Квесты":
        view =
          head("Доска квестов") +
          grid(switches.slice(2, 4)) +
          hint(
            "Проверка при запуске и затем каждый час. Одновременно можно взять до трёх заданий.",
          ) +
          ext.quests() +
          head("Принимать из категорий") +
          grid(kinds) +
          hint("При автоподборе макрос отклоняет новые задания из выключенных категорий. Уже взятые задания и награды сохраняются.") +
          head("Отклонять по сложности") +
          preview("Отклонение по звёздам ещё тестируется. Проверь, какие задания макрос пропускает и для каких нажимает Dismiss.",
                  "Star filtering is still being tested. Check which quests the macro skips and which ones it dismisses.",
                  '[data-key^="★"]') +
          grid(difficulties) +
          hint("Отмеченная сложность исключается во всех категориях. Если фильтр включён, а звёзды не видны, макрос пропустит карточку.") +
          '<details><summary>Отклонять по названию · <span id="skipCount">' +
          s.skip.length +
          "</span></summary>" +
          hint("Для отмеченных названий макрос нажмёт Dismiss, даже если категория и сложность подходят.") +
          btn("clear", "Очистить исключения по названию") +
          box(
            pick("Категория", "kind", kinds) +
              '<div class="columns">' +
              quests[s.kind]
                .map(
                  (n) =>
                    '<label class="row"><span>' +
                    n +
                    (fishingGoals[n] ? "<small>" + fishingGoals[n] + "</small>" : "") +
                    '</span><input type="checkbox" data-skip="' +
                    n +
                    '" ' +
                    (s.skip.includes(n) ? "checked" : "") +
                    "></label>",
                )
                .join("") +
              "</div>",
          ) +
          "</details>" +
          '<div class="tools">' +
          btn("save", "Применить", "primary") +
          "</div>";
        break;
      case "Биомы":
        view =
          head("Когда приостановить контроллеры") +
          hint(
            "Biome Randomizer и Strange Controller подождут смены биома. Рыбалка и квесты продолжатся.",
          ) +
          grid(holds) +
          '<div class="tools">' +
          btn("all", "Выбрать все") +
          btn("none", "Снять все") +
          "</div>" +
          hint("Редкие и неизвестные биомы всегда защищены.") + ext.plans.selector();
        break;
      case "Уведомления":
        view =
          discordSettings({preview, head, hint, box, btn, check, secret, ext, stage}) +
          head("События") +
          grid([
            "Начало биома",
            "Окончание биома",
            "Появление Mari",
            "Появление Rin",
            "Появление Jester",
            "Запуск и остановка",
            "Использование Biome Randomizer",
            "Использование Strange Controller",
            "Краш-лог без личных данных",
            "Читать чат для уведомлений (OCR)",
          ]) +
          head("Игровые события и отчёты") +
          grid([
            "Этапы работы макроса",
            "Снимки этапов на диске",
            "Квесты и награды",
            "Результат Memory Match",
            "Возвращение в игру",
            "Итоги сеанса",
          ]) +
          pick("Интервал отчётов", "report", [
            "Выкл.",
            "15 мин",
            "30 мин",
            "1 ч",
            "2 ч",
          ]);
        break;
      case "Профили":
        view = (stage >= 6 ? studio.shortcut() : "") + profiles();
        break;
      case "Сценарии":
        view = studio.view(live);
        break;
      case "Телефон":
        view = phoneView({preview, phone, text, esc, icon});
        break;
      case "Подключение":
        view =
          head("Запуск игры") +
          box(
            check("Играть в отдельном окне") +
              (s.on.includes("Играть в отдельном окне")
                ? pick("Размер окна", "size", [
                    "Авто",
                    "1280×720",
                    "1600×900",
                    "1920×1080",
                  ]) + check("Войти по ссылке из уведомлений")
                : check("Использовать SOCKS5") +
                  num("Порт SOCKS5", "port", 1, "До 65535", 65535)),
          ) +
          '<div class="tools">' +
          btn("diagnose", "Диагностика") +
          (!s.running && !live.busy ? btn("setup", icon("package") + "NL Setup") : "") +
          (stage >= 6 && !s.running ? btn("calibrate", ext.text("Калибровка", "Calibration")) : "") +
          btn("export-diagnostics", "Экспорт диагностики") +
          "</div>" +
          environmentSettings() + ext.performance() +
          (stage >= 6 ? head("Linux") + '<div class="tools">' +
            btn("tray-hide", ext.text("Свернуть в трей", "Hide in tray")) +
            btn("tray-notify", nativeNotify ? ext.text("Отключить уведомления Linux", "Disable Linux notifications") :
              ext.text("Уведомлять о завершении", "Notify when stopped")) +
            "</div>" + hint(ext.text("Действует до закрытия приложения. Для сворачивания нужна панель с системным треем.",
                                     "Applies until the app closes. Hiding requires a desktop with a system tray.")) : "") +
          updatePanel();
        break;
      case "Статистика":
        view = (stage >= 6 ? '<div class="tools">' +
          btn("analytics", ext.text("История, график и CSV", "History, chart and CSV")) + "</div>" : "") + stats();
        break;
      case "Журнал":
        view = hint(text("До " + logLimit + " последних записей. Новые события сверху.",
                         "Up to " + logLimit + " recent entries. Newest first.")) + log(logLimit);
        break;
    }
    if (!["Сеанс", "Макрос", "Квесты", "Журнал", "Профили", "Сценарии", "Телефон"].includes(s.page))
      view +=
        '<div class="tools">' +
        btn("save", "Сохранить настройки", "primary") +
        "</div>";
    const changed = lastPage !== s.page;
    const restoreFocus = renderSections('<div role="status" id="notice"></div>' + view);
    // Link notices to their controls without replacing existing help or labels.
    run.removeAttribute("aria-describedby");
    content.querySelectorAll(".dev-note").forEach((note, i) => {
      note.id = "dev-note-" + i;
      root.querySelectorAll(note.dataset.for).forEach(control => {
        if (control === run && s.running) return;
        const help = control.getAttribute("aria-describedby");
        control.setAttribute("aria-describedby", help ? help + " " + note.id : note.id);
      });
    });
    if (s.page === "Зелья") ext.plans.syncMerchants(content);
    localize();
    drawIcons();
    restoreFocus();
    if (changed) {
      revealSection();
      if (!reduced.matches) content.animate?.([{opacity:.78},{opacity:1}], {duration:140,easing:"ease-out"});
    }
  }
  const english = Object.fromEntries(
    `Сеанс|Session
Макрос|Macro
Сценарии|Scenarios
Телефон|Phone control
Квесты|Quests
Биомы|Biomes
Уведомления|Notifications
Профили|Profiles
Статистика|Statistics
Журнал|Log
Подключение|Connection
Подключён|Connected
Разделы|Sections
Все разделы|All sections
Закрыть|Close
Сменить тему|Switch theme
Стоп|Stop
Запустить|Start
Рыбалка и продажа|Fishing and selling
Рыбалка и автопродажа|Fishing and auto-sell
Уловов до продажи|Catches before selling
0 — продавать при полной сумке|0 — sell when the bag is full
С проверками во время рыбалки — до 45 уловов. Для длинной серии включи «Ловить без перерывов до продажи». 0 — при полной сумке.|Up to 45 catches while other tasks can interrupt fishing. For longer batches, enable “Keep fishing until the sale”. Use 0 to sell when the bag is full.
Видов за продажу|Species per sale
От 0 до 100. При нуле продаются все виды|0 to 100. Set to 0 to sell all species
Продать рыбу при старте|Sell fish on startup
VIP-маршрут|VIP route
Интервал прыжков, с|Jump interval, seconds
Укажи от 1 секунды. При 1 200 с и больше Roblox может отключиться до прыжка.|Enter at least 1 second. At 1,200 seconds or more, Roblox may disconnect before the jump.
Автоматизация|Automation
Проверять Memory Match раз в час|Check Memory Match hourly
Снять ауру один раз за сеанс|Unequip aura once per session
Сохранить настройки|Save settings
Готов к запуску|Ready to start
Биом пока неизвестен|Biome not detected yet
В биоме|Time in biome
Идёт рыбалка|Fishing
Мониторинг|Monitoring
Макрос остановлен|Macro stopped
Макрос запущен|Macro started
Время сеанса|Session time
Уловов за сеанс|Session catches
Продано групп|Groups sold
Продажа у|Sell to
Настроить рыбалку и продажу|Set up fishing and selling
До продажи осталось|Catches until sale
При полной сумке|When the bag is full
Рыбалка выключена|Fishing disabled
Автопродажа выключена|Auto-sell disabled
Расписание|Schedule
Эффект Грааля|Grail buff
Доска квестов|Quest board
Выкл.|Off
Последние события|Recent events
Открыть журнал|Open log
Пока нет событий|No events yet
Показатели сеанса|Session details
Улов|Catch
Начался|Biome started ·
Проверена доска квестов|Quest board checked
Рыба продана у|Sold fish to
За этот сеанс · На доске|This session · Board
Уловов в час|Catches per hour
Срывы|Failed catches
Выручка у Flarg, FP|Flarg sales, FP
Расходы, FP|Spent, FP
Итог, FP|Net, FP
Продаж без данных FP|Sales with unknown FP
Собрано наград|Rewards claimed
Принято заданий|Quests accepted
Найдено пар|Pairs found
Проверки доски|Board checks
Уловы без подтверждения|Unconfirmed catches
Принимать задания|Accept quests
Забирать награды|Claim rewards
Проверка при запуске и затем каждый час. Одновременно можно взять до трёх заданий.|Checks at startup and every hour. Up to three quests can be active at once.
Принимать из категорий|Accept quests from these categories
При автоподборе макрос отклоняет новые задания из выключенных категорий. Уже взятые задания и награды сохраняются.|Auto-accept dismisses new offers from unchecked categories. Active quests and reward collection are unaffected.
Охота за аурами|Aura hunts
Прорыв в биоме|Biome breakthroughs
Медитация|Meditation
Рыбалка|Fishing
Доставка|Delivery
Резонанс|Resonance
Охота на игроков|Player hunts
Клевер|Clovers
Джестер|Jester
Поймать 5 обычных рыб|Catch 5 common fish
Выловить 5 предметов мусора|Fish up 5 pieces of trash
Поймать 5 необычных рыб|Catch 5 uncommon fish
Поймать 5 редких рыб|Catch 5 rare fish
Отклонять по названию|Dismiss by title
Для отмеченных названий макрос нажмёт Dismiss, даже если категория и сложность подходят.|The macro clicks Dismiss for checked titles even when their category and difficulty are allowed.
Очистить исключения по названию|Clear title exclusions
Исключения|Exclusions
Сбросить все|Reset all
Отклонять по сложности|Dismiss by difficulty
Отмеченная сложность исключается во всех категориях. Если фильтр включён, а звёзды не видны, макрос пропустит карточку.|Checked ratings are excluded in every category. When this filter is active, cards with unreadable stars are skipped.
Отметь задания, которые нужно пропускать. Сбор наград не изменится.|Select quests to skip. Reward collection stays the same.
Категория|Category
Применить|Apply
Когда приостановить контроллеры|Pause controllers in these biomes
Biome Randomizer и Strange Controller подождут смены биома. Рыбалка и квесты продолжатся.|Biome Randomizer and Strange Controller wait for the biome to change. Fishing and quests continue.
Выбрать все|Select all
Снять все|Clear all
Редкие и неизвестные биомы всегда защищены.|Rare and unknown biomes are always protected.
Отправлять в Discord|Send to Discord
Вебхук|Webhook
Приватный сервер|Private server
Проверить|Check
URL|Demo URL
События|Events
Начало биома|Biome starts
Окончание биома|Biome ends
Появление Mari|Mari arrives
Появление Rin|Rin arrives
Появление Jester|Jester arrives
Запуск и остановка|Start and stop
Использование|Use of
Краш-лог без личных данных|Crash log without personal data
Читать чат для уведомлений (OCR)|Read chat for notifications (OCR)
Объявления ExpChat|ExpChat announcements
Игровые события и отчёты|Game events and reports
Этапы работы макроса|Macro stages
Снимки этапов на диске|Save stage screenshots
Квесты и награды|Quests and rewards
Результат Memory Match|Memory Match results
Возвращение в игру|Rejoining the game
Итоги сеанса|Session summary
Интервал отчётов|Report interval
 мин| min
 ч| h
Быстрый выбор|Quick presets
Наблюдение не требует игрового ввода. Остальные режимы включают Anti-AFK.|Monitoring requires no game input. Other presets enable Anti-AFK.
Наблюдение работает без игрового ввода. Остальные режимы включают Anti-AFK.|Monitoring requires no game input. Other presets enable Anti-AFK.
Наблюдение|Monitoring
Свои профили|Custom profiles
Текущие настройки|Current settings
Продажа через|Sell after
Продажа при полной сумке|Sell when the bag is full
Прыжок через|Jump interval
 с| s
Исключений|Exclusions
Создать профиль|Create profile
Профиль хранит игровые настройки и исключения. Язык, подключение и Discord остаются общими.|Profiles save gameplay settings and exclusions. Language, connection and Discord settings are shared.
Название профиля|Profile name
Сохранить|Save
Отмена|Cancel
Порог продажи|Sale threshold
выкл.|off
Подтвердить удаление|Confirm deletion
Заменить настройки|Replace settings
Загрузить|Load
Обновить|Update
Удалить|Delete
Период|Period
Последний сеанс|Last session
Последний час|Last hour
Сегодня|Today
За 7 дней|Last 7 days
За 30 дней|Last 30 days
За всё время|All time
Выбрать даты|Custom dates
По|To
С|From
Проверь порядок дат|Check the date order
Нет записей за этот период|No records for this period
Время работы|Runtime
Уловы|Catches
Последние биомы|Recent biomes
Встречено|Seen
Не встречались|Not encountered
Сначала частые|Most frequent first
Сначала редкие|Rarest first
Хранение|Storage
Сохранять статистику на этом ПК|Save statistics on this PC
Запуск игры|Game launcher
Играть в отдельном окне|Play in a separate window
Размер окна|Window size
Авто|Auto
Войти по ссылке из уведомлений|Join via the link in Notifications
Использовать SOCKS5|Use SOCKS5
Порт SOCKS5|SOCKS5 port
До 65535|Up to 65535
Открыть|Open
Закрыть игру|Close game
Ловить без перерывов до продажи|Keep fishing until the sale
Доска квестов, Memory Match и контроллеры подождут до продажи. При нуле уловов серия длится до заполнения сумки.|The quest board, Memory Match and controllers wait until the sale. With a target of zero, fishing continues until the bag is full.
Диагностика|Diagnostics
Экспорт диагностики|Export diagnostics
Скорость действий|Action speeds
Скрыть скорость действий|Hide action speeds
Общий темп|Use PC speed
Экипировка и снятие ауры|Equip and unequip aura
Проверка квестов|Quest Board check
Рыбалка и маршрут к воде|Fishing and route to water
Маршрут к Flarg и продажа|Route to Flarg and selling
Контроллеры биомов|Biome controllers
Темп меняет паузы интерфейса и движение мыши. Маршруты и игровые таймеры сохраняют свои интервалы.|Speed adjusts UI delays and mouse movement. Route and in-game timers keep their intervals.
Окружение и ввод|Environment and input
Рабочее окружение|Desktop environment
Раскладка|Keyboard layout
Клики Hyprland|Hyprland clicks
Темп ПК|PC speed
Выбери хотя бы один тип задания в разделе «Квесты»|Select at least one quest type in Quests
Выбран режим|Selected preset
Введи название от 1 до 30 символов|Enter a name with 1 to 30 characters
Это имя занято. Выбери другое или обнови существующий профиль.|Name taken. Choose another or update the existing profile.
Достигнут предел в 30 профилей|The 30-profile limit has been reached
В разделе «Квесты» выбери хотя бы один тип задания|Select at least one quest type in Quests
Создан профиль|Profile created
Загружен профиль|Profile loaded
Профиль удалён|Profile deleted
Профиль обновлён|Profile updated
Демо|Preview
в отдельном окне|in a separate window
через SOCKS5|via SOCKS5
запущен|started
Окно найдено, ввод доступен|Window found, input available
Формат ссылки распознан. Запрос не отправлялся.|Valid URL format. No request was sent.
Проверь формат ссылки Discord|Check the Discord URL format
Проверь числовые поля и выбранные типы квестов|Check the numeric fields and selected quest types
Проверь поле|Check field
Минимум|Minimum
и максимум|and maximum
для Linux|for Linux`
      .split(String.fromCharCode(10))
      .map((x) => x.split("|")),
  );
  Object.assign(english, {"Ауры":"Auras", "Зелья":"Fortunes", "До остановки":"Stopping in",
    "Экипированная аура":"Equipped aura", " из ":" of "});
  const terms = Object.keys(english)
    .filter((k) => !["С", "По", " с", " ч"].includes(k))
    .sort((a, b) => b.length - a.length);
  const pattern = new RegExp(
    terms
      .map((k) => k.replace(/[.()]/g, (c) => String.fromCharCode(92) + c))
      .join("|"),
    "g",
  );
  function translate(t) {
    if (Object.hasOwn(ext.labels, t)) return ext.labels[t];
    if (Object.hasOwn(english, t)) return english[t];
    const m = t.match(/^(Создан профиль|Загружен профиль) «(.*)»$/);
    if (m) return english[m[1]] + " “" + m[2] + "”";
    return t
      .replace(pattern, (k) => english[k])
      .replace(/([0-9]) с(?= |$)/g, "$1 s")
      .replace(/([0-9]) ч$/, "$1 h")
      .replace(/([0-9]),([0-9])/g, "$1.$2");
  }
  const originals = new WeakMap();
  function localize(area = root) {
    const en = s.language === "English";
    root.lang = en ? "en" : "ru";
    area
      .querySelectorAll("option:not([value])")
      .forEach((o) => (o.value = o.textContent));
    const walk = document.createTreeWalker(area, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (n.parentElement.closest(".langNL,[translate=no]")) continue;
      if (!originals.has(n)) originals.set(n, n.data);
      const original = originals.get(n),
        text = en ? translate(original) : original;
      if (n.data !== text) n.data = text;
    }
    for (const attr of ["aria-label", "placeholder"])
      for (const el of [area, ...area.querySelectorAll("[" + attr + "]")]) {
        const a = el.getAttributeNode(attr);
        if (!a || el.closest(".langNL,[translate=no]")) continue;
        if (!originals.has(a)) originals.set(a, a.value);
        a.value = en ? translate(originals.get(a)) : originals.get(a);
      }
  }
  root.oninput = (e) => {
    if (e.target.dataset.fieldStudio) return studio.input(e.target);
    const el = e.target,
      d = el.dataset;
    if (d.season) ext.read(el);
    if (d.amount) ext.plans.input(el, content);
    if (el.id === "newName") draft = el.value;
    if (d.secret === "1" && el.value !== links[1] && "second_webhook_link" in ext.values) {
      ext.values.second_webhook_link = false;
      root.querySelector('[data-season="second_webhook_link"]').checked = false;
    }
    if (d.secret) links[+d.secret] = el.value;
    if (d.number) {
      const ok = el.validity.valid && Number.isSafeInteger(el.valueAsNumber);
      q("#notice").textContent = ok
        ? ""
        : "Проверь поле «" +
          el.getAttribute("aria-label") +
          "». Минимум " +
          el.min +
          (el.max < 100000 ? " и максимум " + el.max : "") +
          ".";
      localize(q("#notice"));
      if (ok) {
        s[d.number] = el.valueAsNumber;
      }
    }
  };
  window.addEventListener("keydown", (e) => {
    if (stage < 3 || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey ||
        !["F1", "F2"].includes(e.key)) return;
    e.preventDefault();
    if (e.repeat) return;
    if (e.key === "F2") post({action: "stop"});
    else if (!s.running && !calibration.opened() && !q("dialog[open]") &&
        !q(".options")?.matches(":popover-open") && !["Сценарии", "Телефон"].includes(s.page)) q("#run").click();
  });
  root.onkeydown = (e) => {
    if (s.page !== "Профили" || q("dialog[open]") || e.isComposing || e.defaultPrevented) return;
    if (e.key === "Escape" && (editing || confirming)) {
      e.preventDefault();
      q("[data-act=cancel]").click();
    } else if (e.target.id === "newName" && e.key === "Enter") {
      e.preventDefault();
      q("[data-act=create]").click();
    }
  };
  function act(a) {
    if (a === "setup" && !s.running && !live.busy) {
      post({action: "setup", language: s.language === "English" ? "en" : "ru", theme: s.theme});
      return;
    }
    const i = Number(a.replace(/[^0-9]/g, ""));
    if (a === "save") send("save");
    if (a.startsWith("release-") && stage >= 6 && !updateState.busy) {
      updateState.busy = true;
      post({action: a});
    }
    if (a === "clear") s.skip = [];
    if (a === "all" || a === "none")
      holds.forEach((k) => toggle(k, a === "all"));
    if (a.startsWith("preset")) {
      const name = Object.keys(presets)[i];
      ext.reset();
      switches.forEach((k, j) => toggle(k, presets[name].includes(j)));
      confirming = "";
      message = "Выбран режим «" + name + "»";
    }
    if (a === "new") {
      editing = true;
      draft = "";
      confirming = "";
    }
    if (a === "cancel") {
      editing = false;
      confirming = "";
    }
    if (a === "create") {
      const name = q("#newName").value.trim().normalize("NFC");
      if (!name || name.length > 30)
        message = "Введи название от 1 до 30 символов";
      else if (s.profiles.some((p) => p[0] === name))
        message =
          "Это имя занято. Выбери другое или обнови существующий профиль.";
      else if (s.profiles.length >= 30)
        message = "Достигнут предел в 30 профилей";
      else if (invalidQuest())
        message = "В разделе «Квесты» выбери хотя бы один тип задания";
      else {
        send("profile", { mode: "create", name });
        editing = false;
      }
    }
    if (a.startsWith("load")) {
      ext.reset();
      unpack(s.profiles[i][1]);
      message = "Загружен профиль «" + s.profiles[i][0] + "»";
      confirming = "";
      editing = false;
    }
    if (a.startsWith("remove") || a.startsWith("update")) {
      selected = i;
      confirming = a.startsWith("remove") ? "remove" : "update";
      editing = false;
    }
    if (a === "yes") {
      if (confirming === "remove")
        send("profile", { mode: "delete", name: s.profiles[selected][0] });
      else if (invalidQuest())
        message = "Выбери хотя бы один тип задания в разделе «Квесты»";
      else send("profile", { mode: "update", name: s.profiles[selected][0] });
      confirming = "";
    }
    if (a === "launch")
      send("launch", {
        client: "Nightcap",
        background: s.page === "Сценарии" || s.on.includes("Играть в отдельном окне"),
        proxy: s.on.includes("Использовать SOCKS5"),
        private: s.on.includes("Войти по ссылке из уведомлений"),
        size: s.size === "Авто" ? "Auto" : s.size.replace("×", "x"),
      });
    if (a === "action-paces") paceExpanded = !paceExpanded;
    if (["analytics", "remote-control"].includes(a)) post({action: a});
    if (a === "export-diagnostics") post({ action: "export-diagnostics" });
    if (a === "diagnose") send("diagnose");
    if (a.startsWith("test")) send("test", { number: i + 1 });
  }
  root.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.id === "sections") return openSections();
    if (b.id === "closeSections") return sectionDialog.close();
    if (b.dataset.jump) {
      sectionDialog.close();
      const target = nav.querySelector('[data-page="' + b.dataset.jump + '"]');
      target.click();
      if (target.getAttribute("aria-current") === "page") target.focus();
      return;
    }
    if (b.dataset.studio) return studio.click(b.dataset.studio, live, b);
    if (b.id === "run" && !s.running && s.page === "Сценарии") return studio.click("start", live);
    if (b.id === "run" && s.running) {
      post({action: "stop"});
      return;
    }
    const removing = b.dataset.plan?.startsWith("remove:") && b.closest(".plan-entry");
    const bad = [...content.querySelectorAll("input:invalid:not([data-field-studio])")].find(el => !removing || !removing.contains(el));
    if (bad) {
      for (let parent = bad.parentElement; parent !== content; parent = parent.parentElement) {
        if (parent.matches("details")) parent.open = true;
      }
      bad.focus({preventScroll:true});
      bad.scrollIntoView({block:"center",inline:"nearest"});
      bad.reportValidity();
      return;
    }
    if (["tray-hide", "tray-notify"].includes(b.dataset.act)) {
      post({action: "tray", op: b.dataset.act === "tray-hide" ? "hide" : "notify",
            enabled: !nativeNotify, language: s.language === "English" ? "en" : "ru"});
      return;
    }
    if (b.dataset.act === "calibrate") {
      if (!s.running && !live.busy) calibration.open(s.language === "English");
      return;
    }
    message = "";
    if (b.dataset.plan) {
      if (ext.plans.click(b, content)) {
        // The next row will reuse the removed row's numeric index.
        if (removing) removing.querySelectorAll("input[data-amount]").forEach(el => el.removeAttribute("data-amount"));
        draw();
        ext.plans.refocus(b, content);
      }
      return;
    }
    if (b.dataset.page) {
      s.page = b.dataset.page;
      if (s.page === "Сценарии") studio.open();
      editing = false;
      confirming = "";
    }
    const profileOrigin = confirming && confirming + selected;
    if (b.dataset.act) act(b.dataset.act);
    if (b.id === "run" && !s.running && invalidQuest()) {
      if (s.page !== "Квесты") nav.querySelector('[data-page="Квесты"]').click();
      const field = content.querySelector('[data-key="' + kinds[0] + '"]');
      const notice = q("#notice");
      notice.textContent = text("Для приёма заданий выбери хотя бы одну категорию",
        "Select at least one category to accept quests");
      field?.closest(".box")?.before(notice);
      field?.focus({preventScroll:true});
      notice.scrollIntoView({block:"center"});
      return;
    }
    if (b.id === "theme") {
      s.theme =
        getComputedStyle(root).colorScheme === "dark" ||
        (!s.theme && matchMedia("(prefers-color-scheme:dark)").matches)
          ? "light"
          : "dark";
      send("language");
    }
    if (b.id === "run") {
      send(s.running ? "stop" : "start");
      return;
    }
    if (b.dataset.act === "stats-retry") {
      q('[data-select="period"]').focus();
      requestStats();
      return updateStatsResult();
    }
    if (b.dataset.page === "Статистика") requestStats();
    draw();
    if (s.page === "Профили" && b.dataset.act) {
      const action = b.dataset.act;
      if (editing) q("#newName")?.focus();
      else if (confirming) focusProfile("cancel");
      else if (action === "cancel") focusProfile(profileOrigin || "new");
      else if (action === "yes") focusProfile("load" + selected);
      else focusProfile(action === "create" ? "new" : action);
    }
  };
  function toggle(k, v) {
    s.on = s.on.filter((x) => x !== k);
    if (v) s.on.push(k);
  }
  root.onchange = (e) => {
    if (e.target.dataset.fieldStudio) return studio.change(e.target);
    const el = e.target,
      { key, select } = el.dataset;
    if (el.dataset.pick) {
      const field = el.dataset.pick;
      const bad = content.querySelector("input:invalid");
      if (bad && (field === "biome" || field === "recipe")) {
        el.value = el.querySelector("option[selected]").value;
        bad.reportValidity();
        return;
      }
      if (ext.plans.change(el)) {
        draw();
        content.querySelector('[data-pick="' + field + '"]')?.focus({preventScroll:true});
      }
      return;
    }
    if (el.dataset.reward !== undefined) {
      const chosen = Array.from(content.querySelectorAll("input[data-reward]:checked"), item =>
        rewards[Number(item.dataset.reward)]);
      ext.values.memory_skip = chosen.join(",");
      q("#rewardCount").textContent = chosen.length;
    }
    if (el.dataset.offering) {
      const selected = Array.from(content.querySelectorAll("input[data-offering]:checked"), item =>
        item.dataset.offering);
      ext.values.chalice_biomes = selected.join(", ");
      q("#offerCount").textContent = selected.length;
    }
    if (el.dataset.season) {
      ext.read(el);
      if (el.dataset.season === "merchant_buy" || el.dataset.season === "merchant_auto")
        ext.plans.syncMerchants(content);
      if (el.type === "checkbox" && s.page === "Зелья") {
        const dots = content.querySelectorAll(".plan-dot");
        const opts = ext.values;
        [opts.auto_pop, opts.auto_craft || opts.auto_heavenly_fp, opts.merchant_buy].forEach((enabled, i) => {
          if (dots[i]) dots[i].hidden = !enabled;
        });
      }
    }
    if (key) toggle(key, el.checked);
    if (key && s.page === "Макрос") {
      const input = q('[data-number="limit"]');
      if (input && +input.max !== maxCatches()) {
        const pending = input.validity.rangeOverflow && input.valueAsNumber;
        input.max = maxCatches();
        if (pending && input.validity.valid && Number.isSafeInteger(pending)) s.limit = pending;
        input.value = catchTarget();
        const help = input.closest("label").querySelector("small");
        help.textContent = catchHint();
        localize(help);
      }
    }
    if (el.dataset.skip) {
      let k = el.dataset.skip;
      s.skip = s.skip.filter((x) => x !== k);
      if (el.checked) s.skip.push(k);
      q("#skipCount").textContent = s.skip.length;
    }
    if (el.dataset.date) {
      s[el.dataset.date] = el.value;
      requestStats();
      return updateStatsResult();
    }
    if (key === "Играть в отдельном окне") {
      el.checked = !el.checked;
      draw();
      content
        .querySelector('[data-key="Играть в отдельном окне"]')
        .focus({ preventScroll: true });
    }
    if (select) s[select] = el.value;
    if (select === "language") {
      draw();
      send("language");
      if (s.page === "Сценарии") studio.open();
      return;
    }
    if (key) q("#notice").textContent = "";
    if (el.dataset.secret || el.id === "newName" || el.dataset.number) return;
    if (select === "period" || select === "filter") requestStats();
    if (select) {
      draw();
      q('[data-select="' + select + '"]').focus();
    }
  };
  post({ action: "init" });
})();
