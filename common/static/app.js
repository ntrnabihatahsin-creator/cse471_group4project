// Small helpers. Every page still works without them.
const $ = (selector) => document.querySelector(selector);

// phone menu
$("#menu")?.addEventListener("click", () => {
  const open = $("#side").classList.toggle("open");
  $("#menu").setAttribute("aria-expanded", open);
});

// phones: give every table cell its column name, so style.css can show each row as a small card
document.querySelectorAll(".table-responsive table").forEach((table) => {
  const names = [...(table.rows[0]?.cells || [])].map((cell) => (cell.tagName === "TH" ? cell.textContent.trim() : ""));
  [...table.rows].forEach((row) => [...row.cells].forEach((cell, n) => {
    if (row.cells.length === names.length) cell.dataset.label = names[n];
  }));
  table.classList.add("cards");
});

// "are you sure?" before a step that cannot be undone
document.querySelectorAll("form[data-ask]").forEach((form) =>
  form.addEventListener("submit", (event) => { if (!confirm(form.dataset.ask)) event.preventDefault(); }));

// a reminder was copied or opened in WhatsApp: show it at once
const reminded = (form) => {
  const note = form?.closest(".todo")?.querySelector("[data-reminded]");
  if (note) note.textContent = "Last reminder: today";
};
document.querySelectorAll("form[target=_blank]").forEach((form) => form.addEventListener("submit", () => reminded(form)));

// search inside a long list of orders
document.querySelectorAll("[data-filter]").forEach((box) => {
  const list = $(box.dataset.filter), all = [...list.options];
  box.addEventListener("input", () => {
    const chosen = list.value, words = box.value.toLowerCase().replaceAll(",", "").split(" ");
    const found = all.filter((o) => !o.value || words.every((word) => o.text.toLowerCase().replaceAll(",", "").includes(word)));
    list.replaceChildren(...found);
    list.value = found.some((o) => o.value === chosen) ? chosen : "";
  });
});

// copy a reminder
document.querySelectorAll("[data-copy]").forEach((button) =>
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      button.textContent = "Copied";
    } catch {
      prompt("Copy this message:", button.dataset.copy);
    }
    if (button.form) {                                             // remember the day, without leaving the page
      const saved = await fetch(button.form.action, { method: "POST", body: new FormData(button.form) }).catch(() => null);
      if (saved?.ok) reminded(button.form);
    }
  }));

$("[data-print]")?.addEventListener("click", () => print());

// after an error, put back what was typed. Forms marked data-kept are filled in by the server instead
const fields = (form) => [...form.elements].filter((box) => box.name && !["hidden", "password", "file"].includes(box.type));
const hidden = (form) => [...form.elements].filter((box) => box.type === "hidden" && box.name !== "csrf_token")
  .map((box) => box.name + "=" + box.value).join();                // which record the form is about
const postForms = [...document.querySelectorAll("form[method=post]")];
const typed = JSON.parse(sessionStorage.getItem("typed") || "null");
sessionStorage.removeItem("typed");
const refused = typed && $(".alert-danger[role=status]") && typed.path === location.pathname && postForms[typed.n];
if (refused && refused.getAttribute("action") === typed.action && !("kept" in refused.dataset)
    && hidden(refused) === typed.hidden && fields(refused).map((box) => box.name).join() === typed.names) {
  fields(refused).forEach((box, n) => {
    if (typeof typed.values[n] === "boolean") box.checked = typed.values[n];
    else box.value = typed.values[n];
  });
  if (refused.closest("details")) refused.closest("details").open = true;
}

// add one more product line, and show the running total
$("[data-add]")?.addEventListener("click", (event) => {
  const lines = $(event.target.dataset.add);
  const copy = lines.lastElementChild.cloneNode(true);
  copy.querySelectorAll("input").forEach((input) => (input.value = ""));
  copy.querySelectorAll("select").forEach((select) => (select.selectedIndex = 0));
  copy.querySelectorAll("small").forEach((note) => note.remove());
  lines.append(copy);
});
const showTotal = () => {
  if (!$("#total")) return;
  let total = 0;
  document.querySelectorAll("#lines .line").forEach((line) => {
    const cost = line.querySelector("[name=cost]");
    const price = cost ? cost.value : line.querySelector("select").selectedOptions[0].dataset.price;
    total += (price || 0) * (line.querySelector("[name=qty]").value || 0);
  });
  if ($("#f-delivery")) total += +$("#f-delivery").value - $("#f-discount").value;    // an order, not a receipt
  $("#total").textContent = "Total ৳" + total.toLocaleString("en-US", { minimumFractionDigits: 2 });
};
["#lines", "#f-delivery", "#f-discount"].forEach((box) => $(box)?.addEventListener("input", showTotal));
if ($("#total")?.textContent === "" && [...document.querySelectorAll("#lines [name=qty]")].some((box) => box.value)) showTotal();

// a customer who returned goods before: advise an advance
const risk = $("#risk");
if (risk) {
  const risky = JSON.parse(risk.dataset.risky);
  const check = () => {
    const returns = risky[$("#f-phone").value.replace(/\D/g, "").replace(/^88/, "")];
    risk.hidden = !returns;
    risk.textContent = `This number returned ${returns} earlier ${returns === 1 ? "order" : "orders"}. Ask for an advance.`;
  };
  $("#f-phone").addEventListener("input", check);
  check();
}

// a second click on Save does nothing while the first one is being saved. What was typed is kept in case of an error
postForms.forEach((form, n) =>
  form.addEventListener("submit", (event) => {
    if (event.defaultPrevented || form.target === "_blank") return;    // WhatsApp opens beside this page, which stays usable
    if (form.dataset.sent) event.preventDefault();
    form.dataset.sent = "1";
    sessionStorage.setItem("typed", JSON.stringify({
      n, path: location.pathname, action: form.getAttribute("action"), hidden: hidden(form), names: fields(form).map((box) => box.name).join(),
      values: fields(form).map((box) => (["checkbox", "radio"].includes(box.type) ? box.checked : box.value)),
    }));
  }));
const allowSending = () => document.querySelectorAll("[data-sent]").forEach((form) => delete form.dataset.sent);
window.addEventListener("pageshow", allowSending);

// payments, a receipt or an order still to save: the browser asks before leaving the page
const unsaved = $("form[data-unsaved]");
if (unsaved) {
  let leaving = false;
  unsaved.addEventListener("submit", () => (leaving = true));
  $("[data-discard]")?.addEventListener("click", () => (leaving = true));
  window.addEventListener("pageshow", () => (leaving = false));
  window.addEventListener("beforeunload", (event) => {
    if (leaving) return;
    event.preventDefault();
    allowSending();
  });
}
