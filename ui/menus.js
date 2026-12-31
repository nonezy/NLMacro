// WebKitGTK versions without customizable select. Keep the native keyboard path.
if (!CSS.supports("appearance: base-select") && "showPopover" in HTMLElement.prototype) {
  const root = document.getElementById("nlm");
  const menu = document.createElement("div");
  menu.className = "options";
  menu.popover = "auto";
  root.append(menu);
  let source = null;
  function closeMenu() {
    if (source) menu.hidePopover();
  }
  // A controller update may replace the select before the user picks a row.
  window.closeNLMenu = (container) => {
    if (source && container.contains(source)) closeMenu();
  };
  menu.addEventListener("beforetoggle", (event) => {
    if (event.newState === "closed") source = null;
  });
  menu.addEventListener("click", (event) => {
    event.stopPropagation();
    const row = event.target.closest("button");
    const field = source;
    if (!row || row.disabled || !field || !menu.matches(":popover-open")) return;
    closeMenu();
    if (!root.contains(field) || field.matches(":disabled")) return;
    // Let the normal change handler transfer focus if it redraws the field.
    field.focus({ preventScroll: true });
    field.value = row.value;
    field.dispatchEvent(new Event("change", { bubbles: true }));
  });
  root.addEventListener("keydown", (event) => {
    if (event.target !== source) return;
    if (event.key.length === 1 || /^(Arrow\w+|Home|End|PageUp|PageDown|Enter|Tab)$/.test(event.key)) closeMenu();
  });
  // Opening on mousedown lets the same pointer release immediately dismiss the popover.
  root.addEventListener("mousedown", (event) => {
    if (event.button === 0 && event.target.closest("select") && !event.target.closest("dialog")) event.preventDefault();
  });
  root.addEventListener("click", (event) => {
    const field = event.target.closest("select");
    if (!field || field.matches(":disabled") || field.closest("dialog") || event.button !== 0 || !event.detail) return;
    event.preventDefault();
    field.focus({ preventScroll: true });
    source = field;
    const rect = field.getBoundingClientRect();
    menu.replaceChildren(
      ...Array.from(field.options, (option) => {
        const row = document.createElement("button");
        row.type = "button";
        row.value = option.value;
        row.disabled = option.matches(":disabled");
        row.textContent = option.text;
        row.setAttribute("aria-pressed", String(option.selected));
        return row;
      }),
    );
    menu.style.minWidth = Math.min(innerWidth - 8, Math.max(168, rect.width)) + "px";
    menu.style.maxHeight = Math.min(264, Math.max(rect.top, innerHeight - rect.bottom) - 8) + "px";
    menu.showPopover();
    const above =
      innerHeight - rect.bottom < menu.offsetHeight + 8 &&
      rect.top > innerHeight - rect.bottom;
    menu.style.top =
      Math.max(4, above ? rect.top - menu.offsetHeight - 4 : rect.bottom + 4) +
      "px";
    menu.style.left =
      Math.max(4, Math.min(rect.left, innerWidth - menu.offsetWidth - 4)) +
      "px";
    menu.style.transformOrigin = above ? "bottom" : "top";
    const selected = menu.querySelector("[aria-pressed=true]");
    menu.scrollTop = selected ? selected.offsetTop - (menu.clientHeight - selected.offsetHeight) / 2 : 0;
  });
  window.addEventListener("resize", closeMenu);
  document.addEventListener(
    "scroll",
    (e) => {
      if (e.target !== menu) closeMenu();
    },
    true,
  );
}
