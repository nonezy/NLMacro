// Display only the controller's local summary. Pairing codes stay in the consent dialog.
function phoneView({preview, phone = {}, text, esc, icon}) {
  const {connected, connecting, paired, personal, statusOnly} = phone;
  const device = phone.device && !personal ? '<bdi>' + esc(phone.device) + '</bdi>' : '';
  const panel = '<code>/nl panel</code>';
  const symbol = name => `<span class="phone-symbol" aria-hidden="true">${icon(name)}</span>`;
  const connection = connected ? text("На связи", "Online") :
    connecting ? text("Подключаемся…", "Connecting…") :
    paired || personal ? text("Команды выключены", "Control off") :
    text("Без привязки", "Not linked");
  const title = device || (personal ? text("Свой бот Discord", "Personal Discord bot") :
                                       text("Управление через Discord", "Control via Discord"));
  const hint = connected ?
    (personal ? text("Отправь своему боту <code>/help</code> в личных сообщениях.",
                     "Send <code>/help</code> to your bot in a direct message.") :
      text("В личке с NLMacro введи " + panel + " и выбери этот компьютер.",
           "Open " + panel + " in your NLMacro DMs and select this computer.")) :
    connecting ? text("Оставь окно управления открытым и дождись ответа бота.",
                      "Keep the control window open while you wait for the bot to respond.") :
    personal ? text("Укажи свой Discord ID и токен бота в окне управления.",
                    "Enter your Discord ID and bot token in the control window.") :
    paired ? text("Этот компьютер уже привязан к Discord. Выбери, какие команды разрешить с телефона.",
                  "This computer is linked to Discord. Choose which commands to allow from your phone.") :
      text("В личке с ботом NLMacro можно проверить статус и остановить макрос. Вебхук не нужен.",
           "Check status and stop the macro in a DM with the NLMacro bot. No webhook needed.");
  const button = connected ? text("Изменить разрешения", "Manage permissions") :
    connecting ? text("Открыть настройки", "Open settings") :
    paired || personal ? text("Настроить доступ", "Set permissions") : text("Подключить телефон", "Set up phone control");
  const hero = `
    <div class="phone-hero">
      <div class="phone-identity">
        <h2>${title}</h2>
        <div class="phone-state" role="status">${connection}</div>
      </div>
      <p>${hint}</p>
      <button type="button" data-act="remote-control" aria-haspopup="dialog">
        ${symbol(connected || paired || personal ? "sliders-horizontal" : "link-2")}${button}
      </button>
      ${phoneIllustration()}
    </div>`;
  function permissions() {
    const entry = (glyph, name, on, value) =>
      `<div><dt>${symbol(glyph)}${name}</dt><dd class="${on ? 'phone-allowed' : ''}">${on ?
        value || text("Разрешено", "Allowed") : text("Выключено", "Off")}</dd></div>`;
    const start = phone.start && !statusOnly;
    const profile = start && phone.profile ?
      `<p class="phone-profile">${symbol("timer")}<span>${text("Профиль", "Profile")} <strong><bdi>${esc(phone.profile)}</bdi></strong> ${text("на", "for")} ${esc(phone.minutes)}&nbsp;${text("мин", "min")}</span></p>` : "";
    const focus = start && phone.mode === "nightcap" ?
      text("Для запуска оставь Sol’s RNG на переднем плане в том же окне Nightcap.",
           "To start, keep Sol’s RNG in the foreground in the original Nightcap window.") : "";
    return `
      <h3>${statusOnly ? text("Доступны только статус и остановка", "Only status and stop are enabled") :
                        text("Разрешения на этом компьютере", "Permissions on this computer")}</h3>
      <dl class="phone-permissions">
        ${entry("circle-stop", text("Статус и остановка", "Status and stop"), true)}
        ${entry("play", text("Запуск профиля", "Start a profile"), start,
          phone.repeat ? text("До отзыва", "Until revoked") : text("Один раз", "Once"))}
        ${entry("camera", text("Снимки фоновой игры", "Background game screenshots"), phone.images && !statusOnly)}
        ${entry("refresh-cw", text("Повторный вход в игру", "Rejoin game"), phone.rejoin && !statusOnly)}
      </dl>${profile}
      ${focus ? '<p class="phone-focus">' + focus + '</p>' : ''}
      ${note(text("Чтобы изменить права, нажми «Отключить» в окне управления. Если закрыть окно, команды отключатся, а макрос продолжит работу.",
                  "Click Disconnect in the control window to change permissions. Closing that window disables commands and leaves the macro running."))}`;
  }
  function note(message) {
    return `<p class="phone-note">${symbol("shield-check")}<span>${message}</span></p>`;
  }
  function setup() {
    const step = (header, detail) => `<li><strong>${header}</strong><p>${detail}</p></li>`;
    const link = personal ? "" : paired ?
      step(text("Если нужен запуск, открой игру", "Open the game to allow Start"),
           text("Подойдёт Nightcap в Hyprland или фоновое окно NLMacro. Для статуса и остановки игра не нужна.",
                "Use Nightcap on Hyprland or NLMacro’s background window. Status and Stop work without a game.")) :
      step(text("Получи код в Discord", "Get a code in Discord"),
           text("В личке с NLMacro введи <code>/nl pair</code> и дай компьютеру уникальное имя.",
                "DM NLMacro <code>/nl pair</code> and give this computer a unique name."));
    return `
      <h3>${paired || personal ? text("Как включить команды", "Enable commands") : text("Первое подключение", "First connection")}</h3>
      <ol class="phone-guide" role="list">
        ${link}
        ${step(text("Выбери разрешения", "Choose permissions"),
          (paired || personal ? "" : text("В течение 5 минут введи код на компьютере и нажми «Привязать». ",
                                          "Enter the code on the computer within 5 minutes and click Pair. ")) +
          text("Отметь нужные действия и нажми «Включить до закрытия окна».",
               "Select the actions to allow, then click Enable until closed."))}
        ${step(text("Проверь связь с телефона", "Check the connection on your phone"),
          personal ? text("Отправь своему боту <code>/status</code> в личных сообщениях.",
                          "DM your bot <code>/status</code>.") :
          text("Оставь окно управления открытым. В личке введи " + panel + ", выбери компьютер и нажми «Статус».",
               "Keep the control window open. In your DMs, use " + panel + ", choose this computer and tap Status."))}
      </ol>
      ${note(personal ? text("Не отправляй токен в Discord. Для общего бота NLMacro токен не нужен.",
                            "Keep the token out of Discord. The shared NLMacro bot needs no token.") :
             paired ? text("Команда <code>/nl devices</code> покажет все твои компьютеры. На каждом из них доступ настраивается отдельно.",
                           "Use <code>/nl devices</code> to see linked computers. Each device has its own permissions.") :
             text("У каждого компьютера свой код. Привязывай устройства только к своему аккаунту Discord. Никому не передавай код.",
                  "Each computer has its own code. Link devices to your own Discord account and keep the code private."))}`;
  }
  const notice = preview("Команды и снимки через Discord могут задержаться. После Stop проверь статус. При обрыве связи останови макрос на ПК.",
                         "Discord commands and screenshots may be delayed. Check status after Stop. If disconnected, stop the macro on the PC.",
                         '[data-act=remote-control]');
  return `<section class="phone-view${connected ? " phone-online" : ""}" translate="no">${notice}${hero}${connected ? permissions() : setup()}</section>`;
}

