import { api } from "../api.js";
import { card, el, link, money, showError } from "../dom.js";

export async function reportsPage(view) {
  const output = el("div", {});
  async function draw(year) {
    const report = await api.get(`/reports/year-end/${year}`);
    const row = (label, amount, hint) => [el("dt", {}, label, hint ? el("small", {}, hint) : null), el("dd", {}, money(amount))];
    output.replaceChildren(card(`${year} totals`, null,
      el("dl", {},
        row("Revenue", report.revenue, "Payments received, without sales tax"),
        row("Expenses", report.expenses),
        row("Net", report.net),
        row("Sales tax collected", report.sales_tax_collected, "Owed to the state, so not part of revenue")),
      el("p", { className: "hint" }, "Money counts on the day it arrives. Ask your accountant whether your state wants sales tax by invoice date instead."),
      el("div", { className: "actions" },
        link("Download payments (CSV)", `/api/reports/payments/${year}.csv`, "button secondary"),
        link("Download expenses (CSV)", `/api/reports/expenses/${year}.csv`, "button secondary"),
        link("Download sub payments (CSV)", `/api/reports/subcontractors/${year}.csv`, "button secondary"))));
  }
  const thisYear = new Date().getFullYear();
  const picker = el("select", { ariaLabel: "Year" }, [0, 1, 2, 3, 4].map((ago) => el("option", {}, thisYear - ago)));
  picker.onchange = () => draw(picker.value).catch(showError);
  view.append(el("div", { className: "page-head" }, el("h1", {}, "Year-end"), picker), output);
  await draw(thisYear);
}
