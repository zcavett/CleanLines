// The router: decides which screen to show from the part of the address after "#".
//
//   #/jobs/<id>/photos  ->  jobPage(view, "<id>", "photos")
//
// Changing only that part does not reload the page, but the Back button and bookmarks still
// work. Each screen loads what it needs from the API and draws itself into <main>.

import { api } from "./api.js";
import { el, empty, showError } from "./dom.js";
import { catalogPage } from "./views/catalog.js";
import { customerPage, customersPage } from "./views/customers.js";
import { dashboardPage } from "./views/dashboard.js";
import { jobPage } from "./views/job.js";
import { jobsPage } from "./views/jobs.js";
import { moneyPage } from "./views/money.js";
import { reportsPage } from "./views/reports.js";
import { schedulePage } from "./views/schedule.js";
import { subPage, subsPage } from "./views/subs.js";

const routes = [
  [/^\/$/, dashboardPage],
  [/^\/jobs$/, jobsPage],
  [/^\/jobs\/([0-9a-f-]{36})(?:\/(\w+))?$/, jobPage],
  [/^\/schedule$/, schedulePage],
  [/^\/subs$/, subsPage],
  [/^\/subs\/([0-9a-f-]{36})$/, subPage],
  [/^\/customers$/, customersPage],
  [/^\/customers\/([0-9a-f-]{36})$/, customerPage],
  [/^\/money$/, moneyPage],
  [/^\/catalog$/, catalogPage],
  [/^\/reports$/, reportsPage],
];

const main = document.querySelector("main");
let latest = 0;

async function showPage() {
  const path = location.hash.slice(1) || "/";
  for (const item of document.querySelectorAll("nav a")) {
    const target = item.getAttribute("href").slice(1);
    const isCurrent = target === "/" ? path === "/" : path.startsWith(target) || (target === "/schedule" && path.startsWith("/subs"));
    if (isCurrent) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }

  // Draw into a new element and swap it in when ready, so the old screen stays until then. If
  // the user has tapped something else meanwhile, this one is out of date and is dropped.
  const turn = ++latest;
  const view = el("div", { className: "view" });
  try {
    const match = routes.map(([pattern, page]) => [path.match(pattern), page]).find(([found]) => found);
    if (match) await match[1](view, ...match[0].slice(1));
    else view.append(empty("There is no such page."));
  } catch (error) {
    view.append(empty(error.message));
    showError(error);
  }
  if (turn === latest) main.replaceChildren(view);
}

// Screens call this after changing something, to draw themselves again with fresh data.
export async function refresh() {
  const scroll = window.scrollY;
  await showPage();
  window.scrollTo(0, scroll);
}

// Lists come back where you left them: open the tenth job, press Back, and you are still at the
// tenth job. Other screens start at the top.
const LISTS = ["/jobs", "/schedule", "/subs", "/customers", "/money"];
const scrollOf = new Map();

window.addEventListener("hashchange", async (event) => {
  document.querySelector("dialog[open]")?.close();  // a pop-up belongs to the screen it was opened on
  scrollOf.set(new URL(event.oldURL).hash.slice(1), window.scrollY);
  await showPage();
  const path = location.hash.slice(1);
  window.scrollTo(0, LISTS.includes(path) ? scrollOf.get(path) ?? 0 : 0);
});

document.getElementById("log-out").onclick = async () => {
  await api.delete("/session").catch(showError);
  location.href = "/login";
};

api.get("/session").then((user) => (document.getElementById("user-name").textContent = user.name), showError);
showPage();
