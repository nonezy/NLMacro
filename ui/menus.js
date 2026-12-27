// WebKitGTK versions without customizable select. Keep the native keyboard path.
if (HTMLElement.prototype.showPopover && !CSS.supports("appearance: base-select")) {
  const root = document.getElementById("nlm");
  const menu = document.createElement("div");
  menu.className = "options";
  menu.popover = "auto";
  root.append(menu);
  root.addEventListener("mousedown", (event) => {
    const field = event.target.closest("select");
    if (!field || event.button !== 0) return;
    event.preventDefault();
    field.focus();
    const rect = field.getBoundingClientRect();
    menu.replaceChildren(
      ...Array.from(field.options, (option) => {
        const row = document.createElement("button");
        row.type = "button";
        row.textContent = option.text;
        row.setAttribute("aria-pressed", String(option.selected));
        row.onclick = (e) => {
          e.stopPropagation();
          menu.hidePopover();
          field.value = option.value;
          field.dispatchEvent(new Event("change", { bubbles: true }));
        };
        return row;
      }),
    );
    menu.style.minWidth = Math.max(168, rect.width) + "px";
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
    menu
      .querySelector("[aria-pressed=true]")
      ?.scrollIntoView({ block: "nearest" });
  });
  window.addEventListener("resize", () => menu.hidePopover());
  document.addEventListener(
    "scroll",
    (e) => {
      if (e.target !== menu) menu.hidePopover();
    },
    true,
  );
}