// A miniature of the desktop and phone, with the same link indicator as the status line.
function phoneIllustration() {
  return `<svg class="phone-art" viewBox="0 0 240 172" fill="none" aria-hidden="true" focusable="false">
    <rect x="24" y="36" width="160" height="92" rx="8" fill="#191c30" stroke="#9691cf" stroke-width="2"/>
    <rect x="30" y="42" width="148" height="80" rx="3" fill="#393665"/>
    <circle cx="66" cy="68" r="13" fill="#e1deff"/>
    <path d="M30 90 49 81 76 94 116 62 155 94H30Z" fill="#837cca"/>
    <path d="M30 78 87 100 149 76 164 83V103H30Z" fill="#282849"/>
    <path d="M30 100H164V122H33Q30 122 30 119Z" fill="#5c579e"/>
    <path d="M52 106h28m-21 7h14" stroke="#c1bbfa" stroke-width="2" stroke-linecap="round"/>
    <path d="M12 128H196L188 136H20Z" fill="#9691cf"/>
    <rect x="151" y="26" width="66" height="120" rx="12" fill="#191c30" stroke="#b5afff" stroke-width="3"/>
    <path d="M177 36h14m-17 100h20" stroke="#9691cf" stroke-width="3" stroke-linecap="round"/>
    <path d="M174 68h20a9 9 0 0 1 9 9v10a9 9 0 0 1-9 9h-11l-11 8v-8a9 9 0 0 1-7-9V77a9 9 0 0 1 9-9Z" fill="#b5afff"/>
    <path d="M178 80v4m12-4v4" stroke="#191c30" stroke-width="4" stroke-linecap="round"/>
    <circle cx="201" cy="68" r="6" class="phone-light" stroke="#191c30" stroke-width="3"/>
  </svg>`;
}
