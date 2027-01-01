// The controller supplies only keys available in this build. No opt-in from a preset.
function seasonControls({preview, head, hint, box, btn, esc}) {
  const values = {};
  const labels = {};
  const text = (ru, en) => { labels[ru] = en; return ru; };
  const id = (key, help) => ' data-season="' + key + '"' + (help
    ? ' aria-labelledby="setting-' + key + '" aria-describedby="help-' + key + '"' : "");
  const row = (key, label, input, help = "") =>
    key in values ? '<label class="row"><span>' + (help
      ? '<span id="setting-' + key + '">' + label + '</span><small id="help-' + key + '">' + help + '</small>'
      : label) + "</span>" + input + "</label>" : "";
  const flag = (key, label, help) => row(key, label, '<input type="checkbox" role="switch"' +
    id(key, help) + (values[key] ? " checked" : "") + ">", help);
  const number = (key, label, max, help) => row(key, label,
    '<input type="number" inputmode="numeric" step="1" min="0" required max="' + max + '"' +
    id(key, help) + ' value="' + esc(values[key]) + '">', help);
  const line = (key, label, sample) => row(key, label,
    '<input type="text" class="rule" maxlength="1024" spellcheck="false"' +
    id(key) + ' placeholder="' + esc(sample) + '" value="' + esc(values[key]) + '">');
  function rarity(key, label, allowOff) {
    const floors = [1, 10000, 100000, 1000000, 10000000, 100000000, 1000000000];
    if (allowOff) floors.unshift(0);
    return row(key, label, '<select' + id(key) + '>' + floors.map(n =>
      '<option value="' + n + '"' + (n === values[key] ? " selected" : "") + '>' +
      (n ? '1 / ' + n.toLocaleString("ru-RU") : text("Выкл.", "Off")) +
      '</option>').join("") + "</select>");
  }
  function aura() {
    return head(text("Экипированная аура", "Equipped aura")) +
      preview("Редкие ауры могут остаться незамеченными. Проверь уведомление, запись клипа и возврат через Keep Aura.",
              "Rare auras may go undetected. Check the alert, saved clip and Keep Aura restore.",
              '[data-season=notify_aura], [data-season=keep_aura], [data-season=clip_aura]') +
      box(flag("notify_aura", text("Сообщать о смене ауры в Discord", "Notify Discord when the equipped aura changes")) +
          rarity("aura_floor", text("Минимальная редкость для уведомления", "Minimum rarity for alerts"), false)) +
      hint(text("Ручная смена учитывается. Подтверждённый возврат через Keep Aura не вызывает оповещение или запись клипа. Для сообщений включи Discord в уведомлениях.",
        "Manual changes count. A confirmed Keep Aura restore skips the alert and clip. Enable Discord in Notifications to send alerts.")) +
      head(text("Клипы аур", "Aura clips")) +
      box(rarity("clip_aura", text("Минимальная редкость для записи клипа", "Minimum rarity for clips"), true)) +
      hint(text("Запись доступна только в фоновом окне. При смене экипированной ауры, в том числе вручную, макрос сохраняет MP4 без звука — до 45 секунд перед сменой и 5 секунд после.",
        "Recording requires the background window. When you equip an aura manually or automatically, the macro saves a silent MP4 with up to 45 seconds before the change and 5 seconds after.")) +
      hint(text("Видео сохраняется в ~/.local/share/mmacro-linux/clips. В кадре может быть чат.", "Videos are stored in ~/.local/share/mmacro-linux/clips. Chat may appear in clips.")) +
      head(text("Возврат ауры", "Keep Aura")) +
      box(number("keep_aura", text("Ячейка стартовой ауры", "Starting aura slot"), 16,
        text("Aura Storage → Regular. Слева направо, 1–8 в первом ряду, 9–16 во втором. 0 — выключено.",
          "Aura Storage → Regular. Count left to right, 1–8 on the first row and 9–16 on the second. 0 turns this off."))) +
      hint(text("Если аура сменится, макрос вернёт ту, что была надета при запуске. Он проверит название и редкость в выбранной ячейке. Снятие ауры при старте пропускается.",
        "If your aura changes, the macro re-equips the one you started with after checking the name and rarity in this slot. Unequip on startup is skipped.")) +
      (!("eden_watch" in values) ? "" :
        head("Eden") +
        preview("В Limbo макрос может пропустить Eden, уведомление или запись клипа.",
                "In Limbo, Eden detection, alerts or clip recording may fail.",
                '[data-season=eden_watch], [data-season=notify_eden], [data-season=clip_eden]') +
        box(flag("eden_watch", text("Искать Eden в Limbo", "Detect Eden in Limbo")) +
          flag("notify_eden", text("Сообщать об Eden в Discord", "Send Eden alerts to Discord")) +
          flag("clip_eden", text("Сохранять клипы Eden на компьютере", "Save Eden clips on this computer"))) +
        hint(text("Войди в Limbo вручную в фоновом окне игры. Для уведомлений и клипов включи поиск Eden.",
          "Enter Limbo manually in the background game window. Turn on Eden detection for alerts and clips.")));
  }
  function run() {
    if (!("stop_minutes" in values)) return "";
    return head(text("Управление сеансом", "Session controls")) +
      preview("После Auto Rejoin проверь, на какой сервер вернулся персонаж." +
                ("daily_rewards" in values ? " В ночном сценарии проверь получение Daily Rewards." : ""),
              "After Auto Rejoin, check which server you joined." +
                ("daily_rewards" in values ? " Check Daily Rewards during overnight runs." : ""),
              '[data-season=auto_rejoin], [data-season=daily_rewards]') +
      box(flag("daily_rewards", text("Забирать готовые Daily Rewards", "Claim available Daily Rewards"),
          text("Видимое окно Claim проверяется в паузах каждые 15 с. Задания и обби не выполняются.", "Checks the visible Claim window every 15 s while idle. Does not complete tasks or obbies.")) +
        number("stop_minutes", text("Таймер остановки, мин", "Stop timer (minutes)"), 1440,
          text("От 1 до 1440 минут. 0 отключает таймер.", "Enter 1 to 1440 minutes. Set to 0 to turn off the timer.")) +
        flag("auto_play", text("Нажать Play в меню Sol’s RNG", "Press Play in the Sol’s RNG menu")) +
        flag("auto_rejoin", text("Вернуться после вылета", "Rejoin after a crash"),
          text("Укажи ссылку на приватный сервер в разделе «Уведомления»", "Enter a private server link in Notifications"))) +
      hint(text("F1 запускает сеанс, F2 останавливает. Клавиши действуют только в этом окне.",
        "F1 starts and F2 stops the session while this window is active."));
  }
  const plans = planControls({preview, values, text, head, hint, box, flag, number, esc});
  function performance() {
    if (!("performance_mode" in values)) return "";
    return head(text("Производительность", "Performance")) +
      preview("Влияние экономичного режима и лимита FPS на улов за час ещё проверяется.",
              "The effect of power saving and the FPS cap on catches per hour is still being tested.",
              '[data-season=performance_mode], [data-season=background_fps]') +
      box(flag("performance_mode", text("Экономичный режим", "Power saving"),
        text("При нагрузке реже обновлять панель, пассивное наблюдение и фоновые проверки. Показать память и температуру.",
             "Ease off panel updates, passive monitoring and background checks under load. Show RAM and temperature.")) +
        row("background_fps", text("Лимит FPS в фоне", "Background FPS cap"),
          '<select data-season="background_fps">' + [0, 30, 45, 60].map(n =>
            '<option value="' + n + '"' + (n === values.background_fps ? " selected" : "") + '>' +
            (n || text("Выкл.", "Off")) + '</option>').join("") + "</select>")) +
      hint(text("Лимит применяется при новом запуске фонового клиента Flatpak с Vulkan и расширением MangoHud.",
        "The cap applies to the next background Flatpak launch with Vulkan and the MangoHud extension."));
  }
  function offeringBiomes() {
    const raw = values.chalice_biomes;
    const title = text("Биомы для подношения", "Offering biomes");
    const entries = Object.entries(plans.catalog().offerings);
    const chosen = new Set();
    for (const token of raw.trim() ? raw.split(",") : []) {
      const key = token.toUpperCase().replace(/^[^\p{L}\d_]*EVENT[^\p{L}\d_]*/u, "").replace(/[\s_\[\]-]/g, "");
      const entry = entries.find(([name]) => name.replaceAll(" ", "") === key);
      if (!entry) {
        return box(line("chalice_biomes", title, "WINDY, SNOWY")) +
          hint(text("Проверь сохранённые биомы. Для неизвестных названий подношения заблокированы.",
                    "Check your saved biomes. Unrecognized names block offerings."));
      }
      chosen.add(entry[0]);
    }
    return '<details data-fold="offerings"><summary><span>' + title + '</span> · <span>' +
      text("выбрано", "selected") + '</span> <span id="offerCount">' + chosen.size + '</span></summary>' +
      hint(text("Без задания макрос отдаёт один предмет только в отмеченном биоме. Выбор проверяется у чаши.",
                "Without a quest, the macro offers one item only in a selected biome. It checks the current biome at the Grail.")) +
      box('<div class="columns">' + entries.map(([name, item]) =>
        '<label class="row"><span translate="no">' + esc(name) + '<small>× 1 · ' + esc(item) +
        '</small></span><input type="checkbox" data-offering="' + esc(name) + '"' +
        (chosen.has(name) ? ' checked' : '') + '></label>').join("") + '</div>') + '</details>';
  }
  function quests() {
    if (!("auto_delivery" in values)) return "";
    return head(text("Выполнение заданий · экспериментально", "Complete quests · experimental")) +
      hint(text("Маршруты к Граалю с VIP и без VIP экспериментальны и могут работать некорректно. При первом запуске следи за движением персонажа.",
                "Both VIP and regular routes to the Grail are experimental and may not work correctly. Watch your character on the first run.")) +
      hint(text("Если биом сменится в пути, макрос дойдёт до чаши и сверит новый биом с заданием или списком подношений. В NORMAL, AURORA и других биомах без Offer предметы не расходуются.",
                "If the biome changes on the way, the macro finishes the trip and checks the new biome against active quests and selected offerings. It skips NORMAL, AURORA and other biomes without Offer.")) +
      hint(text("Каждое успешное подношение обновляет общий таймер до 60 минут. Сначала действуют исключения по названию и звёздам. Пока действует эффект, макрос пропускает эти биомы и оставляет подходящие задания Resonance на доске. Таймер виден в разделе «Сеанс».",
                "Each successful offering resets the shared timer to 60 minutes. Title and star exclusions apply first. Until the effect expires, the macro skips these biomes and leaves eligible Resonance quests on the board. See Session for the timer.")) +
      preview("Delivery и Resonance могут не распознать выполнение. Проверь прогресс 1/1. Для Auto Chalice сверь расход предмета.",
              "Delivery and Resonance may miss completion. Check for 1/1 progress. For Auto Chalice, verify item use.",
              '[data-season=auto_delivery], [data-season=auto_resonance], [data-season=auto_chalice]') +
      hint(text("Путь от спавна дольше 99 секунд действия NULL. Макрос пропустит выход в NULL, но сможет принести NULL?, если биом начнётся уже в пути и персонаж успеет к чаше.",
                "Walking from spawn takes longer than the 99 seconds of NULL. The macro skips departures in NULL. It can offer NULL? if the biome starts on the way and you reach the Grail in time.")) +
      box(flag("auto_delivery", text("Доставка предметов", "Delivery quests"),
               text("II — Eternal Flame для Stella, IV — Potion of Bound для Lime, V — Warp Potion для Jake. Для Stella нужен открытый портал. I и III выполняй вручную.",
                    "II — Eternal Flame for Stella, IV — Potion of Bound for Lime, V — Warp Potion for Jake. Unlock Stella’s portal first. Complete I and III manually.")) +
          flag("auto_resonance", text("Резонанс у Грааля", "Resonance quests")) +
          flag("auto_chalice", text("Подношение даже без квеста", "Offer even without a quest")) +
          flag("grail_check_inventory", text("Проверять инвентарь перед походом к Граалю", "Check inventory before walking to the Grail"),
               text("Если предмета нет, макрос пропустит поход. Если по пути биом сменился, макрос проверит новый предмет у чаши.",
                    "Skip the trip if the item is missing. If the biome changes on the way, check the new item at the Grail.")) +
          flag("grail_vip_checks", text("Проверять сложные участки VIP-маршрута к Граалю", "Check tricky parts of the VIP route to the Grail"),
               text("По двум кадрам макрос поправит шаг у моста и после лавочки. Если персонаж остался у стены, один раз повторит прыжок на месте. На весь путь доступен один повтор от спавна.",
                    "Checks two frames to adjust movement at the bridge and past the bench. If still at the wall, the macro retries the jump once in place. One restart from spawn is available per trip."))) +
      offeringBiomes() +
      hint(text("Действия могут израсходовать предметы. Отключи Auto Rejoin.",
        "These actions may consume items. Disable Auto Rejoin."));
  }
  function active(include = () => true) {
    const names = {keep_aura:"Keep Aura", clip_aura:"Aura Clips", eden_watch:"Eden",
      notify_eden:text("Уведомления Eden", "Eden alerts"), clip_eden:text("Клипы Eden", "Eden clips"),
      craft_route:text("Маршрут к Стелле", "Route to Stella"),
      auto_play:"Auto Play", auto_rejoin:"Auto Rejoin", stop_minutes:"Stop Timer",
      auto_selector:"Auto Biome Selector", auto_delivery:"Delivery", auto_resonance:"Resonance",
      auto_chalice:"Auto Chalice", auto_pop:"Auto Pop", auto_craft:"Auto Craft",
      auto_heavenly_fp:"Auto Heavenly", merchant_buy:"Merchant Auto Buy", merchant_auto:"Merchant Teleporter",
      merchant_expchat:text("Объявления ExpChat", "ExpChat announcements"), daily_rewards:"Daily Rewards"};
    return Object.entries(names).filter(([key]) => values[key] && include(key)).map(([,name]) => name);
  }
  function sessionOptions() {
    const stable = key => key === "auto_play" || key === "stop_minutes";
    const ready = active(stable);
    const pending = active(key => !stable(key));
    if (values.performance_mode) pending.push(text("Экономичный режим", "Power saving"));
    if (values.background_fps) pending.push(text("Лимит FPS в фоне", "Background FPS cap"));
    if (values.notify_aura) pending.push(text("Уведомления об аурах", "Aura alerts"));
    return (pending.length ? preview(pending.join(", "), pending.map(name => labels[name] || name).join(", "), "#run") : "") +
      (ready.length ? hint(esc(ready.join(" · "))) : "");
  }
  function reset() {
    for (const k of ["daily_rewards","eden_watch","notify_eden","clip_eden","auto_selector","selector_snowy","auto_delivery","auto_resonance","auto_chalice","auto_play","auto_rejoin","auto_pop","auto_craft","auto_heavenly_fp","merchant_buy","merchant_auto","merchant_expchat","craft_route"])
      if (k in values) values[k] = false;
    for (const k of ["keep_aura","clip_aura","stop_minutes"]) if (k in values) values[k] = 0;
  }
  function read(el) {
    const key = el.dataset.season;
    if (!Object.hasOwn(values, key)) return;
    if (el.type === "checkbox") values[key] = el.checked;
    else if (typeof values[key] === "number") {
      if (el.validity.valid && Number.isSafeInteger(Number(el.value))) values[key] = Number(el.value);
    } else values[key] = el.value;
  }
  return {values, labels, aura, run, plans, quests, performance, active, sessionOptions, reset, read, text, flag, line, number, row};
}
