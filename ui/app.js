(() => {
  const root = document.getElementById("nlm"),
    q = (s) => root.querySelector(s),
    icon = (n) => '<i data-lucide="' + n + '"></i>';
  const pages = {
    Сеанс: "activity",
    Макрос: "fish",
    Квесты: "scroll-text",
    Биомы: "mountain",
    Уведомления: "bell",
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
    client: "Nightcap",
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
    "Memory Match каждые 12 ч",
    "Принимать задания",
    "Забирать награды",
    "Biome Randomizer",
    "Strange Controller",
    "Anti-AFK",
  ];
  const gameKeys = [
    ...switches,
    "VIP-маршрут",
    "Продать рыбу при старте",
    "Снять ауру один раз за сеанс",
    ...kinds,
    ...holds,
  ];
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
    desktop: "Hyprland",
    speed: "1.0×",
    language: "Русский",
    kind: kinds[0],
    skip: [],
    profiles: [],
    filter: "Не встречались",
    profile: "",
    activeClient: "Nightcap",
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
    head = (t) => '<div class="heading">' + t + "</div>";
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
    s[key] +
    '"></label>';
  const check = (n) =>
    '<label class="row"><span>' +
    n +
    '</span><input type="checkbox" role="switch" data-key="' +
    n +
    '" ' +
    (s.on.includes(n) ? "checked" : "") +
    "></label>";
  const grid = (a) =>
    box('<div class="columns">' + a.map(check).join("") + "</div>");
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
  function profiles() {
    return (
      head("Быстрый выбор") +
      '<div class="tools">' +
      Object.keys(presets)
        .map((p, i) =>
          btn(
            "preset" + i,
            p,
            switches.every(
              (k, j) => s.on.includes(k) === presets[p].includes(j),
            )
              ? "chosen"
              : "action",
          ),
        )
        .join("") +
      "</div>" +
      hint(
        "Наблюдение работает без игрового ввода. Остальные режимы включают Anti-AFK.",
      ) +
      head("Свои профили · " + s.profiles.length + " из 30") +
      box(
        '<div class="summary"><strong>Текущие настройки</strong><small>' +
          (switches.filter((k) => s.on.includes(k)).join(" · ") ||
            "Наблюдение") +
          "</small><small>Продажа " +
          (s.limit ? "через " + s.limit : "при полной сумке") +
          " · Прыжок через " +
          s.jump +
          " с · Исключений " +
          s.skip.length +
          "</small></div>",
      ) +
      (editing
        ? '<div class="tools"><input type="text" id="newName" maxlength="30" aria-label="Название профиля" placeholder="Название профиля" value="' +
          esc(draft) +
          '">' +
          btn("create", "Сохранить", "primary") +
          btn("cancel", "Отмена") +
          "</div>"
        : '<div class="tools">' +
          btn("new", icon("plus") + "Создать профиль", "primary") +
          "</div>") +
      (s.profiles.length
        ? box(
            s.profiles
              .map(
                ([name, data], i) =>
                  '<div class="row flexrow"><span><strong translate=no>' +
                  esc(name) +
                  "</strong><small>" +
                  (data[0]
                    ? "Порог продажи · " + data[0]
                    : "При полной сумке") +
                  " · Anti-AFK " +
                  (data[3][6] === "1" ? data[1] + " с" : "выкл.") +
                  "</small></span>" +
                  (selected === i && confirming
                    ? '<div class="tools">' +
                      btn(
                        "yes",
                        confirming === "remove"
                          ? "Подтвердить удаление"
                          : "Заменить настройки",
                      ) +
                      btn("cancel", "Отмена") +
                      "</div>"
                    : '<div class="tools">' +
                      btn("load" + i, "Загрузить") +
                      btn("update" + i, "Обновить") +
                      btn("remove" + i, "Удалить") +
                      "</div>") +
                  "</div>",
              )
              .join(""),
          )
        : "") +
      hint(
        "Профиль хранит игровые настройки и исключения. Язык, подключение и Discord остаются общими.",
      )
    );
  }
  let s = { ...config };
  const box = (x) => '<div class="box">' + x + "</div>",
    group = (t, a) =>
      '<div class="heading">' +
      t +
      "</div>" +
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
  const pick = (label, key, list) =>
    '<label class="row"><span>' +
    label +
    '</span><select data-select="' +
    key +
    '">' +
    list
      .map(
        (x) =>
          '<option value="' + esc(x) + '" ' + (s[key] == x ? "selected" : "") + ">" + x + "</option>",
      )
      .join("") +
    "</select></label>";
  const links = ["", "", ""];
  const secret = (i, name) =>
    '<div class="row flexrow"><span>' +
    name +
    '</span><input aria-label="' +
    name +
    '" type="password" autocomplete="off" placeholder="URL" data-secret="' +
    i +
    '" value="' +
    esc(links[i]) +
    '">' +
    (i < 2 ? btn("test" + i, "Проверить") : "") +
    "</div>";
  const today = new Date().toISOString().slice(0, 10);
  config.from = today;
  config.until = today;
  s.from = today;
  s.until = today;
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
    "Распознавать открытый чат (OCR)",
    "Этапы работы макроса",
    "Снимки этапов на диске",
    "Квесты и награды",
    "Результат Memory Match",
    "Возвращение в игру",
    "Итоги сеанса",
    "Сохранять статистику на этом ПК",
  ];
  const ids =
    "fishing memory_match quest_board quest_claim biome_randomizer strange_controller anti_afk vip sell_on_start unequip_once quest_aura quest_biome quest_meditation quest_fishing quest_delivery quest_resonance quest_player quest_clovers quest_jester hold_normal hold_windy hold_rainy hold_snowy hold_sand_storm hold_hell hold_starfall hold_corruption hold_null hold_heaven discord notify_biome_start notify_biome_end notify_mari notify_rin notify_jester notify_status notify_br notify_sc notify_crash merchant_chat_ocr notify_stages capture_stages notify_quests notify_memory notify_rejoin notify_summary record_stats".split(
      " ",
    );
  const modes = {
    Авто: "auto",
    "KDE Plasma": "kde",
    Hyprland: "hyprland",
    labwc: "labwc",
  };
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
  function settings() {
    return {
      ...Object.fromEntries(ids.map((id, i) => [id, s.on.includes(fields[i])])),
      language: s.language === "English" ? "en" : "ru",
      theme: s.theme,
      desktop_mode: modes[s.desktop],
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
      theme: v.theme,
      desktop: reverse(modes, v.desktop_mode),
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
  let live = {
      clocks: {},
      counts: {},
      logs: [],
      status: "—",
      biome: "—",
      sold: 0,
      caught: 0,
    },
    report = null;
  function requestStats() {
    const period = ["last", "hour", "today", "week", "month", "all", "custom"][
      [
        "Последний сеанс",
        "Последний час",
        "Сегодня",
        "За 7 дней",
        "За 30 дней",
        "За всё время",
        "Выбрать даты",
      ].indexOf(s.period)
    ];
    post({
      action: "stats",
      period,
      order: {
        "Не встречались": "missing",
        "Сначала частые": "seen",
        "Сначала редкие": "least",
      }[s.filter],
      since: s.from,
      until: s.until,
    });
  }
  function stats() {
    const filters = box(
      pick("Период", "period", [
        "Последний сеанс",
        "Последний час",
        "Сегодня",
        "За 7 дней",
        "За 30 дней",
        "За всё время",
        "Выбрать даты",
      ]) +
        (s.period === "Выбрать даты"
          ? ["from", "until"]
              .map(
                (k) =>
                  '<label class="row">' +
                  (k === "from" ? "С" : "По") +
                  '<input style="width:160px" type="date" data-date="' +
                  k +
                  '" value="' +
                  s[k] +
                  '"></label>',
              )
              .join("")
          : ""),
    );
    const storage = group("Хранение", ["Сохранять статистику на этом ПК"]);
    if (!report?.runs)
      return filters + hint("Нет записей за этот период") + storage;
    return (
      filters +
      '<div class="stats">' +
      report.metrics
        .map(
          (v, i) =>
            "<div><small>" +
            ["Время работы", "Уловы", "Уловов в час"][i] +
            "</small><strong>" +
            esc(v) +
            "</strong></div>",
        )
        .join("") +
      "</div>" +
      head("Последние биомы") +
      box(
        '<div class="row">' + esc(report.recent.join(" ← ") || "—") + "</div>",
      ) +
      box(
        pick("Биомы", "filter", [
          "Не встречались",
          "Сначала частые",
          "Сначала редкие",
        ]) +
          report.rows
            .filter(([k]) => !["BLOOD RAIN", "GRAVEYARD"].includes(k))
            .map(
              ([k, v]) =>
                '<div class="log">' +
                esc(k) +
                '<span style="margin-left:auto">' +
                esc(v) +
                "</span></div>",
            )
            .join(""),
      ) +
      storage
    );
  }
  function detailsStats() {
    const c = live.counts;
    return box(
      '<div class="schedule">' +
        Object.entries({
          "Уловов в час": live.clocks.rate,
          Срывы: c.failed,
          "Выручка у Flarg, FP": c.points,
          "Собрано наград": c.claimed,
          "Принято заданий": c.accepted,
          "Найдено пар": c.memory,
          "Проверки доски": c.board,
          "Уловы без подтверждения": c.uncertain,
        })
          .map(
            ([k, v]) => "<div>" + k +
              (k === "Уловов в час" ? '<span data-clock="rate">' : "<span>") +
              esc(v ?? 0) + "</span></div>",
          )
          .join("") +
        "</div>",
    );
  }
  function log(n) {
    return box(
      live.logs
        .slice(0, n)
        .map((x) => '<div class="log" translate="no">' + esc(x) + "</div>")
        .join("") || '<div class="row">—</div>',
    );
  }
  window.receive = (data) => {
    if (data.clocks) {
      live.clocks = data.clocks;
      if (s.page === "Сеанс") {
        for (const node of content.querySelectorAll("[data-clock]")) {
          const value = data.clocks[node.dataset.clock] ?? "—";
          const text = s.language === "English" ? translate(value) : value;
          if (node.textContent !== text) node.textContent = text;
          originals.set(node.firstChild, value);
        }
      }
      return;
    }
    if (data.version) root.style.setProperty("--app-version", JSON.stringify(data.version));
    if (data.settings) readSettings(data.settings);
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
    if (data.stats) report = data.stats;
    if (data.error || data.notice) message = data.error || data.notice;
    if (data.live) {
      const old = live;
      live = data.live;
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
      if (
        s.page === "Журнал" &&
        live.logs.length === old.logs.length &&
        live.logs[0] === old.logs[0] &&
        old.running === live.running
      )
        return;
    }
    draw();
  };

  const nav = q("nav"),
    marker = document.createElement("span");
  marker.className = "marker";
  marker.setAttribute("aria-hidden", "true");
  function positionMarker() {
    const item = nav.querySelector("[aria-current=page]");
    if (!item) return;
    Object.assign(marker.style, {
      width: item.offsetWidth + "px",
      height: item.offsetHeight + "px",
      transform:
        "translate(" + item.offsetLeft + "px," + item.offsetTop + "px)",
    });
    if (!marker.isConnected) nav.prepend(marker);
  }
  new ResizeObserver(positionMarker).observe(nav);
  const content = q("#bodyNL"),
    ease =
      getComputedStyle(root).getPropertyValue("--reveal").trim() || "ease-out";
  let lastPage = "",
    signatures = [],
    leaving = null;
  function enter(node, delay = 0, dy = 5) {
    node.animate(
      [
        { opacity: 0, translate: "0 " + dy + "px" },
        { opacity: 1, translate: "0 0" },
      ],
      { duration: 300, delay, fill: "backwards", easing: ease },
    );
  }
  function animateSwitches() {
    const rows = [...content.querySelectorAll("input[type=checkbox]")];
    rows.forEach((el, i) => {
      const wanted = el.checked;
      const old = previousChecks.get(el.dataset.key || el.dataset.skip);
      if (old === undefined || wanted === old) return;
      el.checked = old;
      void el.offsetWidth;
      el.checked = wanted;
    });
  }
  let previousChecks = new Map();
  function renderSections(html) {
    const changed = lastPage !== s.page,
      play = !reduced.matches && !!content.animate;
    leaving?.remove();
    leaving = null;
    const oldHeight = content.getBoundingClientRect().height;
    content.getAnimations().forEach((a) => a.cancel());
    const old = [...content.children];
    const opened = !changed && content.querySelector("details")?.open;
    const next = document.createElement("div");
    next.innerHTML = html;
    next.firstElementChild.textContent = message;
    const fresh = [...next.children],
      keys = fresh.map((n) => n.outerHTML);
    const outgoing = old.map((n, i) => changed || keys[i] !== signatures[i]);
    if (
      play &&
      lastPage &&
      outgoing.some(Boolean) &&
      (changed || !["Сеанс", "Журнал"].includes(s.page))
    ) {
      const layer = document.createElement("div");
      layer.className = "leaving";
      layer.inert = true;
      layer.setAttribute("aria-hidden", "true");
      Object.assign(layer.style, {
        top: content.offsetTop + "px",
        left: content.offsetLeft + "px",
        width: content.offsetWidth + "px",
        height: oldHeight + "px",
      });
      const rect = content.getBoundingClientRect();
      old.forEach((n, i) => {
        if (!outgoing[i] || !n.offsetHeight) return;
        const copy = n.cloneNode(true),
          b = n.getBoundingClientRect();
        copy.removeAttribute("id");
        copy.querySelectorAll("[id],input,select,button").forEach((el) => {
          el.removeAttribute("id");
          for (const k of Object.keys(el.dataset)) delete el.dataset[k];
        });
        Object.assign(copy.style, {
          position: "absolute",
          margin: "0",
          left: b.left - rect.left + "px",
          top: b.top - rect.top + "px",
          width: b.width + "px",
        });
        layer.append(copy);
      });
      content.after(layer);
      leaving = layer;
      const fade = layer.animate(
        [{ opacity: 0.92 }, { opacity: 0, translate: "0 -3px" }],
        { duration: 120, easing: "ease-out" },
      );
      fade.onfinish = () => layer.remove();
    }
    content.replaceChildren(...fresh);
    if (opened && content.querySelector("details"))
      content.querySelector("details").open = true;
    if (play && (changed || !["Сеанс", "Журнал"].includes(s.page))) {
      if (changed) enter(q("h2"), 0, 3);
      let order = 0;
      fresh.forEach((n, i) => {
        if (!n.offsetHeight || (!changed && keys[i] === signatures[i])) return;
        const delay = (lastPage ? 45 : 0) + Math.min(order++, 5) * 12;
        enter(n, delay, changed ? 7 : 4);
        const rows = n.querySelectorAll(".log,.row,.schedule>div,.stats>div");
        rows.forEach((row, j) => {
          if (j < 10) enter(row, delay + j * 10, 3);
        });
      });
      if (!changed) animateSwitches();
      const newHeight = content.offsetHeight;
      if (lastPage && Math.abs(oldHeight - newHeight) > 2)
        content.animate(
          [
            { height: oldHeight + "px", overflow: "clip" },
            { height: newHeight + "px", overflow: "clip" },
          ],
          { duration: 285, easing: ease },
        );
    }
    lastPage = s.page;
    signatures = keys;
  }
  function draw() {
    previousChecks = new Map(
      [...content.querySelectorAll("input[type=checkbox]")].map((e) => [
        e.dataset.key || e.dataset.skip,
        e.checked,
      ]),
    );
    root.style.colorScheme = s.theme;
    q("h2").textContent = s.page;
    q(".langNL select").value = s.language;
    q("#client").textContent = s.client;
    q("#launch").innerHTML = icon(live.background ? "x" : "external-link") +
      (live.background ? "Закрыть игру" : "Открыть " + s.client);
    q("#launch").disabled = s.running || live.busy;
    q("#run").innerHTML = s.running
      ? icon("square") + "Стоп<kbd>F2</kbd>"
      : icon("play") + "Запустить<kbd>F1</kbd>";
    root
      .querySelectorAll("nav button")
      .forEach((b) =>
        b.setAttribute(
          "aria-current",
          b.dataset.page === s.page ? "page" : "false",
        ),
      );
    const fish = s.on.includes("Рыбалка и автопродажа"),
      target = s.limit,
      part = Math.min(live.bag || 0, target);
    const schedule = () =>
      ["board", "memory", "br", "sc"]
        .map(
          (k, i) =>
            "<div>" +
            [
              "Доска квестов",
              "Memory Match",
              "Biome Randomizer",
              "Strange Controller",
            ][i] +
            '<span data-clock="' + k + '">' +
            esc(live.clocks[k] || "—") +
            "</span></div>",
        )
        .join("");
    let view = "";
    switch (s.page) {
      case "Сеанс":
        view =
          '<div class="forest"><div class="scene"><small>Текущий биом</small><b>' +
          esc(live.biome) +
          '</b><div class="status ' +
          (s.running ? "" : "idle") +
          '">' +
          esc(live.status) +
          ' · В биоме <span data-clock="biome">' +
          esc(live.clocks.biome || "—") +
          '</span></div></div></div><div class="stats"><div><small>Время сеанса</small><strong id="timerNL" data-clock="elapsed">' +
          esc(live.clocks.elapsed || "00:00:00") +
          "</strong></div><div><small>Уловов за сеанс</small><strong>" +
          esc(live.caught) +
          "</strong></div><div><small>Продано групп</small><strong>" +
          esc(live.sold) +
          "</strong></div></div>" +
          box(
            '<div class="row"><span><strong>' +
              (fish ? "Продажа у Captain Flarg" : "Рыбалка выключена") +
              "</strong><small>" +
              (fish
                ? target
                  ? "До продажи осталось · " + (target - part)
                  : "При полной сумке"
                : "Автопродажа выключена") +
              '</small></span><button class="link" data-page="Макрос">' +
              (fish && target ? part + " / " + target : "Макрос") +
              icon("chevron-right") +
              "</button></div>" +
              (fish && target
                ? '<div class="bar">' +
                  (target <= 50
                    ? Array.from(
                        { length: target },
                        (_, i) =>
                          '<span class="' +
                          (i < part ? "on" : "") +
                          '"></span>',
                      ).join("")
                    : '<span class="on" style="flex:' +
                      part +
                      '"></span><span style="flex:' +
                      (target - part) +
                      '"></span>') +
                  "</div>"
                : ""),
          ) +
          '<div class="heading">Расписание</div>' +
          box('<div class="schedule">' + schedule() + "</div>") +
          '<div class="heading">Последние события<button data-page="Журнал">Весь журнал' +
          icon("arrow-up-right") +
          "</button></div>" +
          log(3) +
          "<details><summary>За этот сеанс · На доске " +
          (live.slots ?? "—") +
          " из 3</summary>" +
          detailsStats() +
          "</details>";
        break;
      case "Макрос":
        view =
          head("Рыбалка и продажа") +
          box(
            check(switches[0]) +
              num(
                "Уловов до продажи",
                "limit",
                0,
                "0 — продавать при полной сумке",
              ) +
              num(
                "Видов за продажу",
                "species",
                0,
                "От 0 до 100. При нуле продаются все виды",
                100,
              ) +
              check("Продать рыбу при старте") +
              check("VIP-маршрут"),
          ) +
          paceSettings() +
          head("Anti-AFK") +
          box(
            check("Anti-AFK") +
              num("Интервал прыжков, с", "jump", 1, "Целое число от 1"),
          ) +
          head("Автоматизация") +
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
          head("Принимать из категорий") +
          grid(kinds) +
          hint("При автоподборе макрос отклоняет новые задания из выключенных категорий. Уже взятые задания и награды сохраняются.") +
          '<details><summary>Отклонять по названию · <span id="skipCount">' +
          s.skip.length +
          "</span></summary>" +
          hint("Для отмеченных названий макрос нажмёт Dismiss, даже если категория подходит.") +
          btn("clear", "Очистить исключения по названию") +
          box(
            pick("Категория", "kind", kinds) +
              '<div class="columns">' +
              quests[s.kind]
                .map(
                  (n) =>
                    '<label class="row"><span>' +
                    n +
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
          hint("Редкие и неизвестные биомы всегда защищены.");
        break;
      case "Уведомления":
        view =
          head("Discord") +
          box(
            check("Отправлять в Discord") +
              secret(0, "Вебхук 1") +
              secret(1, "Вебхук 2") +
              secret(2, "Приватный сервер"),
          ) +
          hint("Ссылка на сервер доступна только первому вебхуку.") +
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
            "Распознавать открытый чат (OCR)",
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
        view = profiles();
        break;
      case "Подключение":
        view =
          head("Запуск игры") +
          box(
            pick("Клиент", "client", ["Nightcap", "Sober"]) +
              check("Играть в отдельном окне") +
              (s.on.includes("Играть в отдельном окне")
                ? pick("Размер окна", "size", [
                    "Авто",
                    "1280×720",
                    "1600×900",
                    "1920×1080",
                    "2496×1664",
                  ]) + check("Войти по ссылке из уведомлений")
                : check("Использовать SOCKS5") +
                  num("Порт SOCKS5", "port", 1, "До 65535", 65535)),
          ) +
          '<div class="tools">' +
          btn("diagnose", "Диагностика") +
          "</div>" +
          head("Окружение и ввод") +
          box(
            pick("Рабочее окружение", "desktop", [
              "Авто",
              "Hyprland",
              "KDE Plasma",
              "labwc",
            ]) +
              pick("Раскладка", "layout", ["QWERTY", "QWERTZ"]) +
              pick("Клики Hyprland", "engine", ["evdev", "ydotool"]) +
              pick("Темп ПК", "speed", paceOptions),
          ) +
          hint("В фоновом окне используется XTEST без SOCKS5.");
        break;
      case "Статистика":
        view = stats();
        break;
      case "Журнал":
        view = log(100);
        break;
    }
    positionMarker();
    if (!["Сеанс", "Макрос", "Квесты", "Журнал", "Профили"].includes(s.page))
      view +=
        '<div class="tools">' +
        btn("save", "Сохранить настройки", "primary") +
        "</div>";
    const animateBar = lastPage !== s.page;
    renderSections('<div role="status" id="notice"></div>' + view);
    if (animateBar && !reduced.matches && s.page === "Сеанс") {
      const bar = content.querySelector(".bar");
      if (bar)
        bar.animate(
          [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0)" }],
          { duration: 360, delay: 70, fill: "backwards", easing: ease },
        );
    }
    root
      .querySelectorAll("button,input,select")
      .forEach((e) => e.classList.add("cursor-interaction"));
    localize();
    positionMarker();
    globalThis.lucide?.createIcons({ attrs: { width: 17, height: 17 } });
  }
  const english = Object.fromEntries(
    `Сеанс|Session
Макрос|Macro
Квесты|Quests
Биомы|Biomes
Уведомления|Notifications
Профили|Profiles
Статистика|Statistics
Журнал|Log
Подключение|Connection
Подключён|Connected
Разделы|Sections
Сменить тему|Switch theme
Стоп|Stop
Запустить|Start
Рыбалка и продажа|Fishing and selling
Рыбалка и автопродажа|Fishing and auto-sell
Уловов до продажи|Catches before selling
0 — продавать при полной сумке|0 — sell when the bag is full
Видов за продажу|Species per sale
От 0 до 100. При нуле продаются все виды|0 to 100. Set to 0 to sell all species
Продать рыбу при старте|Sell fish on startup
VIP-маршрут|VIP route
Интервал прыжков, с|Jump interval, seconds
Целое число от 1|Enter a whole number of 1 or more
Автоматизация|Automation
каждые 12 ч|every 12 hours
Снять ауру один раз за сеанс|Unequip aura once per session
Сохранить настройки|Save settings
Готов к запуску|Ready to start
Текущий биом|Current biome
В биоме|Time in biome
Идёт рыбалка|Fishing
Мониторинг|Monitoring
Макрос остановлен|Macro stopped
Макрос запущен|Macro started
Время сеанса|Session time
Уловов за сеанс|Session catches
Продано групп|Groups sold
Продажа у|Sell to
До продажи осталось|Catches until sale
При полной сумке|When the bag is full
Рыбалка выключена|Fishing disabled
Автопродажа выключена|Auto-sell disabled
Расписание|Schedule
Доска квестов|Quest board
Выкл.|Off
Последние события|Recent events
Весь журнал|Full log
Улов|Catch
Начался|Biome started ·
Проверена доска квестов|Quest board checked
Рыба продана у|Sold fish to
За этот сеанс · На доске|This session · Board
Уловов в час|Catches per hour
Срывы|Failed catches
Выручка у Flarg, FP|Flarg sales, FP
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
Отклонять по названию|Dismiss by title
Для отмеченных названий макрос нажмёт Dismiss, даже если категория подходит.|The macro clicks Dismiss for checked titles even when their the category is allowed.
Очистить исключения по названию|Clear title exclusions
Исключения|Exclusions
Сбросить все|Reset all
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
Ссылка на сервер доступна только первому вебхуку.|Only the first webhook receives the server link. Use dummy URLs in this preview. Only the format is checked.
События|Events
Начало биома|Biome starts
Окончание биома|Biome ends
Появление Mari|Mari arrives
Появление Rin|Rin arrives
Появление Jester|Jester arrives
Запуск и остановка|Start and stop
Использование|Use of
Краш-лог без личных данных|Crash log without personal data
Распознавать открытый чат (OCR)|Read open chat (OCR)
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
 из | of\x20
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
Клиент|Client
Играть в отдельном окне|Play in a separate window
Размер окна|Window size
Авто|Auto
Войти по ссылке из уведомлений|Join via the link in Notifications
Использовать SOCKS5|Use SOCKS5
Порт SOCKS5|SOCKS5 port
До 65535|Up to 65535
Открыть|Open
Закрыть игру|Close game
Диагностика|Diagnostics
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
В фоновом окне используется XTEST без SOCKS5.|Background mode uses XTEST without SOCKS5.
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
      if (n.parentElement.closest(".langNL,.leaving,[translate=no]")) continue;
      if (!originals.has(n)) originals.set(n, n.data);
      const original = originals.get(n),
        text = en ? translate(original) : original;
      if (n.data !== text) n.data = text;
    }
    for (const attr of ["aria-label", "placeholder"])
      for (const el of [area, ...area.querySelectorAll("[" + attr + "]")]) {
        const a = el.getAttributeNode(attr);
        if (!a || el.closest(".langNL")) continue;
        if (!originals.has(a)) originals.set(a, a.value);
        a.value = en ? translate(originals.get(a)) : originals.get(a);
      }
  }
  root.oninput = (e) => {
    const el = e.target,
      d = el.dataset;
    if (el.id === "newName") draft = el.value;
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
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey ||
        !["F1", "F2"].includes(e.key)) return;
    e.preventDefault();
    if (e.repeat) return;
    if (e.key === "F2") post({ action: "stop" });
    else if (!s.running) q("#run").click();
  });
  root.onkeydown = (e) => {
    if (e.target.id === "newName") {
      if (e.key === "Enter") q("[data-act=create]").click();
      if (e.key === "Escape") q("[data-act=cancel]").click();
    }
  };
  function act(a) {
    const i = Number(a.replace(/[^0-9]/g, ""));
    if (a === "save") send("save");
    if (a === "clear") s.skip = [];
    if (a === "all" || a === "none")
      holds.forEach((k) => toggle(k, a === "all"));
    if (a.startsWith("preset")) {
      const name = Object.keys(presets)[i];
      switches.forEach((k, j) => toggle(k, presets[name].includes(j)));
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
        client: s.client,
        background: s.on.includes("Играть в отдельном окне"),
        proxy: s.on.includes("Использовать SOCKS5"),
        private: s.on.includes("Войти по ссылке из уведомлений"),
        size: s.size === "Авто" ? "Auto" : s.size.replace("×", "x"),
      });
    if (a === "action-paces") paceExpanded = !paceExpanded;
    if (a === "diagnose") send("diagnose");
    if (a.startsWith("test")) send("test", { number: i + 1 });
  }
  root.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    const bad = q("input:invalid");
    if (bad && b.id !== "run") {
      bad.reportValidity();
      return;
    }
    message = "";
    if (b.dataset.page) {
      window.scrollTo(0, 0);
      s.page = b.dataset.page;
      editing = false;
      confirming = "";
    }
    if (b.dataset.act) act(b.dataset.act);
    if (b.id === "run" && !s.running && (invalidQuest() || bad)) {
      q("#notice").textContent =
        "Проверь числовые поля и выбранные типы квестов";
      localize(q("#notice"));
      return;
    }
    if (b.id === "theme") {
      s.theme =
        getComputedStyle(root).colorScheme === "dark" ||
        (!s.theme && matchMedia("(prefers-color-scheme:dark)").matches)
          ? "light"
          : "dark";
      send("appearance");
    }
    if (b.id === "run") {
      if (s.running) post({ action: "stop" });
      else send("start");
      return;
    }
    if (s.page === "Статистика") requestStats();
    draw();
    if (editing) q("#newName")?.focus();
  };
  function toggle(k, v) {
    s.on = s.on.filter((x) => x !== k);
    if (v) s.on.push(k);
  }
  root.onchange = (e) => {
    const el = e.target,
      { key, select } = el.dataset;
    if (key) toggle(key, el.checked);
    if (el.dataset.skip) {
      let k = el.dataset.skip;
      s.skip = s.skip.filter((x) => x !== k);
      if (el.checked) s.skip.push(k);
      q("#skipCount").textContent = s.skip.length;
    }
    if (el.dataset.date && el.value) {
      s[el.dataset.date] = el.value;
      draw();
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
      localize();
      positionMarker();
      send("appearance");
      return;
    }
    if (key) q("#notice").textContent = "";
    if (el.dataset.secret || el.id === "newName" || el.dataset.number) return;
    if (s.page === "Статистика") requestStats();
    if (select) {
      draw();
      q('[data-select="' + select + '"]').focus();
    }
  };
  post({ action: "init" });
})();
