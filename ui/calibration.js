// Keep the dialog outside the redrawn tab. Measurements belong to one open dialog.
function calibrationDialog(dialog, post) {
  const find = selector => dialog.querySelector(selector);
  let serial = 0, defaultPoint, closeLabel, cancelLabel, pending;
  const send = (op, args = {}) => post({action: "calibrate", dialog: serial, op, ...args});

  function open(english) {
    if (dialog.open) return;
    const t = (ru, en) => english ? en : ru;
    closeLabel = t("Закрыть", "Close");
    cancelLabel = t("Отменить замер", "Cancel measurement");
    defaultPoint = t("Стандартная точка", "Default point");
    serial++;
    pending = "open";
    dialog.lang = english ? "en" : "ru";
    dialog.setAttribute("aria-describedby", "cal-guide");
    dialog.innerHTML =
      '<div class="cal-head"><h2 id="cal-title" tabindex="-1" autofocus>' + t("Калибровка кнопок", "Calibrate buttons") + '</h2>' +
      '<button data-cal="close" aria-label="' + closeLabel + '" title="' + closeLabel +
      ' (Esc)" aria-keyshortcuts="Escape"><i data-lucide="x" aria-hidden="true"></i></button></div>' +
      '<p id="cal-guide">' + t("Открой меню в игре и нажми здесь «Замерить». За 5 секунд вернись в игру, наведи курсор на кнопку и держи его неподвижно.",
        "Open the game menu, then click Measure here. You have 5 seconds to switch back and point at the button. Hold the pointer still.") + '</p>' +
      '<label for="cal-key">' + t("Кнопка в игре", "Game button") + '</label><select id="cal-key" disabled></select>' +
      '<div class="cal-saved-row"><label for="cal-saved">' + t("Сохранённая точка", "Saved point") + '</label>' +
      '<button data-cal="reset" disabled>' + t("Сбросить точку", "Reset point") + '</button></div>' +
      '<select id="cal-saved" disabled></select>' +
      '<p role="status" tabindex="-1" aria-atomic="true">' + t("Загрузка точек…", "Loading points…") + '</p>' +
      '<div class="cal-buttons"><button data-cal="close">' + closeLabel + '</button>' +
      '<button class="action" data-cal="measure" disabled>' + t("Замерить", "Measure") + '</button>' +
      '<button class="action" data-cal="save" disabled>' + t("Сохранить точку", "Save point") + '</button></div>';
    globalThis.lucide?.createIcons({attrs: {width: 16, height: 16}});
    dialog.showModal();
    dialog.scrollTop = 0;
    send("open");
  }

  function update(state) {
    if (!dialog.open || state.dialog !== serial) return;
    const key = find("#cal-key"), saved = find("#cal-saved");
    if (!key.options.length) {
      for (const [value, name] of Object.entries(state.buttons)) key.add(new Option(name, value));
    }
    key.value = state.key;
    key.disabled = state.measuring;
    if (saved.dataset.key !== state.key || !state.measuring) {
      saved.dataset.key = state.key;
      saved.replaceChildren(...(state.entries.length ? state.entries : [defaultPoint]).map(name => new Option(name)));
      saved.selectedIndex = saved.options.length - 1;
    }
    saved.disabled = state.measuring || !state.entries.length;
    const measure = find("[data-cal=measure]"), save = find("[data-cal=save]");
    measure.disabled = state.measuring;
    save.disabled = state.measuring || !state.measured;
    measure.classList.toggle("primary", !state.measured);
    save.classList.toggle("primary", state.measured);
    find("[data-cal=reset]").disabled = saved.disabled;
    find(".cal-buttons [data-cal=close]").textContent = state.measuring ? cancelLabel : closeLabel;
    const status = find("[role=status]");
    status.textContent = state.message;
    if (state.measuring) return;
    // Keep an explicit Tab to Close. Only advance focus from our temporary target.
    if (pending && document.activeElement === (pending === "open" ? find("#cal-title") : status)) {
      const next = pending === "open" || pending === "choose" ? key : state.measured ? save : measure;
      next.focus();
    }
    pending = null;
  }

  function request(op, args) {
    if (!dialog.open || pending) return;
    pending = op;
    find("[role=status]").focus({preventScroll:true});
    dialog.querySelectorAll("button:not([data-cal=close]), select").forEach(el => el.disabled = true);
    send(op, args);
  }

  function close() {
    if (!dialog.open) return;
    send("close");
    dialog.close();
    // The controller can redraw the page while this dialog is open.
    document.querySelector('#bodyNL [data-act="calibrate"]')?.focus({preventScroll:true});
  }
  dialog.addEventListener("cancel", e => {
    e.preventDefault();
    close();
  });
  dialog.addEventListener("click", e => {
    e.stopPropagation();
    const op = e.target.closest("button:enabled")?.dataset.cal;
    if (!op) return;
    if (op === "close") return close();
    request(op, op === "reset" ? {index: find("#cal-saved").selectedIndex} : {});
  });
  dialog.addEventListener("change", e => {
    e.stopPropagation();
    if (e.target.id === "cal-key" && !e.target.disabled) request("choose", {key: e.target.value});
  });
  return {open, update, opened: () => dialog.open};
}
