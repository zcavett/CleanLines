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
// compact: squeeze everything into the width of the screen
// scroll:  { left }, an object the caller keeps, so that the position survives a redraw
export function timeline({ lanes, start, weeks, text, onOpen, onMove, compact = false, scroll = {} }) {
  const days = weeks * 7;
  const now = daysBetween(start, today());
  const bars = [];  // [{ node, length }], for fitText below
  const head = el("div", { className: "lane lane-head" }, el("div", {}), el("div", { className: "track" }, heading()));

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
  // This runs once the chart is on the page, and again whenever its width changes.
  // Only the width matters. fitText itself changes the height, and reacting to that as well would
  // make it run again and again, for ever.
  let isFirst = true;
  let fittedWidth = null;
  new ResizeObserver(() => {
    if (!node.isConnected || node.clientWidth === fittedWidth) return;
    fittedWidth = node.clientWidth;
    fitText();
    if (isFirst) {
      // Start at yesterday, or wherever the user had scrolled to before the chart was redrawn.
      const column = node.querySelector(".track").clientWidth / days;
      node.scrollLeft = scroll.left ?? Math.max(0, now - 1) * column;
      node.onscroll = () => (scroll.left = node.scrollLeft);
    }
    isFirst = false;
  }).observe(node);

  // Up to five weeks there is room for every day. Beyond that, only the Mondays are named.
  function heading() {
    if (weeks > 5) {
      return Array.from({ length: weeks }, (_, week) =>
        el("span", { className: "week", style: `grid-column: ${week * 7 + 1} / span 7` }, shortDay(addDays(start, week * 7))));
    }
    return Array.from({ length: days }, (_, index) => {
      const [month, number] = shortDay(addDays(start, index)).split(" ");
      return el("span", { className: index === now ? "day now" : "day", style: `grid-column: ${index + 1}` },
        el("small", {}, index === 0 || number === "1" ? month : "MTWTFSS"[index % 7]), number);
    });
  }

  // Make the days wide enough for every bar to hold its own text, wrapped onto several lines if
  // need be. When that is wider than the screen, the chart scrolls sideways. The compact chart
  // always fits the screen instead, and leaves out text that would not be readable.
  function fitText() {
    const available = node.querySelector(".track").clientWidth / days;
    let widest = 0;
    for (const { node: bar, length } of bars) {
      bar.classList.remove("no-text");  // hidden text has no width, so it must show to be measured
      bar.style.width = "min-content";  // as narrow as its longest word
      const needed = (bar.offsetWidth + 4) / length;  // 4: the gaps between bars, and rounding
      bar.style.width = "";
      if (compact) bar.classList.toggle("no-text", needed > available);
      else widest = Math.max(widest, needed);
    }
    node.style.setProperty("--day", `${Math.min(Math.ceil(widest), 110)}px`);
  }

  function bar(item) {
    const { work, warnings } = item;
    // A bar that starts before the first day shown, or ends after the last, is cut off there.
    const first = Math.max(0, daysBetween(start, work.start_on));
    const last = Math.min(days - 1, daysBetween(start, work.end_on));
    const length = last - first + 1;
    const [title, detail] = text(item);
    const dates = dateRange(work.start_on, work.end_on);
    const classes = ["work-bar", work.own_crew && work.status !== "done" ? "crew" : work.status,
      warnings.length ? "warn" : "", item.job_status === "lead" || item.job_status === "estimating" ? "tentative" : ""];
    const node = el("button", {
      type: "button", className: classes.filter(Boolean).join(" "), style: `grid-column: ${first + 1} / span ${length}`,
      title: [title, detail, dates, ...warnings.map((warning) => warning.text)].filter(Boolean).join("\n"),
    }, el("b", {}, title), el("span", {}, detail), el("time", {}, dates));
    bars.push({ node, length });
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
