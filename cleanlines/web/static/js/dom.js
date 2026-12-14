// Small helpers for building the page and formatting values.

// Build an element: el("td", { className: "num" }, "12.00"). Text is added as text, never as
// HTML, so a customer named "<script>" shows as text instead of running. Children may be lists,
// even lists inside lists, and null or false ones are skipped.
export function el(tag, props = {}, ...children) {
  const { dataset, ...rest } = props;
  const node = Object.assign(document.createElement(tag), rest);
  Object.assign(node.dataset, dataset);
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

export function button(label, onclick, className = "secondary") {
  return el("button", { type: "button", className, onclick }, label);
}

export function link(label, href, className = "") {
  return el("a", { href, className }, label);
}

// The API sends money as strings. Number is fine for showing it, never for adding it up:
// all the sums are done by the API.
export function money(amount) {
  return Number(amount).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

// Without the cents, for places where they are only noise.
export function dollars(amount) {
  return money(Math.round(Number(amount))).replace(".00", "");
}

export function percent(value) {
  return `${Number(value)}%`;
}

// "2026-12-13" -> "Dec 13, 2026". Adding a time makes the browser read it as a local date;
// without one it assumes UTC, which shows the day before in America.
export function day(text) {
  if (!text) return "";
  return new Date(`${text}T00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

export function moment(text) {
  return new Date(text).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

// The local date or time in the format the API reads. toISOString() would give UTC instead.
export function localIso(date = new Date()) {
  const two = (number) => String(number).padStart(2, "0");
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`
    + `T${two(date.getHours())}:${two(date.getMinutes())}:${two(date.getSeconds())}`;
}

export function today() {
  return localIso().slice(0, 10);
}

// Dates are text such as "2026-12-13". For counting days they are read as UTC, where every day has
// exactly 24 hours; in local time, the day the clocks change would throw the count off.
export function addDays(text, days) {
  const date = new Date(`${text}T00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function daysBetween(from, to) {
  return Math.round((new Date(`${to}T00:00Z`) - new Date(`${from}T00:00Z`)) / 86_400_000);
}

export function shortDay(text) {
  return new Date(`${text}T00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function dateRange(from, to) {
  return from === to ? shortDay(from) : `${shortDay(from)} to ${shortDay(to)}`;
}

// "in_progress" -> "In progress"
export function words(value) {
  const text = value.replaceAll("_", " ");
  return text[0].toUpperCase() + text.slice(1);
}

export function pill(value) {
  return el("span", { className: `pill ${value}` }, words(value));
}

export function address(record) {
  const region = [record.state, record.postal_code].filter(Boolean).join(" ");
  return [record.street, record.city, region].filter(Boolean).join(", ");
}

export function mapLink(text) {
  return el("a", { href: `https://maps.google.com/?q=${encodeURIComponent(text)}`, target: "_blank", rel: "noopener" }, text);
}

export function empty(text, ...actions) {
  return el("div", { className: "empty" }, el("p", {}, text), actions);
}

export function card(title, actions, ...children) {
  return el("section", { className: "card" },
    el("header", { className: "card-head" }, el("h2", {}, title), el("div", { className: "actions" }, actions)),
    children);
}

// columns: [["Customer"], ["Total", "num"]]. Each row is a list of cells. Every cell also carries
// its column's title, because on a phone style.css stacks the cells and shows the title beside each.
export function table(columns, rows) {
  return el("div", { className: "table-scroll" }, el("table", {},
    el("thead", {}, el("tr", {}, columns.map(([title, className = ""]) => el("th", { className }, title)))),
    el("tbody", {}, rows.map((cells) =>
      el("tr", {}, cells.map((cell, i) => el("td", { className: columns[i][1] ?? "", dataset: { label: columns[i][0] } }, cell)))))));
}

export function showMessage(text, kind = "ok") {
  const box = document.getElementById("message");
  box.textContent = text;
  box.className = kind;
  box.hidden = false;
  clearTimeout(showMessage.timer);
  showMessage.timer = setTimeout(() => (box.hidden = true), kind === "ok" ? 3000 : 8000);
}

// {"line_items": {"0": {"quantity": ["Not a valid number."]}}} -> "line items 1 quantity: Not a valid number."
export function errorText(error) {
  const lines = [];
  const walk = (value, path) => {
    if (Array.isArray(value)) lines.push(`${path.join(" ")}: ${value.join(" ")}`);
    else if (value && typeof value === "object") {
      for (const [key, inner] of Object.entries(value)) {
        const name = /^\d+$/.test(key) ? Number(key) + 1 : key === "_schema" ? "" : key.replaceAll("_", " ");
        walk(inner, [...path, name]);
      }
    }
  };
  walk(error.details, []);
  return lines.length ? lines.join("\n") : error.message;
}

export function showError(error) {
  showMessage(errorText(error), "error");
}
