// A swimlane chart: one row ("lane") for each person or job, one column for each day, and a bar
// for each piece of work. The browser's CSS grid does the layout: a bar only says which columns
// it covers, and bars that would overlap go on separate rows. On a phone style.css turns the
// same elements into a plain list, because eight weeks do not fit across a hand.

import { addDays, dateRange, daysBetween, el, shortDay, today } from "./dom.js";

// lanes:   [{ label, detail, href, items }]
// start:   the first day shown, a Monday
// weeks:   how many weeks to show
// text:    (item) => [title, smaller text]
// onOpen:  (item) => ..., when a bar is clicked
// onMove:  (item, days) => ..., when a bar is dragged sideways with the mouse
export function timeline({ lanes, start, weeks, text, onOpen, onMove }) {
  const days = weeks * 7;
  const now = daysBetween(start, today());
  const head = el("div", { className: "lane lane-head" }, el("div", {}),
    el("div", { className: "track" }, Array.from({ length: weeks }, (_, week) =>
      el("span", { style: `grid-column: ${week * 7 + 1} / span 7` }, shortDay(addDays(start, week * 7))))));

  const node = el("div", { className: "timeline" }, head, lanes.map((lane) =>
    el("div", { className: `lane ${lane.className ?? ""}` },
      el("div", { className: "lane-label" },
        lane.href ? el("a", { href: lane.href }, lane.label) : el("strong", {}, lane.label),
        lane.detail ? el("small", {}, lane.detail) : null),
      el("div", { className: "track" }, lane.items.map((item) => bar(item))))));
  node.style.setProperty("--days", days);
  node.style.setProperty("--weeks", weeks);
  node.style.setProperty("--now", now);
  if (now >= 0 && now < days) node.classList.add("has-today");

  function bar(item) {
    const { work, warnings } = item;
    // A bar that starts before the first day shown, or ends after the last, is cut off there.
    const first = Math.max(0, daysBetween(start, work.start_on));
    const last = Math.min(days - 1, daysBetween(start, work.end_on));
    // A bar of a day or two is too narrow to read. Its text goes beside it, in extra columns, and
    // style.css colours only the part that is really work (--part).
    const length = last - first + 1;
    const isShort = length < days / 10;
    const room = isShort ? Math.min(length + Math.ceil(days / 7), days - first) : length;
    const [title, detail] = text(item);
    const dates = dateRange(work.start_on, work.end_on);
    const classes = ["work-bar", work.own_crew && work.status !== "done" ? "crew" : work.status,
      warnings.length ? "warn" : "", isShort ? "short" : "", item.job_status === "lead" || item.job_status === "estimating" ? "tentative" : ""];
    const node = el("button", {
      type: "button", className: classes.filter(Boolean).join(" "), style: `grid-column: ${first + 1} / span ${room}; --part: ${(length / room) * 100}%`,
      title: [title, detail, dates, ...warnings.map((warning) => warning.text)].filter(Boolean).join("\n"),
    }, el("b", {}, title), el("span", {}, detail), el("time", {}, dates));
    let dragged = false;
    node.onclick = () => { if (!dragged) onOpen(item); };

    // Dragging, with a mouse only: on a touch screen the same movement scrolls the page. The
    // dates can also be changed in the form, so nobody needs the mouse.
    node.onpointerdown = (event) => {
      dragged = false;
      if (event.pointerType !== "mouse" || event.button !== 0 || work.status === "done") return;
      const column = node.parentElement.clientWidth / days;
      let moved = 0;
      node.setPointerCapture(event.pointerId);  // keep getting moves when the mouse leaves the bar
      node.onpointermove = (move) => {
        moved = Math.round((move.clientX - event.clientX) / column);
        if (moved) dragged = true;
        node.style.transform = `translateX(${moved * column}px)`;  // jumps a whole day at a time
      };
      node.onpointerup = node.onpointercancel = (end) => {
        node.onpointermove = node.onpointerup = node.onpointercancel = null;
        node.style.transform = "";
        if (moved && end.type === "pointerup") onMove(item, moved);
      };
    };
    return node;
  }
  return node;
}
