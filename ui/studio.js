// An unsaved draft lives for the lifetime of the view. Only the local controller
// validates snapshots, writes the library or starts the isolated workers.
function scenarioStudio({preview, post, esc, icon, text: t, draw, q}) {
  let catalog, draft, pending, selected = 0, name = "", dirty = false;
  let run = {}, note = "", warning = false, original = false;
  const dialog = q("#studioModal");
  // The host redraws the editor while dialogs and controller requests are open.
  // Keep the destination rather than a reference to a detached button.
  let returnTo = ".st-title";
  function focusControl(selector) {
    if (!q("#bodyNL .studio") || q("dialog[open]")) return;
    const el = selector === "#run" ? q(selector) : q("#bodyNL .studio " + selector);
    if (!el || el.matches(":disabled") || el.hidden) return;
    el.focus({preventScroll:true});
    el.scrollIntoView({block:"nearest"});
  }
  function dismiss() {
    dialog.close();
    focusControl(returnTo);
  }
  dialog.addEventListener("cancel", e => {
    e.preventDefault();
    dismiss();
  });
  const clone = obj => JSON.parse(JSON.stringify(obj));
  const title = () => t("Рыбалка до утра", "Overnight fishing");
  function presets() {
    const list = [];
    if (!catalog.template) return list;
    const {steps} = catalog.template;
    list.push([title(), catalog.template, "moon"]);
    const fish = steps.find(s => s.action === "timed" && s.profile.fishing);
    const sale = steps.find(s => s.action === "sell");
    if (fish && sale) list.push([t("25 уловов и продажа", "25 catches and a sale"),
      {steps:[{...fish, condition:"caught", target:25}, sale], stop_time:""}, "fish"]);
    const visit = steps.filter(s => ["board", "memory"].includes(s.action));
    if (visit.length === 2) list.push([t("Доска и Memory Match", "Board and Memory Match"),
      {steps:visit, stop_time:""}, "clipboard-list"]);
    const monitor = catalog.options[0];
    const idle = steps.find(s => s.action === "timed" && s.profile.anti_afk && !s.profile.fishing);
    if (monitor && fish && idle && catalog.named.biome.includes("WINDY")) {
      list.push([t("Дождаться WINDY", "Wait for WINDY"), {stop_time:"", steps:[
        {...monitor, minutes:15, condition:"biome", target:"WINDY", on_success:"next", on_timeout:"step:3"},
        {...fish, minutes:30, on_success:"stop"},
        {...idle, minutes:10}
      ]}, "wind"]);
    }
    return list;
  }
  const current = () => draft.steps[selected];
  const locked = () => !!pending || !!run.active;
  const disabled = yes => yes ? " disabled" : "";
  const attr = (name, value) => ' ' + name + '="' + esc(value) + '"';
  const btn = (key, label, glyph, off = false, cls = "") =>
    '<button data-studio="' + key + '" class="' + cls + '"' + disabled(off) + '>' +
    (glyph ? icon(glyph) : "") + label + "</button>";
  const tool = (key, label, glyph, off = false) =>
    '<button data-studio="' + key + '"' + attr("aria-label", label) + attr("title", label) +
    disabled(off) + '>' + icon(glyph) + "</button>";
  const field = (label, body) => '<label><span>' + label + '</span>' + body + '</label>';
  const pick = (key, value, options) =>
    '<select data-field-studio="' + key + '">' + options.map(([k, label]) =>
      '<option' + attr("value", k) + (k === value ? " selected" : "") + '>' + esc(label) +
      '</option>').join("") + '</select>';
  const number = (key, value, limit) => '<input type="number" required min="1" step="1" max="' +
    limit + '" data-field-studio="' + key + '"' + attr("value", value) + '>';
  const clock = (key, value, required) => '<input type="text" inputmode="numeric" placeholder="' +
    t("ЧЧ:ММ", "HH:MM") + '" maxlength="5" pattern="([01][0-9]|2[0-3]):[0-5][0-9]"' +
    (required ? ' required' : '') + ' data-field-studio="' + key + '"' + attr("value", value) + '>';
  function request(op, args = {}) {
    if (pending) return;
    pending = op;
    post({action: "scenario", op, ...args});
  }
  function load(value, label, template = false) {
    selected = 0;
    draft = clone(value);
    draft.daily_rewards = value.daily_rewards === true;
    name = label;
    original = template;
    dirty = false;
    note = "";
    run = {};
  }
  function edited() {
    dirty = true;
    original = false;
    run = {};
    note = "";
  }
  function receive({studio, scenarioRun}) {
    if (scenarioRun) {
      run = scenarioRun;
      if (run.active) selected = run.index;
      return;
    }
    pending = null;
    catalog = studio;
    if (!draft && studio.template) load(studio.template, title(), true);
    if (studio.conflict) {
      // A late save reply must never cover another page or reset the template
      // when the user comes back. Only another explicit save can retry it.
      dirty = true;
      original = false;
      warning = true;
      note = t("Это имя занято. Сохрани под другим именем или подтверди замену.",
               "This name is taken. Save under a different name or confirm replacement.");
      if (q("#bodyNL .studio") && !q("dialog[open]")) {
        returnTo = '[data-studio="save"]';
        confirm(t("Заменить сценарий?", "Replace scenario?"), name,
          "overwrite", t("Заменить", "Replace"));
      }
      return;
    }
    if (studio.op === "save" || studio.op === "delete") {
      // Wait until draw() has replaced the pending, disabled controls.
      queueMicrotask(() => {
        if (document.activeElement === document.body)
          focusControl(studio.op === "save" ? '[data-studio="save"]' : '[data-studio="library"]');
      });
    }
    warning = !studio.ok;
    if (warning) note = studio.error || t("Не удалось открыть сценарии.", "Could not open scenarios.");
    else if (studio.op === "save") {
      dirty = original = false;
      name = studio.name;
      note = t("Сохранено в библиотеке", "Saved to library");
    } else if (studio.op === "delete") {
      dirty = dirty || studio.name === name;
      note = t("Сценарий удалён из библиотеки. Черновик остался в редакторе.",
               "Removed from the library. Your draft is still open.");
    } else if (studio.op === "open" && original && studio.template && !run.active && !run.message) {
      load(studio.template, title(), true);
    }
  }
  const choices = p => [
    ["timer", t("По таймеру", "Timer")], ["clock", t("В заданное время", "Local time")],
    ...(p.fishing ? [["caught", t("По числу уловов", "Catch count")],
                      ["sold", t("По числу проданных групп", "Groups sold")]] : []),
    ...(p.quest_board ? [["board", t("По числу проверок доски", "Board checks")]] : []),
    ...(p.memory_match ? [["rounds", t("По числу партий", "Games played")]] : []),
    ["biome", t("При смене биома", "Biome detected")],
    ["merchant", t("При появлении торговца", "Merchant arrival")]
  ];
  function duration(n) {
    if (!n) return "—";
    return n % 60 === 0 ? n / 60 + t(" ч", " h") : n + t(" мин", " min");
  }
  const isOnce = s => s.action !== "timed";
  // Both snapshots and Sequence.caption() retain the original profile marker.
  const displayName = value => value.replace(/^(\d+\/\d+ · )?★ /, "$1" + t("Профиль · ", "Profile · "));
  const stepName = s => displayName(s.name);
  const shortName = s => s.action === "memory" ? "Memory Match" : stepName(s);
  const stepIndex = link => Number(link.slice(5)) - 1;
  function destinations() {
    const options = [
      ["next", selected + 1 < draft.steps.length ? t("Следующий этап", "Next step") :
        t("Конец списка", "End of list")],
      ["stop", t("Завершить сценарий", "End scenario")]
    ];
    // Explicit destinations stay pinned to a step, even if it's currently next.
    for (let i = selected + 1; i < draft.steps.length; i++) {
      options.push(["step:" + (i + 1), (i + 1) + " · " + shortName(draft.steps[i])]);
    }
    return options;
  }
  function routeHint(s, i) {
    const success = s.on_success ?? "next";
    const conditional = s.condition !== "timer";
    if (success === "next" && (!conditional || s.on_timeout === "stop")) return "";
    const to = link => link === "stop" || (link === "next" && i + 1 === draft.steps.length) ?
      t("конец", "end") : link === "next" ? i + 2 : stepIndex(link) + 1;
    const hint = conditional
      ? t("Да → ", "Met → ") + to(success) + t(" · Иначе → ", " · Timeout → ") + to(s.on_timeout)
      : success === "stop" ? t("Завершить сценарий", "End scenario") :
        t("Перейти к этапу ", "Go to step ") + to(success);
    return '<small class="st-route">' + esc(hint) + '</small>';
  }
  function profileHelp(p) {
    const enabled = [
      p.fishing && t("рыбалка и продажа", "fishing and selling"),
      p.quest_board && t("приём квестов", "quest board"),
      p.quest_claim && t("сбор наград", "quest rewards"),
      p.memory_match && "Memory Match", p.anti_afk && "Anti-AFK"
    ].filter(Boolean);
    return t("Из профиля взяты только игровые настройки. ", "Only gameplay settings are copied. ") +
      (enabled.length ? t("Действия — ", "Actions — ") + enabled.join(", ") + "." :
        t("Включено наблюдение.", "Monitoring only.")) +
      t(" Контроллеры и траты отключены.", " Controllers and spending are off.");
  }
  const mark = s => isOnce(s) ? s.action : s.profile.fishing ? "fish" :
    s.profile.quest_board ? "board" : s.profile.memory_match ? "memory" :
    s.profile.anti_afk ? "idle" : "watch";
  function caption(s) {
    if (isOnce(s)) return s.action === "memory" ? t("Если доступна", "If available") :
      s.action === "sell" ? t("Все группы у Flarg", "All groups at Flarg") :
      t("Один визит", "One visit");
    return ({
      timer: t("По таймеру", "Timer"), clock: t("Время", "Time"),
      caught: t("Уловы", "Catches"), sold: t("Проданные группы", "Groups sold"),
      board: t("Проверки доски", "Board checks"), rounds: t("Партии", "Rounds"),
      merchant: t("Торговец", "Merchant"), biome: t("Биом", "Biome")
    })[s.condition] + (s.condition === "timer" ? "" : " · " + (s.target || "—"));
  }
  const glyphs = {fish:"fish", sell:"coins", board:"clipboard-list", memory:"gamepad-2",
                  idle:"footprints", watch:"eye"};
  function line(s, i) {
    const key = mark(s);
    const status = run.history?.[i];
    const label = shortName(s);
    const untilStop = draft.stop_time && s.minutes === 1440 && s.condition === "timer" && !isOnce(s);
    const skipped = status === "skip" || status === "bypass";
    const result = skipped ? "skip-forward" : status === "timeout" ? "clock-alert" : "check";
    return '<li><button data-studio="pick:' + i + '" aria-pressed="' + (i === selected) + '"' +
      (run.active && run.index === i ? ' aria-current="step"' : '') + '>' +
      (status && result === "check" ?
        '<span class="st-index st-done" role="img"' + attr("aria-label", t("Завершено", "Completed")) + '>' :
        '<span class="st-index">') +
      (status ? icon(result) : i + 1) + '</span>' +
      '<span class="st-glyph st-' + key + '">' + icon(glyphs[key]) + '</span>' +
      '<span class="st-label"><strong>' + esc(label) + '</strong><small>' +
      (status === "bypass" ? t("Пропущено по переходу", "Bypassed") :
        status === "skip" ? t("Пропущено", "Skipped") : status === "timeout" ?
        t("Время вышло", "Timed out") : esc(caption(s))) + '</small>' +
      (status ? "" : routeHint(s, i)) + '</span>' +
      '<span class="st-limit">' + (untilStop ? t("до ", "until ") + esc(draft.stop_time) :
        (isOnce(s) || s.condition !== "timer" ? t("до ", "≤ ") : "") + duration(s.minutes)) +
      '</span></button></li>';
  }
  function inspector(s) {
    if (!s) return "";
    const actions = catalog.options.map((o, n) => [n, stepName(o)]);
    // Never replace a saved step with today's profile just because the names match.
    const match = catalog.options.findIndex(o => o.name === s.name && o.action === s.action &&
      JSON.stringify(o.profile) === JSON.stringify(s.profile));
    if (match < 0) actions.unshift([-1, stepName(s) + t(" (в сценарии)", " (snapshot)")]);
    let fields = field(t("Действие или профиль", "Action or profile"), pick("action", match, actions));
    const key = s.condition;
    if (!isOnce(s)) {
      fields += field(t("Условие перехода", "Transition condition"), pick("condition", key, choices(s.profile)));
    }
    const limit = field(!isOnce(s) && key === "timer" ? t("Длительность, мин", "Duration, min") :
      t("Лимит, мин", "Limit, min"), number("minutes", s.minutes, 1440));
    if (key === "timer") fields += limit;
    else {
      const named = catalog.named[key];
      const target = named ? field(key === "biome" ? t("Биом", "Biome") : t("Торговец", "Merchant"),
        pick("target", s.target, named.map(n => [n, n]))) : key === "clock" ?
        field(t("Время", "Time"), clock("target", s.target, true)) :
        field(t("Количество", "Count"), number("target", s.target, 99999));
      fields += '<div class="st-pair">' + target + limit + '</div>';
    }
    const links = destinations();
    fields += field(key === "timer" ? t("После этапа", "After this step") : t("Если условие выполнено", "If met"),
      pick("on_success", s.on_success ?? "next", links));
    if (key !== "timer")
      fields += field(t("Если время вышло", "On timeout"), pick("on_timeout", s.on_timeout, links));
    const help = s.name.startsWith("★ ") ? profileHelp(s.profile) :
      s.action === "sell" ? t("Переход возможен после подтверждения продажи и закрытия магазина.",
      "The sale must be confirmed and the shop closed first.") :
      s.action === "memory" ? t("Если игра недоступна, макрос пропустит партию и выполнит этот переход.",
        "On cooldown, the macro skips the game and still follows this transition.") :
      s.profile.fishing && !s.profile.sell_on_start && !s.profile.sell_every ?
        t("При полной сумке макрос продаст улов раньше.", "A full bag triggers an earlier sale.") : "";
    return '<section class="st-inspector"><div class="st-row"><h2>' + t("Этап ", "Step ") +
      (selected + 1) + '</h2>' +
      tool("up", t("Переместить выше", "Move up"), "arrow-up", locked() || !selected) +
      tool("down", t("Переместить ниже", "Move down"), "arrow-down", locked() || selected === draft.steps.length - 1) +
      tool("remove", t("Удалить этап", "Remove step"), "trash-2", locked()) +
      '</div><fieldset' + disabled(locked()) + '>' + fields + '</fieldset>' +
      (help ? '<small class="st-help">' + help + '</small>' : '') + '</section>';
  }
  function reason(live) {
    if (live.running || run.active) return t("Сейчас работает другой сеанс.", "A session is running.");
    if (live.busy) return t("Игра открывается…", "Waiting for the game…");
    if (!live.background) return t("Для запуска открой игру в фоне. Редактировать можно и без игры.",
      "Open a background game to run the scenario. You can edit without it.");
    if (!draft?.steps.length) return t("Добавь хотя бы один этап.", "Add at least one step.");
    return "";
  }
  const canStart = live => !locked() && !reason(live);
  const shortcut = () => '<button class="st-shortcut" data-page="Сценарии" translate="no">' +
    icon("workflow") + '<span><strong>' + t("Конструктор сценариев", "Scenario builder") +
    '</strong><small>' + t("Этапы, условия переходов и шаблон «Рыбалка до утра»",
      "Steps, transitions and the Overnight fishing template") + '</small></span>' +
    icon("chevron-right") + '</button>';
  function view(live) {
    if (!draft) return '<div class="st-empty" translate="no">' +
      (pending ? t("Загружаем сценарии…", "Loading scenarios…") : esc(note) +
       btn("reload", t("Повторить", "Retry"), "refresh-cw")) + '</div>';
    const count = draft.steps.length;
    const stop = draft.stop_time;
    const meta = original ? t("Шаблон", "Template") : dirty ? t("Черновик", "Draft") : t("Мой сценарий", "My scenario");
    const status = run.message ? displayName(run.message) : reason(live);
    return '<div class="studio" translate="no"><div class="st-hero"><div class="landscape">' + lakeArt() +
      '</div><div class="st-intro"><button class="st-title" data-studio="info"' + disabled(locked()) + '><bdi>' +
      esc(name || t("Новый сценарий", "New scenario")) + '</bdi>' + icon("pencil") + '</button>' +
      '<div class="st-caption"><button class="st-clock" data-studio="info"' + disabled(locked()) + '>' + icon("clock-3") +
      (stop ? t("Остановить в ", "Stop at ") + esc(stop) : t("Задать время остановки", "Set a stop time")) +
      '</button><span class="st-meta">' + meta + '</span>' +
      (draft.daily_rewards ? '<span class="st-daily">Daily Rewards</span>' : "") +
      '</div></div></div><div class="st-tools">' +
      btn("library", t("Библиотека", "Library"), "folder-open", locked()) +
      btn("new", t("Новый", "New"), "plus", locked()) +
      btn("save", t("Сохранить", "Save"), "save", locked() || !count, "st-primary") +
      '</div>' +
      preview("Ночной сценарий может работать некорректно. На коротком запуске проверь Daily Rewards, переходы между этапами и остановку во время продажи.",
              "Overnight runs may not work correctly. Try a short run to check Daily Rewards, step transitions and stopping during a sale.",
              '#run') +
      (note ? '<div role="status" class="st-note' + (warning ? ' st-error' : '') + '">' + esc(note) + '</div>' : '') +
      (original && catalog.templateError ? '<div class="st-note">' + esc(catalog.templateError) + '</div>' : '') +
      (status ? '<div class="st-status" role="status">' + icon(run.active ? "activity" : "info") +
        esc(status) + '</div>' : '') +
      '<div class="st-work"><section class="st-flow"><div class="st-row"><h2>' +
      t("Последовательность", "Sequence") + '</h2><span>' + count + ' / 12</span></div>' +
      (count ? '<ol>' + draft.steps.map(line).join("") + '</ol>' :
        '<div class="st-empty">' + icon("list-plus") +
        t("Добавь первый этап или выбери шаблон в библиотеке.", "Add a step or choose a library template.") + '</div>') +
      btn("add", t("Добавить этап", "Add step"), "plus", locked() || count >= 12, "st-add") +
      '</section>' + inspector(current()) + '</div></div>';
  }
  function modal(label, body, buttons = "", focus = "") {
    if (dialog.open) dialog.close();
    dialog.innerHTML = '<div class="st-row"><h2 id="studioTitle">' + esc(label) + '</h2>' +
      tool("close", t("Закрыть", "Close"), "x") + '</div>' + body +
      (buttons ? '<div class="st-tools">' + btn("close", t("Отмена", "Cancel")) + buttons + '</div>' : "");
    globalThis.lucide?.createIcons({attrs: {width: 17, height: 17}});
    dialog.showModal();
    if (focus) dialog.querySelector(focus)?.focus();
  }
  function confirm(label, detail, action, ok) {
    modal(label, '<p>' + esc(detail) + '</p>', btn(action, ok, "", false, "st-primary"));
  }
  function details(save) {
    const nameLabel = t("Название", "Name");
    modal(save ? t("Сохранить сценарий", "Save scenario") : t("Настройки сценария", "Scenario settings"),
      field(nameLabel, '<input type="text" id="stName" maxlength="48" required' + attr("value", name) + '>') +
      field(t("Остановить все этапы в", "Stop all steps at"), clock("stop", draft.stop_time, false)) +
      '<small>' + t("Местное время. Оставь поле пустым, чтобы пройти цепочку до конца.",
        "Local time. Leave blank to run the sequence to completion.") + '</small>' +
      '<label class="st-rewards"><span>' + t("Забирать Daily Rewards и продолжать сценарий",
        "Claim Daily Rewards and continue the scenario") +
      '</span><input type="checkbox" role="switch" data-field-studio="daily_rewards"' +
      (draft.daily_rewards ? " checked" : "") + disabled(locked()) + '></label>',
      btn(save ? "store" : "apply", save ? t("Сохранить", "Save") : t("Применить", "Apply"),
          "", false, "st-primary"), "#stName");
  }
  const names = () => Object.keys(catalog.recipes);
  function library() {
    modal(t("Библиотека сценариев", "Scenario library"),
      '<small>' + t("Шаблоны", "Templates") + '</small>' +
      presets().map(([label, , glyph], i) => btn("template:" + i, label, glyph, false, "st-preset")).join("") +
      '<small>' + t("Сохранённые", "Saved") + ' · ' + names().length + ' / 30</small>' +
      (names().length ? names().map((n, i) => '<div class="st-row">' +
       btn("load:" + i, '<bdi>' + esc(n) + '</bdi>', "workflow") +
       tool("delete:" + i, t("Удалить", "Delete") + " " + n, "trash-2") + '</div>').join("") :
       '<p>' + t("Здесь появятся твои сценарии.", "Your saved scenarios will appear here.") + '</p>'));
  }
  function valid() {
    const i = draft.steps.findIndex(s => !Number.isInteger(s.minutes) || s.minutes < 1 || s.minutes > 1440 ||
      (s.condition === "clock" ? !/^([01]\d|2[0-3]):[0-5]\d$/.test(s.target) :
        s.condition !== "timer" && !catalog.named[s.condition] &&
          (!Number.isInteger(s.target) || s.target < 1 || s.target > 99999)));
    if (i < 0) return true;
    selected = i;
    draw();
    q(".st-inspector input:invalid")?.reportValidity();
    return false;
  }
  function setAction(i) {
    const o = catalog.options[i];
    draft.steps[selected] = {...o, minutes: o.action === "timed" ? 30 : 10,
      condition: "timer", target: 0, on_timeout: "stop", on_success: current()?.on_success ?? "next"};
  }
  function reorder(key) {
    const remove = key === "remove";
    const next = selected + (key === "up" ? -1 : 1);
    if (!remove && !draft.steps[next]) return false;
    const order = draft.steps.slice();
    const [moved] = order.splice(selected, 1);
    if (!remove) order.splice(next, 0, moved);
    // Resolve links against the original objects. Only commit the new order
    // once every explicit destination still exists and lies strictly ahead.
    const updated = order.map(step => ({...step}));
    for (const [i, step] of order.entries()) {
      for (const field of ["on_success", "on_timeout"]) {
        const link = step[field];
        if (!link?.startsWith("step:")) continue;
        const dest = stepIndex(link);
        const index = order.indexOf(draft.steps[dest]);
        if (index <= i) {
          const source = draft.steps.indexOf(step);
          const reason = remove ? t("На этот этап ведёт переход.", "Another step leads here.") :
            t("Переходы могут вести только вперёд.", "Steps can only jump forward.");
          const detail = t("Сначала измени переход ", "First change the transition ") +
            (source + 1) + " → " + (dest + 1) + ".";
          returnTo = '[data-studio="' + key + '"]';
          modal(remove ? t("Этап нельзя удалить", "Cannot remove step") :
            t("Этап нельзя переместить", "Cannot move step"),
            "<p>" + reason + " " + detail + "</p>",
            btn("source:" + source + ":" + field, t("К этапу ", "Go to step ") + (source + 1), "", false, "st-primary"));
          return false;
        }
        updated[i][field] = "step:" + (index + 1);
      }
    }
    draft.steps = updated;
    selected = remove ? Math.max(0, Math.min(selected, order.length - 1)) : next;
    edited();
    return true;
  }
  function click(command, live, source = document.activeElement) {
    if (dialog.open && !dialog.querySelector('[data-studio="' + command + '"]')) return;
    const [key, id, branch] = command.split(":");
    const i = Number(id);
    if (key === "close") return dismiss();
    if (locked() && key !== "pick") return;
    if (!dialog.open) {
      if (key === "info") returnTo = source?.matches(".st-clock") ? ".st-clock" : ".st-title";
      else if (key === "start") returnTo = "#run";
      else if (["new", "save", "library"].includes(key)) returnTo = '[data-studio="' + key + '"]';
    }
    if (key === "reload") request("open");
    if (key === "library") return library();
    if (key === "info") return details(false);
    if (key === "save" && valid()) return details(true);
    if (key === "save") return;
    if (key === "start") {
      if (!canStart(live) || !valid()) return;
      return confirm(t("Запустить сценарий?", "Run this scenario?"),
        (name || t("Без названия", "Untitled")) + " · " + t("Этапов — ", "Steps — ") + draft.steps.length +
        (draft.stop_time ? t(". Остановка в ", ". Stop at ") + draft.stop_time : "") +
        (draft.daily_rewards ? t(". Макрос заберёт Daily Rewards и продолжит сценарий",
          ". The macro will claim Daily Rewards and continue the scenario") : "") +
        t(". Покупки, контроллеры, Discord и Auto Rejoin отключены. Закрытие приложения остановит очередь.",
          ". Purchases, controllers, Discord and Auto Rejoin are off. Closing the app stops the sequence."),
        "launch", t("Запустить", "Run"));
    }
    if (key === "store" || key === "apply") {
      const field = dialog.querySelector("#stName");
      const time = dialog.querySelector("input[data-field-studio=stop]");
      const rewards = dialog.querySelector("input[data-field-studio=daily_rewards]");
      field.value = field.value.trim();
      if (rewards.disabled || !field.reportValidity() || !time.reportValidity()) return;
      if (name !== field.value || draft.stop_time !== time.value || draft.daily_rewards !== rewards.checked) edited();
      name = field.value;
      draft.stop_time = time.value;
      draft.daily_rewards = rewards.checked;
      if (key === "store") request("save", {name, recipe: draft});
    }
    if (key === "delete") return confirm(t("Удалить из библиотеки?", "Delete from library?"),
      names()[i], "erase:" + i, t("Удалить", "Delete"));
    if (["new", "load", "template"].includes(key)) {
      if (dirty) return confirm(t("Заменить черновик?", "Replace draft?"),
        t("Несохранённые изменения пропадут.", "Unsaved changes will be lost."), "replace:" + command, t("Заменить", "Replace"));
      replace(command);
    }
    if (key === "replace") replace(command.slice("replace:".length));
    if (dialog.open) dialog.close();
    if (key === "overwrite") request("save", {name, recipe: draft, overwrite: true});
    if (key === "erase") request("delete", {name: names()[i]});
    if (key === "launch" && canStart(live) && valid()) {
      run = {};
      note = "";
      request("start", {recipe: draft});
    }
    if (key === "pick" || key === "source") selected = i;
    if (key === "add" && draft.steps.length < 12) {
      selected = draft.steps.length;
      setAction(0);
      edited();
    }
    if (["remove", "up", "down"].includes(key) && !reorder(key)) return;
    draw();
    const activeStep = '.st-flow [aria-pressed=true]';
    if (key === "add" || key === "pick") focusControl(locked() ? activeStep : ".st-inspector select");
    if (key === "source") focusControl('[data-field-studio="' + branch + '"]');
    if (key === "apply") focusControl(returnTo);
    if (["remove", "new", "replace", "load", "template"].includes(key))
      focusControl(draft.steps.length ? activeStep : ".st-add");
    if (key === "up" || key === "down") {
      const arrow = '.st-inspector [data-studio="' + key + '"]:enabled';
      q(activeStep)?.scrollIntoView({block:"nearest"});
      focusControl(q(arrow) ? arrow : activeStep);
    }
  }
  function replace(command) {
    if (command === "new") load({steps:[], stop_time:""}, "");
    else if (command.startsWith("template:")) {
      const index = Number(command.split(":")[1]);
      const [label, recipe] = presets()[index];
      load(recipe, label, index === 0);
      if (index) edited();
    }
    else {
      const key = names()[Number(command.split(":")[1])];
      load(catalog.recipes[key], key);
    }
  }
  function input(el) {
    const key = el.dataset.fieldStudio;
    if (locked() || dialog.contains(el) || el.tagName === "SELECT") return;
    const step = current();
    step[key] = el.type === "number" ? (Number.isFinite(el.valueAsNumber) ? el.valueAsNumber : null) : el.value;
    edited();
    // Do not replace the input or move the caret on each keystroke.
    const row = q('.st-flow [aria-pressed=true]');
    if (key === "minutes") row.querySelector(".st-limit").textContent =
      (isOnce(step) || step.condition !== "timer" ? t("до ", "≤ ") : "") + duration(step.minutes);
    else row.querySelector("small").textContent = caption(step);
    q(".st-meta").textContent = t("Черновик", "Draft");
    q(".st-note")?.remove();
  }
  function change(el) {
    if (el.tagName !== "SELECT" || locked()) return;
    const key = el.dataset.fieldStudio;
    const step = current();
    if (key === "action") {
      if (Number(el.value) < 0) return;
      setAction(Number(el.value));
    } else if (key === "condition") {
      step.condition = el.value;
      step.target = catalog.named[el.value]?.[0] ?? (el.value === "clock" ? "08:00" : el.value === "timer" ? 0 : 1);
      if (step.condition === "timer") step.on_timeout = "stop";
    } else step[key] = el.value;
    edited();
    draw();
    q('.st-inspector [data-field-studio="' + key + '"]')?.focus({preventScroll:true});
  }
  return {open: () => request("open"), view, shortcut, receive, click, input, change, reason, canStart};
}
