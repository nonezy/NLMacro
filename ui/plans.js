// Editors keep the runner's compact on-disk format. Opening a page never rewrites a rule.
function planControls({preview, values, text, head, hint, box, flag, number, esc}) {
  const keys = {pop: "pop_rules", craft: "craft_rules", shop: "buy_rules"};
  const countLimit = kind => kind === "pop" ? data.maxPop : data.maxCount;
  const maxMinutes = 1440;
  let data, tab = "pop", biome, shop, orders, schedule;
  const catalogue = (kind, group) => kind === "pop" ? data.potions :
    kind === "craft" ? data.recipes : data.shops[group];
  const clean = s => s.trim().toUpperCase().replace(/^(?:\[EVENT\]|EVENT(?=[\s:–—-]))[\s:–—-]*/u, "")
    .replaceAll("’", "'").replace(/[\s_\[\]-]/g, "");
  const equal = (list, name) => list.find(x => x.toLowerCase() === name.trim().toLowerCase());

  function parse(kind, raw) {
    if (!raw) return [];
    const rows = [];
    for (const entry of raw.split(/[;\n]/).filter(s => s.trim())) {
      const match = entry.trim().match(/^(?:([^=]+)=)?([^*@~]+)\*\s*([1-9]\d*|MAX)\s*(?:@\s*([1-9]\d*))?(?:~\s*(0|[1-9]\d*))?$/);
      if (!match || (kind === "craft") !== !match[1] || (kind === "shop") !== !!match[4]) return null;
      const minutes = Number(match[5] || 0);
      if ((match[5] && kind !== "craft") || minutes > maxMinutes) return null;
      const max = match[3] === "MAX";
      if (max && kind !== "shop") return null;
      const group = kind === "pop" ? data.biomes.find(name => clean(name) === clean(match[1])) :
        kind === "shop" ? equal(Object.keys(data.shops), match[1]) : "";
      if (group === undefined) return null;
      const item = equal(catalogue(kind, group), match[2]);
      const count = max ? 1 : Number(match[3]), price = Number(match[4] || 0);
      if (!item || count > countLimit(kind) || price > data.maxPrice ||
          rows.some(r => r.group === group && r.item === item)) return null;
      rows.push({group, item, count, price, max, minutes});
    }
    return rows.length && rows.length <= data.maxRows && raw.length <= data.maxLength ? rows : null;
  }

  function syncMerchants(container) {
    // Revoking permission also clears all dependent permissions.
    for (const [key, parent] of [["merchant_auto", "merchant_buy"], ["merchant_expchat", "merchant_auto"]]) {
      if (!(key in values)) continue;
      if (!values[parent]) values[key] = false;
      const input = container?.querySelector('[data-season="' + key + '"]');
      if (input) {
        input.disabled = !values[parent];
        input.checked = values[key];
      }
    }
  }

  function load(catalog) {
    syncMerchants();
    data = catalog;
    orders = {};
    for (const [k, key] of Object.entries(keys)) orders[k] = parse(k, values[key]);
    biome = orders.pop?.[0]?.group || "GLITCHED";
    shop = orders.shop?.[0]?.group || "Mari";
    schedule = [];
    for (const line of values.selector_schedule ? values.selector_schedule.split(";") : []) {
      const m = line.trim().match(/^(\d{1,4})\s*=\s*(.+)$/);
      const target = m && m[2].trim().toUpperCase().replace(/\s+/g," ").replace(/^SANDSTORM$/, "SAND STORM");
      if (!m || !Object.hasOwn(data.drives, target) || schedule.length === 6 ||
          +m[1] > 1440 || +m[1] < (schedule.at(-1)?.minute ?? -60) + 60) {
        schedule = null;
        break;
      }
      schedule.push({minute: +m[1], target});
    }
  }

  function write(kind) {
    if (kind === "drive") {
      values.selector_schedule = schedule.map(r => r.minute + "=" + r.target).join(";");
      return;
    }
    values[keys[kind]] = orders[kind].map(r =>
      (r.group ? r.group + "=" : "") + r.item + "*" + (r.max ? "MAX" : r.count) +
      (kind === "shop" ? "@" + r.price : kind === "craft" && r.minutes ? "~" + r.minutes : "")).join(";");
  }

  const glyph = name => '<i aria-hidden="true" data-lucide="' + name + '"></i>';
  const button = (action, label, content, options = "") =>
    '<button type="button" class="action" data-plan="' + esc(action) + '"' +
    (label ? ' aria-label="' + esc(label) + '"' : '') + ' ' + options + '>' + content + '</button>';
  const pick = (field, label, list, selected, title = x => x) =>
    '<select data-pick="' + field + '" aria-label="' + esc(label) + '">' +
    list.map(x => '<option value="' + esc(x) + '"' + (x === selected ? " selected" : "") +
      '>' + esc(title(x)) + '</option>').join("") + '</select>';
  const numeric = (field, label, n, min, max) => '<input type="number" inputmode="numeric" step="1" required min="' + min +
    '" max="' + max + '" data-amount="' + field + '" aria-label="' + esc(label) + '" value="' + n + '">';
  const groupOf = kind => kind === "pop" ? biome : kind === "shop" ? shop : "";
  const visible = kind => orders[kind]?.filter(r => r.group === groupOf(kind)) || [];
  const remove = (kind, index, label) => button("remove:" + kind + ":" + index,
    text("Убрать " + label, "Remove " + label), glyph("x"));
  function legacy(kind) {
    const key = kind === "drive" ? "selector_schedule" : keys[kind];
    const why = kind === "shop" ?
      text("В старом списке не подтверждены магазин и валюта. Покупки заблокированы. Составь новый список для каждого торговца.",
           "The old list has no verified shop and currency. Purchases are blocked. Rebuild the list for each merchant.") :
      text("Не удалось прочитать список. Сохрани его копию перед заменой.", "Unable to read this list. Keep a copy before replacing it.");
    return box('<div class="row">' + why + '</div><div class="plan-legacy" translate="no">' +
      esc(values[key]) + '</div><div class="row">' +
      button("clear:" + kind, text("Очистить список", "Clear list"), text("Очистить список", "Clear list")) + '</div>');
  }

  function tabs() {
    const sections = [["pop", "Auto Pop", "auto_pop"], ["craft", text("Крафт", "Crafting"), "auto_craft"],
      ["shop", text("Торговцы", "Merchants"), "merchant_buy"]];
    return '<div class="plan-tabs" role="group" aria-label="' + text("Действия с предметами", "Item actions") + '">' +
      sections.filter(([, , key]) => key in values)
      .map(([id, label, key]) => button("tab:" + id, "", label +
        '<span class="plan-dot"' + (values[key] || id === "craft" && values.auto_heavenly_fp ? "" : " hidden") +
        '><span class="plan-active">' + text("Включено", "Enabled") + '</span></span>',
        'aria-pressed="' + (tab === id) + '"')).join("") + '</div>';
  }

  function groupPicker(kind) {
    if (kind === "craft") return "";
    const groups = [...new Set(orders[kind].map(r => r.group))];
    const names = kind === "pop" ? groups : Object.keys(data.shops);
    const buttons = names.map(name => button("group:" + name, "",
      esc(name) + ' <small>' + orders[kind].filter(r => r.group === name).length + '</small>',
      'aria-pressed="' + (name === groupOf(kind)) + '"')).join("");
    const developer = kind === "pop" && data.developerBiomes.includes(biome);
    return (kind === "pop" ? box('<label class="row"><span>' + text("Биом", "Biome") +
      (developer ? "<small>" + text("Этот биом запускают только разработчики игры.",
        "Only the game developers can trigger this biome.") + "</small>" : "") + '</span>' +
      pick("biome", text("Выбрать биом", "Select biome"), data.biomes, biome) + '</label>') : "") +
      (buttons ? '<div class="plan-groups" role="group" aria-label="' +
        (kind === "shop" ? text("Торговцы", "Merchants") : text("Биомы со списками", "Biomes with lists")) +
        '">' + buttons + '</div>' : "");
  }

  const priceLabel = (currency, item = "") => {
    const suffix = item ? " · " + item : "";
    return text("Цена до, " + currency + "/шт." + suffix, "Max price, " + currency + "/item" + suffix);
  };

  function orderRow(kind, r, index, length) {
    const n = index + 1, currency = data.currencies[r.group];
    const label = text("Количество", "Quantity");
    const quantity = (r.max ? "" : '<label class="plan-quantity"><small>' + label + '</small>' +
      numeric("count:" + index, text("Количество · " + r.item, "Quantity · " + r.item),
              r.count, 1, countLimit(kind)) + '</label>') +
      (kind === "shop" ? button("max:" + index, text("Максимум · " + r.item, "Set to Max · " + r.item),
        (r.max ? glyph("check") : "") + text("Максимум", "Set to Max"), 'aria-pressed="' + !!r.max + '"') : "");
    const timer = kind !== "craft" ? "" :
      '<label class="plan-quantity"><small>' + text("Лимит, мин", "Limit, min") + '</small>' +
      numeric("minutes:" + index, text("Лимит в минутах · " + r.item, "Time limit in minutes · " + r.item),
              r.minutes || 0, 0, maxMinutes) + '</label>';
    const price = kind !== "shop" ? "" :
      '<label class="plan-price"><small>' + priceLabel(currency) + '</small>' +
      numeric("price:" + index, priceLabel(currency, r.item), r.price, 1, data.maxPrice) + '</label>';
    return '<div class="row plan-entry plan-' + kind + (r.max ? ' plan-max' : '') +
      '" role="group" aria-label="' + n + ' · ' + esc(r.item) + '"><span class="plan-name"><b>' + n + '</b>' + esc(r.item) +
      '</span>' + price + timer + quantity + '<div class="plan-arrows">' +
      button("up:" + index, text("Выше · " + r.item, "Move up · " + r.item), glyph("arrow-up"), index ? "" : "disabled") +
      button("down:" + index, text("Ниже · " + r.item, "Move down · " + r.item), glyph("arrow-down"), n < length ? "" : "disabled") +
      remove(kind, index, r.item) + '</div></div>';
  }

  function orderList(kind) {
    if (!orders[kind]) return legacy(kind);
    const group = groupOf(kind), all = orders[kind], rows = visible(kind);
    const title = kind === "pop" ? text("Порядок применения · " + biome, "Use order · " + biome) :
      kind === "craft" ? text("Очередь рецептов", "Recipe queue") : text("Список покупок · " + shop, "Shopping list · " + shop);
    const available = catalogue(kind, group);
    const remaining = available.filter(x => !rows.some(r => r.item === x));
    const full = all.length >= data.maxRows;
    const size = " · " + all.length + " / " + data.maxRows;
    const limit = text("Всего строк" + size, "Total rows" + size);
    const empty = '<div class="row"><small>' + (kind === "craft" ?
      text("Выбери рецепт ниже. Повторное нажатие добавит ещё одну штуку.", "Pick a recipe below. Select it again to craft one more.") :
      text("Добавь первый предмет из списка ниже.", "Add your first item below.")) + '</small></div>';
    let add = "";
    if (kind === "craft") {
      add = head(text("Рецепты Стеллы", "Stella’s recipes")) +
        '<div class="plan-recipes">' + available.map(item => {
          const row = rows.find(r => r.item === item);
          return button("recipe:" + item, text("Добавить", "Add") + " · " + item,
            esc(item) + glyph("plus"), (row ? row.count >= data.maxCount : full) ? "disabled" : "");
        }).join("") + '</div>';
    } else if (!full && remaining.length) {
      const label = kind === "shop" ? text("Товар", "Product") : text("Зелье", "Potion");
      const addLabel = text("Добавить", "Add");
      add = '<div class="row plan-add"><label class="plan-new"><small>' + label + '</small>' +
        pick("new", label, remaining, remaining[0]) + '</label>' +
        (kind === "shop" ? '<label class="plan-price"><small>' + priceLabel(data.currencies[group]) +
          '</small><input type="number" inputmode="numeric" data-price min="1" max="' + data.maxPrice + '"></label>' : "") +
        button("add", addLabel, glyph("plus") + addLabel) + '</div>';
    }
    const cap = full ? text("Достигнут общий лимит строк. Удали строку, чтобы добавить новый предмет.",
      "The list is full. Remove a row to add a new item.") : "";
    const currency = data.currencies[group];
    const budget = kind === "shop" ? box(number(group === "Mari" ? "buy_budget" : "jester_budget",
      text("Лимит за сеанс · " + currency, "Session budget · " + currency), data.maxPrice,
      text("Общий бюджет на все товары у " + group + ". Для непустого списка укажи сумму больше нуля.",
           "Total for all items from " + group + ". A nonempty list requires a budget above zero."))) : "";
    return groupPicker(kind) + budget + head(title + '<small>' + limit + '</small>') +
      box((rows.map((r, i) => orderRow(kind, r, i, rows.length)).join("") || (cap ? "" : empty)) +
          (cap ? '<div class="row"><small>' + cap + '</small></div>' : "") +
          (kind === "craft" ? "" : add)) + (kind === "craft" ? add : "");
  }

  function items({count, unit} = {}) {
    if (!("auto_pop" in values)) return "";
    const total = (count * unit).toLocaleString("en-US");
    let page;
    if (tab === "pop") {
      page = preview("После Auto Pop проверь, что персонаж остался у воды и снова забросил удочку.",
                     "After Auto Pop, check that your character stayed by the water and cast again.",
                     '[data-season=auto_pop]') +
        box(flag("auto_pop", "Auto Pop", text("Один раз за сеанс для каждого биома. Зелья применяются сверху вниз по одному. Введи от 1 до " + data.maxPop + " в каждой строке.",
        "Once per biome per session. Uses potions one at a time, top to bottom. Enter 1 to " + data.maxPop + " per row."))) +
        orderList("pop") + hint(text("Выбери для каждого биома только одно из двух зелий — Heavenly или Oblivion. Разные уровни Fortune между собой не суммируются. Для Haste действует то же правило. При смене биома или неподтверждённом применении макрос пропустит остаток очереди.",
          "Choose either Heavenly or Oblivion for each biome. Different tiers of Fortune do not stack with each other. The same applies to Haste. A biome change or an unverified use skips the rest of the queue."));
    } else if (tab === "craft") {
      const single = values.craft_single;
      const mode = text("Что скрафтить", "What to craft");
      page = preview("При первом крафте у Стеллы проследи за маршрутом и проверь результат у котла.",
                     "On your first craft at Stella, watch the route and check the result at the cauldron.",
                     '[data-season=auto_craft], [data-season=craft_route]') +
        box(flag("auto_craft", text("Крафт у Стеллы", "Craft at Stella"),
                       text("Макрос выполнит выбранный план один раз за сеанс. Выключатель не меняет Auto в игре.",
                            "Runs the selected plan once per session. This switch leaves Stella’s in-game Auto setting unchanged.")) +
                 '<label class="row"><span>' + mode + '</span>' +
                 pick("recipe", mode, ["", ...data.recipes], single,
                   name => name ? name + " ×1" : text("Вся очередь", "Full queue")) + '</label>' +
                 flag("craft_route", text("Пройти маршрут к Стелле", "Walk to Stella"),
                      text("Для маршрута нужен открытый голубой портал. Без маршрута открой котёл до запуска.",
                           "The route needs the blue portal unlocked. If the route is off, open the cauldron before starting."))) +
        (single ? hint(text("Один крафт при следующем запуске. Очередь сохранена и пропускается.",
                            "Crafts one item on the next run. Your saved queue is skipped.")) :
          hint(text("Лимит действует на всю строку после открытия котла. 0 — без ограничения. Когда время выйдет, макрос пропустит остаток строки. Если крафт не подтверждён, макрос остановится.",
                    "The limit covers the entire row after opening the cauldron. Zero means no limit. On timeout, remaining items in the row are skipped. Unconfirmed crafting stops the macro.")) +
          orderList("craft")) +
        head("Auto Heavenly") +
        preview("Auto Heavenly может потратить FP без готового зелья. Проверь баланс и сообщение Auto Crafted.",
                "Auto Heavenly may spend FP without completing the potion. Check your balance and the Auto Crafted message.",
                '[data-season=auto_heavenly_fp]') +
        box(flag("auto_heavenly_fp", text("Auto Heavenly · " + count + " Lucky Potion у Flarg за " + total.replaceAll(",", " ") + " FP",
          "Auto Heavenly · " + count + " Lucky Potions from Flarg for " + total + " FP"),
          text("Включи Auto у Стеллы. При любой нехватке — вся партия по " + unit + " FP за штуку. Одна попытка за запуск.",
            "Enable Auto at Stella. Any shortfall triggers the full batch at " + unit + " FP each. One attempt per run."))) +
        hint(text("Оставь игровые уведомления видимыми. Если у Стеллы видно пополнение Lucky Potion для Heavenly, макрос остановится до покупки. Списание FP и уведомление о крафте проверяются отдельно.",
          "Keep game notifications visible. A Lucky Potion addition to Heavenly at Stella stops the macro before purchase. Payment and the crafting notification are checked separately."));
    } else {
      page = preview("Поездки к Mari и Jester и распознавание чека Jester могут работать некорректно. Перед повторной покупкой проверь баланс и инвентарь.",
                     "Trips to Mari and Jester and Jester receipt detection may fail. Check your balance and inventory before buying again.",
                     '[data-season=merchant_buy], [data-season=merchant_auto], [data-season=merchant_expchat]') +
        box(flag("merchant_buy", text("Покупки у Mari и Jester", "Buy from Mari and Jester"),
        text("Без телепорта открой магазин с количеством 1 перед стартом. Макрос выполнит список этого магазина один раз.",
             "Without teleport, open the shop at quantity 1 before starting. Its list runs once.")) +
        flag("merchant_auto", text("Использовать Merchant Teleporter", "Use Merchant Teleporter"),
          text("Экспериментально. Включи покупки, добавь товары и запусти Nightcap из NLMacro. Телепорт срабатывает только по журналу Nightcap. Чат можно закрыть. Одна попытка на торговца за сеанс.",
               "Experimental. Enable purchases, add items and launch Nightcap from NLMacro. Only Nightcap log entries trigger trips. You can close game chat. One attempt per merchant per run.")) +
        flag("merchant_expchat", text("Объявления из журнала ExpChat", "Announcements from the ExpChat log"),
          text("Телепорт также сработает при точном совпадении строки о Mari или Jester. В журнале нет автора, поэтому игрок может имитировать объявление. Лучше использовать приватный сервер. Перед покупкой макрос проверит торговца, цену и бюджет.",
               "An exact match for a Mari or Jester announcement can also trigger a trip. The log omits the sender, so a player can imitate the announcement. A private server is safer. The macro checks the merchant, price and budget before buying."))) +
        orderList("shop") + hint(text("Товары дороже указанной цены за штуку пропускаются. При бюджете 500 и цене 100 можно купить до 5 штук по одной.",
          "Items above the unit price limit are skipped. A budget of 500 at 100 each buys up to 5 individual units.")) +
        hint(text("«Максимум» выбирает всю партию через Set to Max в игре. Если количество не изменилось, сумма не подтверждена или превышен бюджет, макрос пропустит покупку. Нажми «Максимум» ещё раз, чтобы задать количество.",
          "Set to Max selects the entire batch in the shop. An unchanged quantity, unverified total or insufficient budget skips the purchase. Press again to enter a quantity."));
    }
    return tabs() + '<div class="plan-body">' + page + '</div>' +
      hint(text("Для расхода предметов и валюты отключи Auto Rejoin.", "Disable Auto Rejoin before using items or spending currency."));
  }

  function selector() {
    if (!("auto_selector" in values)) return "";
    const title = head("Biome Selector") +
      preview("Расход последнего Drive может остаться без подтверждения. Проверь инвентарь перед повторным запуском.",
              "Use of the last Drive may go unconfirmed. Check inventory before restarting.",
              '[data-season=auto_selector]') +
      box(flag("auto_selector",
      text("Менять биом по расписанию", "Change biome on a schedule"),
      text("Экспериментальная функция. Смена биома с расходом Drive пока не проверена в игре. Нужны Biome Selector и один подходящий Drive на каждую смену. Время считается от запуска сеанса.",
           "Experimental. Switching biomes with a Drive has not been tested in game. You need a Biome Selector and one matching Drive per change. Times are relative to session start.")) +
        flag("selector_snowy", text("Зимний режим · запуск из SNOWY", "Winter mode · start from SNOWY"),
          text("Во время XMAS базовый биом — SNOWY. Сними с него защиту и убери SNOWY из целей. После события выключи этот режим.",
               "During XMAS the base biome is SNOWY. Remove the SNOWY hold and any SNOWY targets. Turn this off after the event.")));
    if (!schedule) return title + legacy("drive");
    const rows = schedule.map(({minute, target}, i) =>
      '<div class="row plan-entry"><label class="plan-price"><small>' + text("Через, мин", "After, min") +
      '</small>' + numeric("minute:" + i, text("Через, мин · Смена " + (i+1), "After, min · Change " + (i+1)), minute,
        (schedule[i-1]?.minute ?? -60) + 60, (schedule[i+1]?.minute ?? 1500) - 60) +
      '</label><div class="plan-drive">' + pick("drive:" + i, text("Биом · Смена " + (i+1), "Biome · Change " + (i+1)), Object.keys(data.drives), target) +
      '<small>' + esc(data.drives[target]) + '</small></div>' + remove("drive", i, target) + '</div>').join("");
    const add = text("Добавить смену", "Add change");
    return title + box(rows + '<div class="row plan-add">' + button("drive", add, glyph("plus") + add,
      schedule.length >= 6 || schedule.at(-1)?.minute > 1380 ? "disabled" : "") + '<small>' +
      text("До 6 смен с интервалом от 60 минут", "Up to 6 changes at least 60 minutes apart") + '</small></div>') +
      hint(text("0 минут — первая возможность после запуска. Макрос ждёт незащищённый NORMAL, в зимнем режиме — только SNOWY. Из пропущенных смен выполняется последняя.",
        "0 minutes means the first opportunity after launch. Waits for unprotected NORMAL, or only SNOWY in winter mode. Only the latest missed entry runs.")) +
      hint(text("Для первой смены через полчаса укажи 30, для следующей — 90 или больше. Если до выбора Drive видна перезарядка, макрос отложит смену. Время следующей проверки видно на вкладке «Сеанс».",
        "For a first change after half an hour, enter 30, then 90 or later. A cooldown detected before Drive selection postpones the change. See Session for the next check.")) +
      hint(text("Личная перезарядка длится час, серверная — 20 минут. Любая смена может дать GLITCHED, а STARFALL — ещё и SINGULARITY.",
        "Personal cooldown lasts one hour and server cooldown lasts 20 minutes. Any change can yield GLITCHED. STARFALL can also yield SINGULARITY."));
  }

  function click(el, content) {
    const [op, arg, num] = el.dataset.plan.split(":");
    const rows = visible(tab);
    if (op === "tab") tab = arg;
    else if (op === "group") {
      if (tab === "pop") biome = arg;
      else shop = arg;
    } else if (op === "max" && tab === "shop") {
      rows[+arg].max = !rows[+arg].max;
      write(tab);
    } else if (op === "clear") {
      if (arg === "drive") schedule = [];
      else orders[arg] = [];
      write(arg);
    } else if (op === "drive") {
      const minute = (schedule.at(-1)?.minute ?? -60) + 60;
      if (schedule.length < 6 && minute <= 1440) {
        schedule.push({minute, target:values.selector_snowy ? "STARFALL" : "SNOWY"});
        write("drive");
      }
    } else if (op === "remove") {
      if (arg === "drive") schedule.splice(+num, 1);
      else orders[arg].splice(orders[arg].indexOf(rows[+num]), 1);
      write(arg);
    } else if (op === "up" || op === "down") {
      const all = orders[tab], a = all.indexOf(rows[+arg]);
      const b = all.indexOf(rows[+arg + (op === "up" ? -1 : 1)]);
      if (a >= 0 && b >= 0) [all[a], all[b]] = [all[b], all[a]];
      write(tab);
    } else if (op === "add" || op === "recipe") {
      const item = arg || content.querySelector('[data-pick="new"]').value;
      const price = content.querySelector("[data-price]");
      if (price && (!price.value || !price.validity.valid)) {
        price.setCustomValidity(price.value ? "" : text("Укажи максимальную цену.", "Enter a maximum price."));
        price.reportValidity();
        price.setCustomValidity("");
        return false;
      }
      const prev = rows.find(r => r.item === item);
      if (prev && prev.count < countLimit(tab)) prev.count++;
      else if (!prev && orders[tab].length < data.maxRows)
        orders[tab].push({group:groupOf(tab), item, count:1, price:price?.valueAsNumber || 0});
      write(tab);
    }
    return true;
  }

  // Rows are reindexed on every move. Keep keyboard focus with the moved item.
  function refocus(button, content) {
    const key = button.dataset.plan;
    const [op, arg, index] = key.split(":");
    const action = id => content.querySelector('[data-plan="' + CSS.escape(id) + '"]:enabled');
    let target;
    if (op === "up" || op === "down") {
      const next = Number(arg) + (op === "up" ? -1 : 1);
      target = action(op + ":" + next) || action((op === "up" ? "down" : "up") + ":" + next);
    } else if (op === "remove") {
      const size = arg === "drive" ? schedule.length : visible(arg).length;
      const next = Math.min(Number(index), size - 1);
      // Avoid focusing another destructive action after removing a row.
      target = content.querySelector('[data-plan="remove:' + arg + ':' + next + '"]')
        ?.closest(".plan-entry")?.querySelector("input");
    } else target = action(key);
    if (!target && op === "drive") target = content.querySelector('[data-amount="minute:' + (schedule.length - 1) + '"]');
    target ||= content.querySelector('[data-pick="new"],[data-plan="drive"]:enabled,[data-plan^="recipe:"]:enabled') ||
      content.querySelector(".plan-entry input") || content.querySelector(".plan-tabs [aria-pressed=true]");
    target?.focus({preventScroll:true});
    target?.scrollIntoView({block:"nearest", inline:"nearest"});
  }

  function change(el) {
    const [field, n] = el.dataset.pick.split(":");
    if (field === "new") return false;
    if (field === "biome") biome = el.value;
    if (field === "recipe") values.craft_single = el.value;
    if (field === "drive") {
      schedule[+n].target = el.value;
      write("drive");
    }
    return true;
  }

  function input(el, content) {
    if (!el.validity.valid || !Number.isSafeInteger(el.valueAsNumber)) return;
    const [field, n] = el.dataset.amount.split(":");
    if (field === "count" || (field === "minutes" && tab === "craft")) {
      visible(tab)[+n][field] = el.valueAsNumber;
      write(tab);
    } else if (field === "price") {
      visible("shop")[+n].price = el.valueAsNumber;
      write("shop");
    } else {
      schedule[+n].minute = el.valueAsNumber;
      write("drive");
      const prev = content.querySelector('[data-amount="minute:' + (+n-1) + '"]');
      const next = content.querySelector('[data-amount="minute:' + (+n+1) + '"]');
      if (prev) prev.max = el.valueAsNumber - 60;
      if (next) next.min = el.valueAsNumber + 60;
      content.querySelector('[data-plan="drive"]').disabled = schedule.length >= 6 || schedule.at(-1).minute > 1380;
    }
  }

  return {load, syncMerchants, items, selector, click, refocus, change, input, catalog: () => data};
}
