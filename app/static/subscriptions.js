(() => {
  const add = document.querySelector("#add-subscription");
  function openForm() {
    if (location.hash === "#add-subscription") {
      add.open = true;
      add.scrollIntoView({block: "start"});
      add.querySelector("input[name=name]").focus({preventScroll: true});
    }
  }
  document.querySelector(".add-link").addEventListener("click", () => { add.open = true; });
  window.addEventListener("hashchange", openForm);
  openForm();
  const filters = document.querySelector(".filters-pop");
  document.addEventListener("click", event => {
    if (!filters.contains(event.target)) filters.open = false;
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && filters.open) {
      filters.open = false;
      filters.querySelector("summary").focus();
    }
  });

  const panel = document.querySelector(".visuals");
  if (!panel) return;
  const detail = document.querySelector(".event-detail");
  const rows = Array.from(detail.querySelectorAll(".sub-event"));
  const choices = Array.from(panel.querySelectorAll("[data-field]"));
  let currency = panel.querySelector("[data-code][aria-pressed=true]").dataset.code;
  let current = null;
  document.querySelector(".shell").classList.add("enhanced");

  // Highlight only the selected share, even when several services bill on the same day.
  function markTimeline(matching) {
    const sums = new Map();
    for (const row of matching) {
      const {bucket, minor} = row.dataset;
      sums.set(bucket, (sums.get(bucket) || 0) + Number(minor));
    }
    const plot = panel.querySelector(".timeline:not([hidden]) .plot");
    if (!plot) return;
    plot.classList.toggle("compare", matching.length > 0);
    for (const button of plot.querySelectorAll(".bar")) {
      const part = sums.get(button.dataset.key) || 0;
      const totalHeight = Number(button.querySelector("rect").getAttribute("height"));
      const height = totalHeight * part / Number(button.dataset.minor);
      const segment = button.querySelector(".portion");
      segment.setAttribute("y", 100 - height);
      segment.setAttribute("height", height);
    }
  }

  function reset() {
    markTimeline([]);
    detail.open = false;
    choices.forEach(choice => choice.setAttribute("aria-pressed", "false"));
    current = null;
  }
  function show(button) {
    const {field, key, label, price} = button.dataset;
    if (current === button) {
      reset();
      return;
    }
    reset();
    current = button;
    if (field) button.setAttribute("aria-pressed", "true");
    const heading = detail.querySelector("h2");
    let count = 0;
    for (const row of rows) {
      row.hidden = row.dataset.currencyCode !== currency || (field && row.dataset[field] !== key);
      if (!row.hidden) count++;
    }
    heading.textContent = (label || "全部明细") + " · " + count + " 笔 · " + currency +
      (price ? " " + price : "");
    if (field === "payment" || field === "category") {
      markTimeline(rows.filter(row => !row.hidden));
    }
    detail.open = true;
    detail.querySelector(".event-rows").scrollTop = 0;
    heading.focus({preventScroll:true});
    if (detail.getBoundingClientRect().top > innerHeight - 150) detail.scrollIntoView({block:"nearest"});
  }
  panel.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    const {code, mode} = button.dataset;
    if (code) {
      reset();
      currency = code;
      panel.querySelectorAll("[data-code]").forEach(tab => tab.setAttribute("aria-pressed", String(tab === button)));
      panel.querySelectorAll("[data-currency]").forEach(block => { block.hidden = block.dataset.currency !== code; });
    } else if (mode) {
      reset();
      panel.querySelectorAll("[data-mode]").forEach(tab => tab.setAttribute("aria-pressed", String(tab === button)));
      panel.querySelectorAll("[data-mix]").forEach(block => { block.hidden = block.dataset.mix !== mode; });
    } else {
      show(button);
    }
  });
  const query = new URLSearchParams(location.search);
  for (const tab of panel.querySelectorAll("[data-mode]")) {
    if (tab.dataset.mode === query.get("group")) tab.click();
  }
  for (const form of document.querySelectorAll(".periods, .sub-filters")) {
    form.addEventListener("formdata", event => {
      event.formData.set("currency", currency);
      event.formData.set("group", panel.querySelector("[data-mode][aria-pressed=true]").dataset.mode);
    });
  }
  for (const block of panel.querySelectorAll(".mix-body")) {
    const arcs = Array.from(block.querySelectorAll("circle"));
    const buttons = Array.from(block.querySelectorAll(".legend-row"));
    function highlight(active) {
      arcs.forEach((arc, index) => arc.classList.toggle("dimmed", active !== null && index !== active));
    }
    buttons.forEach((button, index) => {
      for (const target of [button, arcs[index]]) {
        target.addEventListener("mouseenter", () => highlight(index));
        target.addEventListener("mouseleave", () => highlight(null));
      }
      arcs[index].addEventListener("click", () => show(button));
    });
  }
  detail.querySelector("[data-close]").addEventListener("click", () => {
    current?.focus({preventScroll:true});
    reset();
  });
})();
