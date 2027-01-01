"use strict";
// Openviz's window. All it knows comes from launcher.py over /api; names from files and from GDTF
// Share are only ever put on the page as text, never as markup.

// The token arrives after the # of the address, so it is never sent to the server in a URL or
// kept in history. A reload within the same window finds it in sessionStorage.
let token = location.hash.slice(1);
try {
  if (token) sessionStorage.setItem("token", token);
  else token = sessionStorage.getItem("token") || "";
} catch (error) { /* storage is off: the token lives for this page load only */ }
if (location.hash) history.replaceState(null, "", location.pathname);

const $ = (id) => document.getElementById(id);

function el(tag, props, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value" || key === "disabled" || key === "selected" || key === "hidden" || key === "open" || key === "checked") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) node.append(kid);
  return node;
}

// Icons: simple line drawings on a 24-unit grid, built as SVG so that the page's content policy allows them.
const ICONS = {
  layers: [["polygon", { points: "12 3 21 8 12 13 3 8" }], ["path", { d: "M3 12.5 12 17.5 21 12.5" }], ["path", { d: "M3 16.5 12 21.5 21 16.5" }]],
  box: [["path", { d: "M21 8 12 3 3 8v8l9 5 9-5z" }], ["path", { d: "M3 8l9 5 9-5" }], ["path", { d: "M12 13v8" }]],
  activity: [["path", { d: "M3 12h4l3-8 4 16 3-8h4" }]],
  output: [["path", { d: "M4 12h12M11 6l6 6-6 6" }], ["path", { d: "M21 5v14" }]],
  record: [["circle", { cx: 12, cy: 12, r: 9 }], ["circle", { cx: 12, cy: 12, r: 3.5, fill: "currentColor" }]],
  network: [["circle", { cx: 6, cy: 12, r: 2.5 }], ["circle", { cx: 18, cy: 6, r: 2.5 }], ["circle", { cx: 18, cy: 18, r: 2.5 }], ["path", { d: "M8.3 10.9 15.7 7.1M8.3 13.1 15.7 16.9" }]],
  eye: [["path", { d: "M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" }], ["circle", { cx: 12, cy: 12, r: 3 }]],
  sliders: [["path", { d: "M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1" }], ["circle", { cx: 15, cy: 7, r: 2 }], ["circle", { cx: 9, cy: 12, r: 2 }], ["circle", { cx: 17, cy: 17, r: 2 }]],
  chart: [["path", { d: "M4 20V11M10 20V5M16 20v-6M3 20h18" }]],
  play: [["polygon", { points: "7 4.5 19.5 12 7 19.5", fill: "currentColor" }]],
  pause: [["rect", { x: 6, y: 5, width: 4.4, height: 14, rx: 1, fill: "currentColor" }], ["rect", { x: 13.6, y: 5, width: 4.4, height: 14, rx: 1, fill: "currentColor" }]],
  stop: [["rect", { x: 6, y: 6, width: 12, height: 12, rx: 1.5, fill: "currentColor" }]],
  edit: [["path", { d: "M4 20h4L19 9l-4-4L4 16z" }], ["path", { d: "M13.5 6.5l4 4" }]],
  more: [["circle", { cx: 5, cy: 12, r: 1.6, fill: "currentColor" }], ["circle", { cx: 12, cy: 12, r: 1.6, fill: "currentColor" }], ["circle", { cx: 19, cy: 12, r: 1.6, fill: "currentColor" }]],
  undo: [["path", { d: "M9 14 4 9l5-5" }], ["path", { d: "M4 9h10.5a5.5 5.5 0 0 1 0 11H11" }]],
  redo: [["path", { d: "M15 14l5-5-5-5" }], ["path", { d: "M20 9H9.5a5.5 5.5 0 0 0 0 11H13" }]],
  plus: [["path", { d: "M12 5v14M5 12h14" }]],
  minus: [["path", { d: "M5 12h14" }]],
  orbit: [["path", { d: "M3.5 12c0-1.9 3.8-3.4 8.5-3.4s8.5 1.5 8.5 3.4-3.8 3.4-8.5 3.4" }], ["path", { d: "M14.3 13.2 12 15.4l2.3 2.3" }], ["path", { d: "M12 3.5c-1.9 0-3.4 3.8-3.4 8.5 0 3.6.9 6.7 2.1 7.9M12 3.5c1.2 0 2.3 1.6 2.9 3.9" }]],
  hand: [["path", { d: "M8 12.5V6.4a1.5 1.5 0 0 1 3 0V11M11 11V4.8a1.5 1.5 0 0 1 3 0V11M14 11V6.2a1.5 1.5 0 0 1 3 0v5.3M17 11.5V8.6a1.5 1.5 0 0 1 3 0v5.7c0 3.8-2.7 6.7-6.4 6.7-2.6 0-4.2-.9-5.6-2.8l-3.7-5a1.6 1.6 0 0 1 2.5-2L8 13.4" }]],
  pointer: [["path", { d: "M6 3.8 18.6 11l-5.5 1.5-2.7 5.1z" }], ["path", { d: "m13.4 13 4.1 6.2" }]],
  download: [["path", { d: "M12 4v11M7 10l5 5 5-5M5 20h14" }]],
  upload: [["path", { d: "M12 16V5M7 10l5-5 5 5M5 20h14" }]],
  folder: [["path", { d: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" }]],
  chevron: [["path", { d: "M9 6l6 6-6 6" }]],
  up: [["path", { d: "M6 15l6-6 6 6" }]],
  down: [["path", { d: "M6 9l6 6 6-6" }]],
  back: [["path", { d: "M15 6l-6 6 6 6" }]],
  check: [["path", { d: "M5 12.5l4.5 4.5L19 7" }]],
  alert: [["path", { d: "M12 3.5 2.5 20h19z" }], ["path", { d: "M12 10v4.5" }], ["circle", { cx: 12, cy: 17.3, r: 0.6, fill: "currentColor" }]],
  info: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "M12 11v6" }], ["circle", { cx: 12, cy: 7.6, r: 0.6, fill: "currentColor" }]],
  close: [["path", { d: "M6 6l12 12M18 6 6 18" }]],
  search: [["circle", { cx: 11, cy: 11, r: 7 }], ["path", { d: "m20 20-3.5-3.5" }]],
  file: [["path", { d: "M14 3H6v18h12V7z" }], ["path", { d: "M14 3v4h4" }]],
  pointer: [["path", { d: "M6 3l13 8-5.5 1.6L11 18z" }]],
  camera: [["path", { d: "M4 8h3l2-3h6l2 3h3v11H4z" }], ["circle", { cx: 12, cy: 13, r: 3.5 }]],
  export: [["path", { d: "M14 4h6v6M20 4l-9 9" }], ["path", { d: "M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" }]],
  trash: [["path", { d: "M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" }]],
  copy: [["rect", { x: 8, y: 8, width: 12, height: 12, rx: 2 }], ["path", { d: "M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3" }]],
};
function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const node = document.createElementNS(ns, "svg");
  node.setAttribute("viewBox", "0 0 24 24");
  node.setAttribute("fill", "none");
  node.setAttribute("stroke", "currentColor");
  node.setAttribute("stroke-width", "1.8");
  node.setAttribute("stroke-linecap", "round");
  node.setAttribute("stroke-linejoin", "round");
  node.setAttribute("aria-hidden", "true");
  for (const [tag, attributes] of ICONS[name] || []) {
    const part = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attributes)) part.setAttribute(key, String(value));
    if (attributes.fill) part.setAttribute("stroke", "none");
    node.append(part);
  }
  return node;
}

// A bar filled to `percent`. Set through the style object, which the page's content policy allows
// where a style attribute in markup would not be.
function fill(className, percent) {
  const node = el("i", { class: className });
  node.style.width = `${Math.max(0, Math.min(100, percent))}%`;
  return node;
}

// replaceChildren, but arrays are spread and nothing is made of null or false.
function put(node, ...kids) {
  node.replaceChildren(...kids.flat(Infinity).filter((kid) => kid != null && kid !== false));
}

async function api(path, options = {}) {
  const init = { method: options.method || "GET", headers: { "X-Launcher-Token": token } };
  if (options.json !== undefined) {
    init.method = "POST";
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.json);
  } else if (options.body !== undefined) {
    init.method = "POST";
    init.body = options.body;
  }
  let response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    throw Object.assign(new Error("Openviz is not responding. It may have been closed."), { code: "offline" });
  }
  let answer = {};
  try { answer = await response.json(); } catch (error) { /* not JSON */ }
  if (!response.ok) throw Object.assign(new Error(answer.error || `Something went wrong (${response.status}).`), { code: answer.code });
  return answer;
}

const size = (bytes) => bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
const plural = (count, word, many) => `${count.toLocaleString()} ${count === 1 ? word : (many || `${word}s`)}`;
const NOTICE_ICONS = { ok: "check", error: "alert", info: "info" };
const notice = (text, kind, ...more) => el("div", { class: `notice ${kind || ""}`, role: kind === "error" ? "alert" : "status" },
  icon(NOTICE_ICONS[kind] || "alert"), el("div", { class: "text" }, text, ...more));
const bare = (name) => name.replace(/\.(mvr|gdtf)$/i, "");
// "Martin@MAC Viper@rev 3" as people say it: "Martin MAC Viper".
const typeName = (spec) => bare(spec || "").split("@").slice(0, 2).join(" ").trim();
// Runs `work` with the button switched off, and says what went wrong in `said` (or above the page).
const busy = (button, work, said) => async (event) => {
  const target = button || event.currentTarget;
  target.disabled = true;
  try { await work(event); }
  catch (error) { (said || pageNotice()).replaceChildren(notice(error.message, "error")); }
  if (target.isConnected) target.disabled = false;
};

let state = null;

// Words that depend on the system Openviz runs on (state.system is Python's sys.platform).
const onMac = () => !state || state.system === "darwin";
const onWindows = () => !!state && state.system === "win32";
const thisComputer = () => (onMac() ? "this Mac" : "this computer");
const passwordStore = () => (onMac() ? "the macOS Keychain" : onWindows() ? "Windows Credential Manager" : "the system's password store");
const fileManager = () => (state && state.file_manager) || "Finder";
const showInFolder = () => `Show in ${fileManager()}`;
const reveal = (what) => api("/api/reveal", { json: { what } }).catch(() => {});
const revealButton = (what, label) => el("button", { class: "link", onclick: () => reveal(what) }, label || showInFolder());

// ------------------------------------------------------------------------------------- pages

const NAV = [
  ["Workspace", [["shows", "Shows", "layers"], ["library", "Fixture Library", "box"]]],
  ["Live", [["dmx", "DMX Input", "activity"], ["output", "DMX Output", "output"], ["recordings", "Recordings", "record"], ["connections", "Connections", "network"]]],
  ["Settings", [["visualizer", "Visualizer", "eye"], ["system", "System", "sliders"]]],
  [null, [["parity", "Parity", "chart"]]],
];
const VIEWS = ["shows", "show", "library", "dmx", "output", "recordings", "connections", "visualizer", "system", "parity"];
// Where the window is: the page, and on a show's page which show and which tab.
let route = { view: "shows", show: null, tab: "stage" };

function buildNav() {
  const nav = $("nav");
  for (const [label, items] of NAV) {
    if (label) nav.append(el("div", { class: "nav-label" }, label));
    else nav.append(el("div", { class: "spacer" }));
    for (const [view, title, mark] of items) {
      nav.append(el("button", { class: "tab", "data-view": view, onclick: () => go(view) }, icon(mark), el("span", {}, title),
        view === "system" ? el("span", { id: "engine-dot", class: "dot" }) : null,
        view === "output" ? el("span", { id: "output-on", class: "nav-on", hidden: true }, "On") : null));
    }
  }
}

function go(view, extra) {
  if (!VIEWS.includes(view)) view = "shows";
  const was = route;
  route = Object.assign({}, route, { view }, extra || {});
  // What was said on one page, or one tab of a show, is not carried to the next.
  if (was.view !== route.view || was.show !== route.show || was.tab !== route.tab) {
    for (const holder of document.querySelectorAll(".page-notice")) holder.replaceChildren();
  }
  if (view === "show" && !route.show) route.view = view = "shows";
  for (const name of VIEWS) $(`view-${name}`).hidden = name !== view;
  for (const button of document.querySelectorAll("button.tab")) {
    const on = button.dataset.view === (view === "show" ? "shows" : view);
    button.classList.toggle("on", on);
    if (on) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
  }
  try { sessionStorage.setItem("route", JSON.stringify(route)); } catch (error) { /* fine */ }
  document.querySelector("main").scrollTop = 0;
  if (view === "shows") { loadShows(); loadXchange(); }
  if (view === "show") loadShows();
  if (view === "library") { loadLibrary(); renderShare(); }
  if (view === "dmx") renderDmx();
  if (view === "output") renderOutput();
  if (view === "recordings") renderRecordings();
  if (view === "connections") renderConnections();
  if (view === "visualizer") renderVisualizer();
  if (view === "system") renderSystem();
  if (view === "parity") loadParity();
}

// The notice area at the top of whichever page is showing.
function pageNotice() {
  const page = document.querySelector("main section:not([hidden]) .page");
  let holder = page && page.querySelector(":scope > .page-notice");
  if (!holder && page) {
    holder = el("div", { class: "page-notice" });
    const head = page.querySelector(":scope > .page-head, :scope > .show-top");
    if (head) head.after(holder); else page.prepend(holder);
  }
  return holder || el("div");
}

function pageHead(title, subtitle, ...actions) {
  return el("div", { class: "page-head" },
    el("div", { class: "lead" }, el("h1", {}, title), subtitle ? el("div", { class: "subtitle" }, subtitle) : null),
    actions.length ? el("div", { class: "actions" }, actions) : null);
}

function ready() {
  if (!state.engine_found) return "Unreal Engine was not found: Setup, under System, takes you through what is needed.";
  if (!state.project_built) return "The visualizer has not been built yet: see Setup, under System.";
  return "";
}

// On the Shows page while this computer still lacks something a rig needs (the visualizer builds by itself when a show is watched).
function setupNotice() {
  const left = ((state.setup || {}).left || []).filter((name) => name !== "Visualizer");
  if (!left.length) return null;
  return el("div", { class: "notice" }, icon("alert"), el("div", { class: "text" },
    el("b", {}, "Openviz needs a few more things on this computer"),
    el("div", {}, `Still to do: ${left.join(", ")}. Setup takes you through them, one step at a time.`)),
    el("button", { class: "small", onclick: () => go("system") }, "Open Setup"));
}

// A menu of actions under a button; it closes on a choice, a click elsewhere or Escape.
function menuButton(label, items, options = {}) {
  const wrap = el("span", { class: "menu-wrap" });
  const button = el("button", { class: options.class || "", "aria-haspopup": "menu", "aria-expanded": "false", title: options.title || "" }, label);
  let menu = null;
  const close = () => {
    if (!menu) return;
    menu.remove();
    menu = null;
    goOn();
    button.setAttribute("aria-expanded", "false");
    document.removeEventListener("mousedown", outside, true);
    document.removeEventListener("keydown", escape, true);
    document.removeEventListener("scroll", moved, true);
    window.removeEventListener("resize", close);
  };
  const moved = (event) => { if (menu && !menu.contains(event.target)) close(); };    // what its button stands in was scrolled away from under it
  const outside = (event) => { if (!wrap.contains(event.target) && !menu.contains(event.target)) close(); };
  const escape = (event) => { if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); button.focus({ preventScroll: true }); } };    // the menu's alone: what is selected stays selected, and a dialog open
  button.addEventListener("click", () => {
    if (menu) return close();
    menu = el("div", { class: options.wide ? "menu wide" : "menu", role: "menu" }, items.filter(Boolean).map((item) => item === "-" ? el("hr") :
      el("button", { role: "menuitem", class: item.danger ? "danger" : "", disabled: !!item.disabled, title: item.title || "",
        onclick: (event) => { close(); item.run(event); } }, item.icon ? icon(item.icon) : null,
        el("span", {}, item.label, item.hint ? el("span", { class: "hint" }, item.hint) : null))));
    // Laid over the window (over the dialog, where its button is in one), not put into the card or list its button stands in:
    // that cuts it off in Safari's engine, which Openviz's window has, even where it is placed in the window by its style.
    menu.button = button;
    (wrap.closest("dialog") || document.body).append(menu);
    // Under the button where it fits, else above it, else as far up as it takes; only a window lower than the menu has it scroll. Its right edge is the
    // button's, or its left edge near the page's left.
    const at = button.getBoundingClientRect(), edge = 8, high = Math.min(menu.offsetHeight, window.innerHeight - 2 * edge), wide = menu.offsetWidth;
    const area = (wrap.closest("main") || document.body).getBoundingClientRect(), left = at.right - wide < area.left + edge ? at.left : at.right - wide;
    menu.style.left = `${Math.max(edge, Math.min(window.innerWidth - wide - edge, left))}px`;
    menu.style.top = `${at.bottom + 6 + high <= window.innerHeight - edge ? at.bottom + 6 : at.top - 6 - high >= edge ? at.top - 6 - high : window.innerHeight - edge - high}px`;
    button.setAttribute("aria-expanded", "true");
    document.addEventListener("mousedown", outside, true);
    document.addEventListener("keydown", escape, true);
    document.addEventListener("scroll", moved, true);
    window.addEventListener("resize", close);
    const first = menu.querySelector("button:not(:disabled)");
    if (first) first.focus({ preventScroll: true });
  });
  wrap.append(button);
  return wrap;
}

// A dialog over the page. `build(close)` gives its body and its buttons.
function dialog(title, build, options = {}) {
  const box = el("dialog", { class: options.wide ? "modal wide" : "modal" });
  const close = () => { box.close(); box.remove(); };
  const [body, buttons] = build(close);
  put(box, el("div", { class: "dialog-head" }, el("h3", {}, title),
    el("button", { class: "subtle icon-only small", "aria-label": "Close", onclick: close }, icon("close"))),
    el("div", { class: "dialog-body" }, body), el("div", { class: "dialog-foot" }, buttons));
  box.addEventListener("close", () => { box.remove(); if (options.closed) options.closed(); });
  document.body.append(box);
  box.showModal();
  return close;
}

// ------------------------------------------------------------------------------------- shows

let pendingDownload = null;     // a revision to fetch once logged in
// An empty show, to build on the Stage from the fixture library.
const newShow = () => dialog("New Show", (close) => {
  const named = el("input", { type: "text", class: "wide", "aria-label": "Show name", placeholder: "New Show", autocomplete: "off", autofocus: true }), told = el("div");
  const make = el("button", { class: "primary" }, "Create Show");
  make.addEventListener("click", busy(make, async () => { const made = await api("/api/shows/new", { json: { name: named.value } }); close(); editStage(made.name); }, told));
  named.addEventListener("keydown", (event) => { if (event.key === "Enter") make.click(); });
  return [[el("label", { class: "field" }, el("span", {}, "Name"), named),
    el("p", { class: "help" }, "Starts empty. Add truss, decks, screens and fixtures from your Fixture Library on its Stage; Export MVR hands the rig to a console or to Vectorworks."), told], [el("button", { onclick: close }, "Cancel"), make]];
});
const typesKept = {};           // per show: what GDTF Share had for its types and what was last said under each, kept while the page is drawn again
const patchKept = {};           // per show: the patch list's filter, selection, sort and what was last said, kept likewise
const paperKept = {};           // per show: the paperwork page's fixture filter
// While a page is built again, its panels fetch what they show. They are gathered here, so that the
// new page is only put on the window once they have it: the page then keeps its length, and
// whoever was half way down a patch list stays there.
let gathering = null;
const afterDraw = [];           // what panels want done once they are on the page: a list scrolled back to where it was
let building = 0;               // a page is being built off the window: nothing is on it yet to scroll
const drawn = () => { if (!building) for (const restore of afterDraw.splice(0)) restore(); };
const gather = (loading) => { if (gathering) gathering.push(loading); return loading; };

// While the mouse button is held on something, a page is not swapped for a new one under it: clicking
// into the window from another program draws the page again, and would take away what is being dragged, or the
// menu that was just opened: so while one is open likewise.
let held = false;
const letGo = [];
const inHand = () => held || [...document.querySelectorAll(".menu")].some((menu) => menu.button.isConnected || menu.remove());    // one whose button has gone goes too
const goOn = () => setTimeout(() => { if (!inHand()) for (const go of letGo.splice(0)) go(); }, 0);
document.addEventListener("pointerdown", () => { held = true; }, true);
for (const kind of ["pointerup", "pointercancel"]) window.addEventListener(kind, () => { held = false; goOn(); }, true);
window.addEventListener("blur", () => { held = false; goOn(); });
const released = () => inHand() ? new Promise((resolve) => letGo.push(resolve)) : Promise.resolve();

async function launch(kind, name, extra, button) {
  button.disabled = true;
  try {
    renderRun(await api("/api/launch", { json: Object.assign({ kind, name }, extra) }));
    pollRun();
  } catch (error) {
    pageNotice().replaceChildren(notice(error.message, "error"));
  }
  button.disabled = false;
}

const watchButton = (row, label) => {
  const blocked = ready() || (row.error ? "This file cannot be opened." : "");
  const watch = el("button", { class: "primary", title: blocked, disabled: !!blocked, onclick: (event) => { event.stopPropagation(); launch("show", row.name, {}, event.currentTarget); } },
    icon("play"), label || "Watch Live");
  return blocked || (state.engines || []).length < 2 ? watch : el("span", { class: "split", onclick: (event) => event.stopPropagation() }, watch, enginePicker(row));
};

// Which Unreal Engine a show opens with, where there is more than one on this computer: the default one (under System),
// or one chosen for this show. Each keeps its own build of the visualizer, so that changing over takes no time.
const engineState = (engine) => engine.ready ? "Ready" : "Built the first time it is used, which takes a few minutes";
function enginePicker(row) {
  const engines = state.engines, usual = engines.find((engine) => engine.default), own = engines.find((engine) => engine.version === row.engine);
  const now = own || usual || engines[0];
  const choose = (version) => async () => {
    try { await api("/api/shows/engine", { json: { name: row.name, version } }); state = await api("/api/state"); loadShows(); }
    catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
  };
  const tick = (on) => on ? "check" : "blank";    // blank: nothing drawn, and the words stay in line
  return menuButton(el("span", {}, now.version, icon("chevron")), [
    { label: "Default Engine", hint: usual ? `Unreal Engine ${usual.version}, set under System` : "Set under System", icon: tick(!own), run: choose("") }, "-",
    ...engines.map((engine) => ({ label: `Unreal Engine ${engine.version}`, hint: engineState(engine), icon: tick(own === engine), run: choose(engine.version) })),
  ], { class: "primary engine", title: `Opens in Unreal Engine ${now.version}. Choose another version for this show`, wide: true });
}

// What a show's card and header say needs attention.
function showIssues(row) {
  const issues = [];
  for (const missing of row.missing || []) issues.push({ kind: "error", text: `${plural(missing.count, "fixture")} use the fixture type ${missing.name}, which is not in the MVR file. They are left out.` });
  if (row.without_type) issues.push({ kind: "error", text: `${plural(row.without_type, "fixture")} have no fixture type and are left out.` });
  if (row.unpatched) issues.push({ kind: "", text: `${plural(row.unpatched, "fixture")} have no DMX address.` });
  const placeholders = row.placeholders || [];
  if (placeholders.length) {
    const lamps = placeholders.reduce((sum, entry) => sum + entry.count, 0);
    issues.push({ kind: "", tab: "types", action: "Replace Fixture Types",
      text: `${plural(placeholders.length, "fixture type")} (${plural(lamps, "fixture")}) arrived from the console as placeholders: they dim only, with no colour, gobos, pan or tilt.` });
  }
  if (row.unplaced) {
    issues.push({ kind: "", tab: "stage", action: "Position Fixtures",
      text: `${plural(row.unplaced, "fixture")} ${row.unplaced === 1 ? "has" : "have"} no position in the MVR and ${row.unplaced === 1 ? "is" : "are"} hidden.` });
  }
  return issues;
}

// How many fixtures, types and universes a show has now: as edited, not as its MVR came.
const rigOf = (row) => row.rig || { fixtures: row.fixtures || 0, types: row.types.length, universes: row.universes || 0 };

function showCard(row) {
  const open = () => go("show", { show: row.name, tab: route.show === row.name ? route.tab : "stage" });
  const stats = row.error || row.unchecked ? [] : [
    [rigOf(row).fixtures, "Fixtures"], [rigOf(row).types, "Types"], [rigOf(row).universes, "Universes"], row.objects_with_shape || row.pieces ? [(row.objects_with_shape || 0) + (row.pieces || 0), "Set Pieces"] : null,
  ].filter(Boolean);
  const issues = showIssues(row);
  const badges = [];
  if (row.error) badges.push(el("span", { class: "badge bad" }, "Unreadable"));
  if (row.edited) badges.push(el("span", { class: "badge info", title: "Fixtures changed, added or removed since the MVR" }, `${row.edited} edited`));
  if ((row.placeholders || []).length) badges.push(el("span", { class: "badge warn" }, plural(row.placeholders.length, "placeholder type")));
  if (row.unplaced) badges.push(el("span", { class: "badge warn" }, `${row.unplaced.toLocaleString()} unpositioned`));
  const empty = !rigOf(row).fixtures && !row.objects && !row.pieces;    // a new show nothing has been put on yet
  if (!badges.length && !row.error && !row.unchecked && !issues.length) badges.push(empty ? el("span", { class: "badge" }, "Empty") : el("span", { class: "badge good" }, "Ready"));
  const card = el("div", { class: "show-card", tabindex: "0", role: "button", "aria-label": `Open ${bare(row.name)}`,
    onclick: open, onkeydown: (event) => { if ((event.key === "Enter" || event.key === " ") && event.target === card) { event.preventDefault(); open(); } } },
    el("div", { class: "head" },
      el("div", {}, el("div", { class: "title" }, bare(row.name)),
        el("div", { class: "meta" }, row.error ? el("span", { class: "bad" }, `Cannot be read: ${row.error}`) : row.unchecked ? "Not checked: the core is not built" : `MVR · ${size(row.size)}`)),
      // The show's options; a click on them is not a click on the card.
      el("span", { onclick: (event) => event.stopPropagation(), onkeydown: (event) => event.stopPropagation() }, showMenu(row, false))),
    stats.length ? el("div", { class: "stats" }, stats.map(([value, label]) => el("div", { class: "stat" }, el("b", {}, value.toLocaleString()), el("span", {}, label)))) : null,
    el("div", { class: "badges" }, badges),
    el("div", { class: "foot" }, el("button", { class: "subtle", onclick: (event) => { event.stopPropagation(); open(); } }, "Open"),
      row.error || row.unchecked ? null : el("button", { title: "Opens the show's Stage in 3D: move, add and remove fixtures, truss, set pieces and LED walls", onclick: (event) => { event.stopPropagation(); editStage(row.name); } }, icon("edit"), "Edit in 3D"), watchButton(row)));
  return card;
}

// What the Shows page or a show's page draws again after anything changes: the whole page, built off the
// window with what its panels fetch gathered, then swapped in at the place it was scrolled to.
async function loadShows() {
  if (!$("view-shows").hidden) return drawShowsPage();
  if (!$("view-show").hidden) return drawShowPage();
}

async function drawShowsPage() {
  if (!$("shows-page").childElementCount) put($("shows-page"), el("p", { class: "muted" }, "Loading…"));
  let answer;
  try { answer = await api("/api/shows"); } catch (error) { return put($("shows-page"), notice(error.message, "error")); }
  const kept = $("shows-page").querySelector(":scope > .page-notice");
  const drop = el("div", { id: "drop", class: "drop", tabindex: "0", role: "button", "aria-label": "Import an MVR, GDTF or package file",
    onclick: () => $("file").click(), onkeydown: (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); $("file").click(); } } },
    icon("upload"), el("div", {}, el("strong", {}, "Drop an MVR file to add a show"), el("span", {}, "or click to browse. GDTF fixture types, Openviz packages and 3D models (GLB, glTF, FBX, OBJ, 3DS, DXF) can be dropped too.")));
  const how = el("details", { class: "how" }, el("summary", {}, "Exporting an MVR from grandMA3 or Vectorworks"),
    el("p", {}, "Show files from consoles and CAD programs (.show, .vwx, .c2p) are closed formats. Export the rig as MVR, the open exchange format, which carries fixtures, positions, patch and fixture types."),
    el("p", {}, el("b", {}, "grandMA3: "), "Menu › Patch › Export, with the file type set to MVR. The file is saved to grandMA3's ", el("code", {}, "gma3_library/mvr"), " folder and listed below once it is there."),
    el("p", {}, el("b", {}, "Vectorworks Spotlight: "), "File › Export › Export MVR."));
  const found = !answer.found.length ? null : [
    el("h2", {}, "Available to Import"),
    el("div", { class: "list" }, answer.found.map((row) => el("div", { class: "row-item" },
      el("div", { class: "body" }, el("div", { class: "title" }, bare(row.name)), el("div", { class: "meta" }, `${row.application} export folder · ${size(row.size)}`)),
      el("div", { class: "actions" }, el("button", { onclick: busy(null, async () => {
        await api("/api/import", { json: { path: row.path } });
        pageNotice().replaceChildren();
        loadShows();
      }) }, icon("download"), "Import")))))];
  const offers = xchange && xchange.running ? xchange.offers.filter((offer) => !offer.mine) : [];
  const offered = !offers.length ? null : [
    el("h2", {}, "Offered over MVR-xchange"),
    el("div", { class: "list" }, offers.map((offer) => el("div", { class: "row-item" },
      el("div", { class: "body" }, el("div", { class: "title" }, offer.file || "Rig"),
        el("div", { class: "meta" }, `From ${offer.from} · ${size(offer.size)}${offer.comment ? ` · ${offer.comment}` : ""}`)),
      el("div", { class: "actions" }, el("button", { onclick: busy(null, async () => {
        pageNotice().replaceChildren(addedNotice(await api("/api/xchange/fetch", { json: { uuid: offer.uuid } })));
        loadShows();
        loadXchange();
      }) }, icon("download"), offer.have ? "Import Again" : "Import")))))];
  put($("shows-page"),
    pageHead("Shows", "Your rigs: imported as MVR, or built here. Open a show to work on its stage, patch, fixture types and paperwork.",
      el("button", { onclick: () => $("file").click() }, icon("upload"), "Import…"), el("button", { onclick: newShow }, icon("plus"), "New Show…")),
    kept || el("div", { class: "page-notice" }),
    setupNotice(), drop, how, found, offered,
    el("h2", {}, answer.shows.length ? `${plural(answer.shows.length, "Show")}` : "Shows"),
    answer.shows.length ? el("div", { class: "shows" }, answer.shows.map(showCard))
      : el("div", { class: "empty" }, el("b", {}, "No shows yet"), "Drop an MVR file above, import one from your console's export folder, or ", el("button", { class: "link", onclick: newShow }, "start a new show"), " and build the rig on its stage."),
    removedShows(answer.removed));
}

// What to say about a file that was just taken in; and, if a show of that name was here already,
// the offer to put the newer one in its place.
function addedNotice(answer) {
  if (answer.kind === "package") {
    // A show packed by Openviz on this computer or another: it came with its fixture types and media.
    const more = [answer.types_added ? `${plural(answer.types_added, "fixture type")} added to your library` : "",
      answer.media ? `${answer.media} media ${answer.media === 1 ? "file" : "files"} for its screens` : ""].filter(Boolean);
    return notice(`${bare(answer.name)} was imported from its package${answer.made ? ` (saved ${answer.made})` : ""}${answer.renamed ? " under a new name, as a show of that name exists" : ""}` +
      `${more.length ? `, with ${more.join(" and ")}` : ""}. ${(answer.warnings || []).join(" ")}`, answer.warnings && answer.warnings.length ? "" : "ok");
  }
  if (answer.kind === "model") {
    return notice(`${answer.name} ${answer.already_here ? "is already in" : "was added to"} your 3D models. Add it to a show under Set Pieces. ${(answer.warnings || []).join(" ")}`,
      answer.warnings && answer.warnings.length ? "" : "ok");
  }
  const where = answer.kind === "gdtf" ? "your fixture library" : "your shows";
  const said = notice(answer.already_here ? `${answer.name} is already in ${where}.`
    : `${answer.name} was added to ${where}${answer.renamed ? " under a new name, as a different file of that name exists" : ""}.`, "ok");
  if (answer.instead_of) {
    // A newer export of a show already here? Then it can take that show's place and keep what was done to it.
    said.querySelector(".text").append(" If this is a newer version of ", bare(answer.instead_of), ", ",
      el("button", { class: "link", onclick: busy(null, async () => {
        const done = await api("/api/show/update", { json: { name: answer.instead_of, newer: answer.name } });
        const words = [`${bare(done.name)} now uses the newer file: ${plural(done.fixtures, "fixture")}`];
        if (done.added) words.push(`${done.added} new`);
        if (done.gone) words.push(`${done.gone} removed`);
        let kept = `. Edits to ${plural(done.changes_kept, "fixture")} were kept`;
        if (done.changes_lost) kept += `; ${done.changes_lost} belonged to fixtures no longer in the file`;
        pageNotice().replaceChildren(notice(`${words.join(", ")}${done.changes_kept || done.changes_lost ? kept : ""}. The previous file was kept as ${done.kept_as}.`, "ok"));
        loadShows();
      }) }, `update ${bare(answer.instead_of)} with it`), ", keeping your edits, views and layer visibility.");
  }
  return said;
}

async function addFiles(files) {
  const drop = $("drop");
  if (drop) drop.classList.add("busy");
  const messages = [];
  for (const file of files) {
    try {
      messages.push(addedNotice(await api(`/api/files?name=${encodeURIComponent(file.name)}`, { body: file })));
    } catch (error) {
      messages.push(notice(error.message, error.code === "export_needed" ? "" : "error"));
    }
  }
  if (drop) drop.classList.remove("busy");
  pageNotice().replaceChildren(...messages);
  loadShows();
}

// ------------------------------------------------------------------------------- a show's page

const TABS = [["stage", "Stage"], ["patch", "Patch"], ["types", "Fixture Types"], ["pieces", "Set Pieces"], ["screens", "Screens"], ["layers", "Layers"], ["cues", "Cues"], ["control", "Control"], ["paper", "Paperwork"]];

async function drawShowPage() {
  const name = route.show;
  if (!$("show-page").childElementCount || $("show-page").dataset.show !== name) put($("show-page"), el("p", { class: "muted" }, "Loading…"));
  $("show-page").dataset.show = name;
  let answer;
  try { answer = await api("/api/shows"); } catch (error) { return put($("show-page"), notice(error.message, "error")); }
  const row = answer.shows.find((entry) => entry.name === name);
  if (!row) return go("shows");
  const tab = TABS.some(([key]) => key === route.tab) && !(row.error || row.unchecked) ? route.tab : row.error || row.unchecked ? "patch" : "stage";
  // Built off the window, with whatever its panel fetches gathered; put on the window when that has
  // come (or after a second and a half, whichever is first), at the place the page was scrolled to.
  gathering = [];
  building += 1;
  const body = row.error ? notice(`This file cannot be read: ${row.error}`, "error") : row.unchecked ? notice("This show cannot be listed: the core is not built. See System.", "error") : tabBody(row, tab);
  const fetched = gathering;
  gathering = null;
  await Promise.race([Promise.allSettled(fetched), new Promise((resolve) => setTimeout(resolve, 1500))]);
  await new Promise((resolve) => setTimeout(resolve, 0));    // let the panels draw what they were sent
  await released();
  if (route.show !== name || $("view-show").hidden) { building -= 1; return; }    // gone elsewhere meanwhile
  const page = document.querySelector("main");
  const scrolled = page.scrollTop;
  const kept = $("show-page").querySelector(":scope > .page-notice");
  const holder = $("show-page"), topNow = holder.querySelector(":scope > .show-top");
  if (body.parentNode === holder && topNow) topNow.replaceWith(showTop(row, tab));    // the stage stays where it is: what is typed or dragged in it goes on
  else put(holder, showTop(row, tab), kept || el("div", { class: "page-notice" }), body);
  page.scrollTop = scrolled;
  building -= 1;
  drawn();
}

// Only what stands over a show's tabs (what Undo would do, what needs attention), after a change made in one of them.
async function refreshShowTop(name) {
  try {
    const row = (await api("/api/shows")).shows.find((entry) => entry.name === name);
    await released();
    const now = $("show-page").querySelector(":scope > .show-top");
    if (row && now && route.show === name && !$("view-show").hidden) now.replaceWith(showTop(row, route.tab));
  } catch (error) { /* said when the page is next drawn */ }
}

function showTop(row, tab) {
  const facts = row.error || row.unchecked ? [size(row.size)] : [
    plural(rigOf(row).fixtures, "fixture"), plural(rigOf(row).types, "fixture type"), rigOf(row).universes ? `universes up to ${rigOf(row).universes}` : null,
    row.objects_with_shape ? `${plural(row.objects_with_shape, "set piece")} in the MVR` : null, size(row.size)].filter(Boolean);
  const step = (which) => busy(null, async () => {
    const answer = await api(`/api/${which}`, { json: { name: row.name } });
    pageNotice().replaceChildren(notice(`${which === "undo" ? "Undone" : "Redone"}: ${answer.done}.`, "ok"));
    loadShows();
  });
  const undo = el("button", { class: "subtle icon-only", disabled: !row.undo, title: row.undo ? `Undo ${row.undo}` : "Nothing to undo", "aria-label": row.undo ? `Undo ${row.undo}` : "Undo", onclick: step("undo") }, icon("undo"));
  const redo = el("button", { class: "subtle icon-only", disabled: !row.redo, title: row.redo ? `Redo ${row.redo}` : "Nothing to redo", "aria-label": row.redo ? `Redo ${row.redo}` : "Redo", onclick: step("redo") }, icon("redo"));
  const blocked = ready() || (row.error ? "This file cannot be opened." : "");
  const more = showMenu(row, true);
  const issues = showIssues(row).map((issue) => notice(issue.text, issue.kind, issue.tab ? [" ", el("button", { class: "link", onclick: () => {
    if (issue.filter) (patchKept[row.name] = patchKept[row.name] || newPatchKept()).filter = issue.filter;
    go("show", { tab: issue.tab });
  } }, issue.action)] : null));
  const counts = {
    types: (row.placeholders || []).length ? [String(row.placeholders.length), "warn"] : null,
    pieces: row.pieces ? [String(row.pieces), ""] : null,
    layers: (() => {    // layers, classes and groups hidden in the visualizer
      const out = (row.hidden ? row.hidden.layers.length + row.hidden.classes.length : 0) + (row.groups || []).filter((group) => group.hidden).length;
      return out ? [`${out} hidden`, ""] : null;
    })(),
  };
  const layersOff = !((row.layer_list || []).length + (row.class_list || []).length);
  return el("div", { class: "show-top" },
    el("div", { class: "crumbs" }, el("button", { onclick: () => go("shows") }, "Shows"), icon("chevron"), el("span", {}, bare(row.name))),
    el("div", { class: "show-head" },
      el("div", {}, el("h1", {}, bare(row.name)),
        el("div", { class: "meta" }, facts.map((fact) => el("span", {}, fact)), row.edited ? el("span", { class: "badge info" }, `${row.edited.toLocaleString()} edited since the MVR`) : null)),
      el("div", { class: "actions" }, undo, redo, more,
        watchButton(row))),
    issues.length ? el("div", { class: "issues" }, issues) : null,
    el("div", { class: "tabs", role: "tablist" }, TABS.map(([key, title]) => el("button", { role: "tab", class: key === tab ? "on" : "", "aria-selected": String(key === tab),
      disabled: (row.error || row.unchecked) && key !== "patch" || (key === "layers" && layersOff),
      title: key === "layers" && layersOff ? "This MVR has no layers or classes" : "",
      onclick: () => go("show", { tab: key }) }, title, counts[key] ? el("span", { class: `count ${counts[key][1]}` }, counts[key][0]) : null))));
}

async function exportShow(row) {
  try {
    const answer = await api("/api/export", { json: { name: row.name } });
    const pieces = answer.pieces ? ` and ${plural(answer.pieces, "set piece")}` : "";
    pageNotice().replaceChildren(notice(`Exported ${answer.file}, with edits to ${plural(answer.changed, "fixture")}${pieces}. `, "ok", revealButton("exports")));
  } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
}

async function packageShow(row) {
  try {
    const answer = await api("/api/package", { json: { name: row.name } });
    const extra = [plural(answer.fixtures, "fixture type"), answer.media ? `${answer.media} media ${answer.media === 1 ? "file" : "files"}` : ""].filter(Boolean).join(" and ");
    pageNotice().replaceChildren(notice(`Saved ${answer.file} (${size(answer.size)}) with ${extra}. Drop it on Openviz on another computer to open the show there. ` +
      (answer.missing.length ? `Not in your library, so not included: ${answer.missing.join(", ")}. ` : ""), answer.missing.length ? "" : "ok", revealButton("exports")));
  } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
}

// A show's options, on its card on the Shows page (`onPage` false) and in its own page's header.
function showMenu(row, onPage) {
  const blocked = ready() || (row.error ? "This file cannot be opened." : "");
  return menuButton(icon("more"), [
    { label: "Open in Unreal Editor", hint: "Rarely needed: the Stage tab edits the show here", icon: "box", disabled: !!blocked, title: blocked, run: () => openInEditor(row) },
    "-",
    { label: "Rename…", icon: "edit", run: () => renameShowDialog(row) },
    { label: "Duplicate", hint: "A copy with everything done to it", icon: "copy", run: () => duplicateShow(row) },
    { label: "Replace MVR…", hint: "A newer export in its place, keeping your edits", icon: "upload", run: () => replaceShowFile(row) },
    "-",
    { label: "Export MVR", hint: "With your edits and set pieces written in", icon: "export", disabled: !!row.error, run: () => exportShow(row) },
    { label: "Save Package", hint: "The show, its fixture types and media in one file", icon: "download", disabled: !!row.error, run: () => packageShow(row) },
    xchange && xchange.running ? { label: `Send to MVR-xchange Group “${xchange.group}”`, hint: "Offers it, with your edits, to the group", icon: "network", run: () => sendShow(row) } : null,
    { label: `Show in ${fileManager()}`, icon: "folder", run: () => api("/api/shows/reveal", { json: { name: row.name } }).catch((error) => pageNotice().replaceChildren(notice(error.message, "error"))) },
    "-",
    row.edited ? { label: "Discard All Edits…", hint: `${plural(row.edited, "fixture")} back to how the MVR describes them`, icon: "trash", danger: true, run: () => discardEdits(row) } : null,
    { label: "Remove Show…", hint: "Can be restored from Removed Shows", icon: "trash", danger: true, run: () => removeShowDialog(row) },
  ], { class: onPage ? "icon-only" : "subtle icon-only small", title: "Show options", wide: true });
}

async function openInEditor(row) {
  try {
    renderRun(await api("/api/launch", { json: { kind: "show", name: row.name, editor: true } }));
    pollRun();
  } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
}

function renameShowDialog(row) {
  dialog("Rename Show", (close) => {
    const said = el("div");
    const named = el("input", { type: "text", class: "wide", value: bare(row.name), "aria-label": "Show name", autocomplete: "off", spellcheck: "false" });
    const rename = el("button", { class: "primary" }, "Rename");
    const run = busy(rename, async () => {
      const answer = await api("/api/shows/rename", { json: { name: row.name, new_name: named.value } });
      close();
      if (route.view === "show" && route.show === row.name) go("show", { show: answer.name, tab: route.tab });
      else loadShows();
    }, said);
    rename.addEventListener("click", run);
    named.addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); rename.click(); } });
    setTimeout(() => { named.focus(); named.select(); }, 0);
    return [[el("p", { class: "muted" }, "The MVR and everything Openviz keeps beside it (edits, fixture types, set pieces, screens, views, paperwork and undo history) take the new name."),
      el("label", { class: "field" }, el("span", {}, "Name"), named), said], [el("button", { onclick: close }, "Cancel"), rename]];
  });
}

async function duplicateShow(row) {
  try {
    const answer = await api("/api/shows/duplicate", { json: { name: row.name } });
    pageNotice().replaceChildren(notice(`${bare(row.name)} was copied as ${bare(answer.name)}, with its edits, fixture types, set pieces, screens and views. `, "ok",
      el("button", { class: "link", onclick: () => go("show", { show: answer.name, tab: "stage" }) }, `Open ${bare(answer.name)}`)));
    loadShows();
  } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
}

async function replaceShowFile(row) {
  try {
    const done = await api("/api/shows/replace", { json: { name: row.name } });
    if (!done.chosen) return;
    const words = [`${bare(done.name)} now uses the newer file: ${plural(done.fixtures, "fixture")}`];
    if (done.added) words.push(`${done.added} new`);
    if (done.gone) words.push(`${done.gone} removed`);
    let kept = `. Edits to ${plural(done.changes_kept, "fixture")} were kept`;
    if (done.changes_lost) kept += `; ${done.changes_lost} belonged to fixtures no longer in the file`;
    pageNotice().replaceChildren(notice(`${words.join(", ")}${done.changes_kept || done.changes_lost ? kept : ""}. The previous file was kept as ${done.kept_as}.`, "ok"));
    loadShows();
  } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
}

function removeShowDialog(row) {
  dialog("Remove Show?", (close) => {
    const said = el("div");
    const remove = el("button", { class: "primary" }, "Remove Show");
    remove.addEventListener("click", busy(remove, async () => {
      await api("/api/shows/remove", { json: { name: row.name } });
      close();
      if (route.view === "show" && route.show === row.name) go("shows");
      pageNotice().replaceChildren(notice(`${bare(row.name)} was removed. It is under Removed Shows at the foot of this page until you delete it there.`, "ok"));
      loadShows();
    }, said));
    return [[el("p", { class: "muted" }, `${bare(row.name)} leaves the list, with its edits, set pieces, screens, views and undo history. Nothing is deleted yet: Removed Shows, at the foot of the Shows page, restores it.`), said],
      [el("button", { onclick: close }, "Cancel"), remove]];
  });
}

// The shows taken off the list, at the foot of the Shows page: each can be restored, or deleted for good.
let removedOpen = false;    // the list stays open, once opened, while the page is drawn again
function removedShows(rows) {
  if (!rows || !rows.length) return null;
  const restore = (row) => busy(null, async () => {
    const answer = await api("/api/shows/restore", { json: { id: row.id } });
    pageNotice().replaceChildren(notice(answer.renamed ? `${bare(row.name)} is back as ${bare(answer.name)}, as a show of its name is here now.` : `${bare(row.name)} is back.`, "ok"));
    loadShows();
  });
  const destroy = (row) => dialog("Delete Show for Good?", (close) => {
    const said = el("div");
    const confirm = el("button", { class: "danger" }, icon("trash"), "Delete");
    confirm.addEventListener("click", busy(confirm, async () => {
      await api("/api/shows/delete", { json: { id: row.id } });
      close();
      loadShows();
    }, said));
    return [[el("p", { class: "muted" }, `${bare(row.name)}, with everything kept beside it, is deleted from this computer. This cannot be undone.`), said],
      [el("button", { onclick: close }, "Cancel"), confirm]];
  });
  return el("details", { class: "how", open: removedOpen, ontoggle: (event) => { removedOpen = event.currentTarget.open; } }, el("summary", {}, `Removed Shows (${rows.length})`),
    el("div", { class: "list" }, rows.map((row) => el("div", { class: "row-item" },
      el("div", { class: "body" }, el("div", { class: "title" }, bare(row.name)),
        el("div", { class: "meta" }, `Removed ${new Date(row.removed * 1000).toLocaleString()} · ${size(row.size)}`)),
      el("div", { class: "actions" }, el("button", { onclick: restore(row) }, "Restore"),
        el("button", { class: "subtle danger", onclick: () => destroy(row) }, icon("trash"), "Delete…"))))));
}

async function sendShow(row) {
  try {
    const answer = await api("/api/xchange/send", { json: { name: row.name } });
    pageNotice().replaceChildren(notice(answer.told.length ? `${bare(row.name)} was offered to ${answer.told.join(", ")}.`
      : `${bare(row.name)} is on offer, but no other station is in the group yet. Stations that join will see it.`, answer.told.length ? "ok" : "info"));
  } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
}

function discardEdits(row) {
  dialog("Discard all edits?", (close) => {
    const confirm = el("button", { class: "primary", onclick: busy(null, async () => {
      const answer = await api("/api/edits/discard", { json: { name: row.name } });
      close();
      pageNotice().replaceChildren(answer.discarded ? notice(`${bare(row.name)} is back to how its MVR describes it. The edits were kept as ${answer.kept_as} in the shows folder, and Undo brings them back.`, "ok") : "");
      loadShows();
    }) }, "Discard Edits");
    return [el("p", { class: "muted" }, `The ${plural(row.edited, "item")} edited, added or removed in Openviz or the Unreal Editor return to how the MVR describes them. The edits are kept as a backup file, and Undo restores them.`),
      [el("button", { onclick: close }, "Cancel"), confirm]];
  });
}

function tabBody(row, tab) {
  if (tab === "stage") return stagePanel(row);
  if (tab === "types") return typesPanel(row.name);
  if (tab === "pieces") return piecesPanel(row.name);
  if (tab === "screens") return el("div", { class: "stack" }, screensPanel(row.name), projectorsPanel(row.name));
  if (tab === "layers") return layersPanel(row);
  if (tab === "cues") return cuesPanel(row.name);
  if (tab === "control") return controlPanel(row.name);
  // The patch and the paperwork both read the show's fixtures; the paperwork also what was set about its paper.
  // Both are asked for here, so that the page is whole when it is put on the window: the paperwork's settings,
  // asked for only once its panel was drawn, came after that, and every redraw of that tab jumped to its top.
  const holder = el("div", {}, el("p", { class: "muted" }, "Loading…"));
  const asked = [api(`/api/show?name=${encodeURIComponent(row.name)}`)];
  if (tab === "paper") asked.push(api(`/api/paper?name=${encodeURIComponent(row.name)}`), api(`/api/presentation?name=${encodeURIComponent(row.name)}`));
  gather(Promise.all(asked))
    .then(([detail, paper, present]) => { 
      const panel = tab === "paper" ? paperPanel(detail, paper) : patchPanel(detail);
      if (tab === "paper") panel.append(presentationCard(present));    // after everything that is about paper
      put(holder, panel);
      drawn();
    })
    .catch((error) => put(holder, notice(error.message, "error")));
  return holder;
}

// ------------------------------------------------------------------------------------- patch

const PROBLEMS = { overlap: "address conflict", past_end: "runs past the end of its universe", unpatched: "no DMX address" };
const NOTES = { moved: "moved", repatched: "re-patched", remoded: "mode changed", renamed: "renamed", reinverted: "pan/tilt inverted",
  notype: "fixture type missing (excluded)", nomode: "mode not found (first mode used)", added: "added in Openviz", removed: "removed from show",
  unplaced: "no position (hidden)", retyped: "fixture type replaced" };
const CHANGED = ["moved", "repatched", "remoded", "renamed", "reinverted", "retyped"];    // what "Reset to MVR" undoes
// Lengths are shown in the window's units (Lengths, stage.js) and typed in them or with a unit of their own; rotations in degrees, to the hundredth.
const metres = (millimetres) => Lengths.field(millimetres / 1000);
const placeText = (place) => place.map((value) => metres(value)).join(", ") + (Lengths.feet ? "" : " m");
const weightText = (kg) => { const value = Lengths.feet ? kg * 2.2046226 : kg; return `${value >= 100 ? Math.round(value).toLocaleString() : value.toFixed(1)} ${Lengths.feet ? "lb" : "kg"}`; };
const inUnits = (title) => title.replace("(m)", `(${Lengths.unit()})`);
const lengthIn = (box, what) => {    // in millimetres
  const value = Lengths.read(box.value);
  if (!Number.isFinite(value)) throw new Error(`${what} is a length, such as ${Lengths.feet ? `12' 6" or 3.8 m` : `3.5 or 12' 6"`}.`);
  return Math.round(value * 1e6) / 1000;
};
// The window's units, whenever the settings have been read or changed.
const setUnits = () => { Lengths.feet = state.units === "imperial"; };
const degrees = (value) => String(Math.round(value * 100) / 100);
const newPatchKept = () => ({ filter: "", only: false, ticked: new Set(), note: null, sort: null, down: false });

// What each sortable column of the patch list sorts by: a key, or null for a row with nothing there.
const SORTS = {
  id: (row) => row.id === "" || row.id === undefined ? null : row.id,
  name: (row) => row.name,
  type: (row) => typeName(row.type),
  mode: (row) => row.mode,
  address: (row) => row.universe > 0 && !row.notes.includes("notype") && !row.notes.includes("removed") ? [row.universe, row.address] : null,
  slots: (row) => row.slots || null,
  // From the front of the stage back, then from stage right across, then from the floor up.
  place: (row) => row.place && !row.notes.includes("unplaced") ? [row.place[1], row.place[0], row.place[2]] : null,
  layer: (row) => row.layer || null,
};
const naturally = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
function compareKeys(a, b) {
  if (Array.isArray(a)) {
    for (let k = 0; k < a.length; k++) if (a[k] !== b[k]) return a[k] < b[k] ? -1 : 1;
    return 0;
  }
  if (typeof a === "number" && typeof b === "number") return a - b;
  return naturally.compare(String(a), String(b));    // "Spot 2" before "Spot 10", IDs as numbers
}

const libraryTypes = async () => (await api("/api/fixtures")).fixtures.filter((row) => !row.error && (row.modes || []).length);

function patchPanel(detail) {
  const kept = patchKept[detail.name] || (patchKept[detail.name] = newPatchKept());
  const listed = new Map(detail.fixtures.filter((row) => row.uuid).map((row) => [row.uuid, row]));
  for (const uuid of [...kept.ticked]) if (!listed.has(uuid)) kept.ticked.delete(uuid);
  const said = el("div");
  if (kept.note) { said.replaceChildren(notice(kept.note[0], kept.note[1])); kept.note = null; }

  // At a glance: how full the patch is, whether it clashes, and what the rig weighs and draws.
  const adrift = detail.fixtures.filter((row) => row.problems.includes("past_end")).length;
  const totals = detail.totals;
  const onStage = detail.fixtures.filter((row) => !row.notes.includes("notype") && !row.notes.includes("removed")).length;
  const all = detail.fixtures.filter((row) => !row.notes.includes("notype")).length;
  const facts = [[onStage.toLocaleString(), onStage === all ? "Fixtures" : `of ${all.toLocaleString()} fixtures in show`], [String(detail.universes.length), "Universes"]];
  if (totals && totals.weight) facts.push([`${weightText(totals.weight)}`, "Weight"]);
  if (totals && totals.power) facts.push([totals.power >= 1000 ? `${(totals.power / 1000).toFixed(1)} kW` : `${Math.round(totals.power)} W`, "Power"]);
  const clash = detail.conflicts.length ? el("span", { class: "badge bad" }, plural(detail.conflicts.length, "address conflict"))
    : adrift ? null : el("span", { class: "badge good" }, "No address conflicts");
  const caveats = [];
  if (totals && totals.no_weight) caveats.push(`${plural(totals.no_weight, "fixture")} state no weight`);
  if (totals && totals.sources_only) caveats.push(`${totals.sources_only} state only their light sources' power`);
  const exportCsv = el("button", { onclick: busy(null, async () => {
    const answer = await api("/api/export/patch", { json: { name: detail.name } });
    said.replaceChildren(notice(`Saved ${answer.file}. `, "ok", revealButton("exports")));
  }, said) }, icon("download"), "Export CSV");
  const add = el("button", { onclick: () => addFixturesDialog(detail) }, icon("plus"), "Add Fixtures");
  const summary = el("div", { class: "summary-strip" },
    facts.map(([value, label]) => el("div", { class: "fact" }, el("b", {}, value), el("span", {}, label))),
    el("div", { class: "badges" }, clash, adrift ? el("span", { class: "badge bad" }, `${plural(adrift, "fixture")} past the end of a universe`) : null),
    el("div", { class: "grow" }), add, exportCsv);
  const universes = el("details", { class: "how", open: true }, el("summary", {}, "Universe usage"),
    el("div", { class: "universes" }, detail.universes.map((u) =>
      el("span", { class: `universe ${u.conflict ? "clash" : ""}`, title: `${plural(u.fixtures, "fixture")}, ${512 - u.used} slots free` },
        el("b", {}, `U${u.universe}`), ` ${u.used}/512`, el("span", { class: "bar" }, fill("", u.used / 5.12))))),
    caveats.length ? el("p", { class: "help" }, `Weight and power as stated in the fixture files: ${caveats.join("; ")}.`) : null);

  const body = el("tbody");
  const filter = el("input", { type: "search", placeholder: "Filter by name, type, mode, address or remark", "aria-label": "Filter fixtures", value: kept.filter });
  const problemsOnly = el("input", { type: "checkbox", checked: kept.only });
  const inspector = el("div", { class: "card inspector" });
  const count = el("span", { class: "muted small-text" });
  let shown = [];
  // Headings that sort the list: once by that column, again the other way round.
  const heads = [["ID", "id"], ["Name", "name"], ["Address", "address"], ["Fixture Type", "type"], ["Mode", "mode"], ["Slots", "slots"], [inUnits("Position (m)"), "place"], ["Layer", "layer"]]
    .map(([title, key]) => {
      const arrow = el("span", { "aria-hidden": "true" });
      const cell = el("th", { class: ["id", "address", "slots", "place"].includes(key) ? "num" : "" },
        el("button", { class: "sort", title: `Sort by ${title.replace(/ \(.*\)/, "").toLowerCase()}`, onclick: () => {
          if (kept.sort === key) kept.down = !kept.down; else { kept.sort = key; kept.down = false; }
          draw();
        } }, title, arrow));
      return { title, key, cell, arrow };
    });
  const remarksOf = (row) => [...row.problems.map((key) => PROBLEMS[key]), ...row.notes.map((key) => NOTES[key])].filter(Boolean).join(", ");
  const redrawInspector = () => {
    const chosen = detail.fixtures.filter((row) => kept.ticked.has(row.uuid));
    count.textContent = chosen.length ? `${plural(chosen.length, "fixture")} selected` + (detail.watching ? ", marked in the visualizer" : "") : "";
    markInVisualizer(detail, chosen);
    inspector.classList.toggle("has-selection", chosen.length > 0);
    put(inspector, chosen.length ? fixtureInspector(detail, chosen, kept)
      : el("div", { class: "card-body" }, el("div", { class: "placeholder" }, icon("pointer"),
        el("div", {}, "Select fixtures to edit them"), el("div", { class: "small-text" }, "Position, rotation, patch, mode, name and ID. Several can be edited at once."))));
  };
  const draw = () => {
    kept.filter = filter.value;
    kept.only = problemsOnly.checked;
    const terms = filter.value.toLowerCase().split(/\s+/).filter(Boolean);
    shown = detail.fixtures.filter((row) => {
      if (problemsOnly.checked && !row.problems.length && !row.notes.includes("notype")) return false;
      const text = `${row.id} ${row.name} ${row.type} ${row.mode} ${row.layer} ${row.universe}.${row.address} ${remarksOf(row)}`.toLowerCase();
      return terms.every((term) => text.includes(term));
    });
    if (kept.sort && SORTS[kept.sort]) {
      const order = SORTS[kept.sort];
      // Rows with nothing to sort by (no address, no position) stay at the foot either way round.
      shown = shown.map((row, index) => [row, index]).sort(([a, i], [b, j]) => {
        const ka = order(a), kb = order(b);
        if ((ka === null) !== (kb === null)) return ka === null ? 1 : -1;
        const c = ka === null ? 0 : compareKeys(ka, kb);
        return (kept.down ? -c : c) || i - j;
      }).map(([row]) => row);
    }
    for (const head of heads) {
      const on = head.key === kept.sort;
      head.cell.setAttribute("aria-sort", on ? (kept.down ? "descending" : "ascending") : "none");
      head.arrow.textContent = on ? (kept.down ? " ↓" : " ↑") : "";
    }
    body.replaceChildren(...shown.map((row) => {
      const gone = row.notes.includes("removed");
      const out = row.notes.includes("notype") || gone;
      const address = out ? "" : row.universe > 0 ? `${row.universe}.${row.address}` : "—";
      const place = out || !row.place ? "" : row.notes.includes("unplaced") ? "—" : `${metres(row.place[0])}, ${metres(row.place[1])}, ${metres(row.place[2])}`;
      const tick = el("input", { type: "checkbox", checked: kept.ticked.has(row.uuid), disabled: !row.uuid, "aria-label": `Select ${row.name}` });
      const line = el("tr", { class: `${row.problems.length ? "problem" : out ? "out" : ""} ${kept.ticked.has(row.uuid) ? "chosen" : ""}` },
        el("td", {}, tick), el("td", { class: "num" }, row.id), el("td", { class: "clip", title: row.name }, row.name),
        el("td", { class: "num" }, address), el("td", { class: "clip", title: row.type }, typeName(row.type)), el("td", { class: "clip narrow", title: row.mode }, row.mode),
        el("td", { class: "num" }, row.slots ? String(row.slots) : ""), el("td", { class: "num" }, place),
        el("td", { class: "clip narrow", title: row.layer }, row.layer), el("td", { class: "wrap remarks" }, remarksOf(row)));
      // As in a file list: a click selects that fixture alone (again: none), Command or Control (or its box)
      // adds or takes it away, Shift selects the run from the fixture clicked before.
      const choose = (how) => {
        if (!row.uuid) return;
        if (how === "range" && kept.anchor && shown.some((other) => other.uuid === kept.anchor)) {
          const from = shown.findIndex((other) => other.uuid === kept.anchor);
          const to = shown.indexOf(row);
          for (const other of shown.slice(Math.min(from, to), Math.max(from, to) + 1)) if (other.uuid) kept.ticked.add(other.uuid);
        } else if (how === "toggle") {
          if (kept.ticked.has(row.uuid)) kept.ticked.delete(row.uuid); else kept.ticked.add(row.uuid);
          kept.anchor = row.uuid;
        } else {
          const alone = kept.ticked.size === 1 && kept.ticked.has(row.uuid);
          kept.ticked.clear();
          if (!alone) kept.ticked.add(row.uuid);
          kept.anchor = row.uuid;
        }
        draw();
        redrawInspector();
      };
      tick.addEventListener("click", (event) => { event.stopPropagation(); choose(event.shiftKey ? "range" : "toggle"); });
      line.addEventListener("click", (event) => choose(event.shiftKey ? "range" : event.metaKey || event.ctrlKey ? "toggle" : "one"));
      return line;
    }));
    if (!shown.length) body.replaceChildren(el("tr", {}, el("td", { colspan: "10", class: "muted" }, "No fixtures match the filter.")));
  };
  filter.addEventListener("input", draw);
  problemsOnly.addEventListener("change", draw);

  const select = (rows) => { kept.ticked.clear(); for (const row of rows) if (row.uuid) kept.ticked.add(row.uuid); draw(); redrawInspector(); };
  const loose = detail.fixtures.filter((row) => row.notes.includes("unplaced"));
  // A console connected over CITP: its patch against this show's, and what is selected on it.
  const desk = detail.console;
  const deskName = desk && desk.consoles.length ? desk.consoles.join(", ") : "The console";
  const onDesk = desk ? detail.fixtures.filter((row) => row.uuid && desk.selected.includes(row.uuid)) : [];
  const deskLine = !desk ? null : !desk.fixtures
    ? notice(`${deskName} is connected over CITP and has not told its patch.`, "")
    : notice(`${deskName} has ${plural(desk.fixtures, "fixture")} patched (CITP). ` +
      (desk.differ.length ? `${plural(desk.differ.length, "address", "addresses")} of this show ${desk.differ.length === 1 ? "differs" : "differ"} from the console's. ` : "Every fixture the console and this show share has the console's address. "),
      desk.differ.length ? "info" : "ok",
      desk.differ.length || desk.only_console.length ? el("button", { class: "link", onclick: () => consolePatchDialog(detail) }, "Review…") : null);
  // Groups of one's own: selected from here, made from what is selected, hidden from the Layers tab.
  const groups = detail.groups || [];
  const inGroup = (group) => { const ids = new Set(group.uuids.map((uuid) => uuid.toUpperCase())); return detail.fixtures.filter((row) => row.uuid && ids.has(row.uuid.toUpperCase())); };
  const selectMenu = menuButton("Select", [
    { label: "All Listed", hint: "Every fixture the filter shows", run: () => select(shown) },
    loose.length ? { label: `Unpositioned (${loose.length.toLocaleString()})`, hint: "Fixtures the MVR gives no position", run: () => select(loose) } : null,
    { label: "None", run: () => select([]) },
    groups.length ? "-" : null,
    ...groups.map((group) => ({ label: `${group.name} (${group.count.toLocaleString()})`, hint: group.hidden ? "Group, hidden in the visualizer" : "Group", run: () => select(inGroup(group)) })),
    desk ? "-" : null,
    desk ? { label: "Selected on the Console", hint: "The fixtures selected on the console now, by their fixture IDs (CITP)", run: async () => {
      // Asked for afresh: what is selected on a console changes by the second.
      let now = onDesk;
      try {
        const fresh = (await api(`/api/show?name=${encodeURIComponent(detail.name)}`)).console;
        if (fresh) now = detail.fixtures.filter((row) => row.uuid && fresh.selected.includes(row.uuid));
      } catch (error) { /* what the tab was drawn with will do */ }
      select(now);
      if (!now.length) said.replaceChildren(notice("Nothing is selected on the console, or nothing this show has by that fixture ID.", ""));
    } } : null,
    desk && desk.consoles.length ? { label: "Select These on the Console", get disabled() { return !kept.ticked.size; }, hint: "Tells the console to select the fixtures selected here", run: async () => {
      try {
        const answer = await api("/api/citp/select", { json: { name: detail.name, uuids: [...kept.ticked] } });
        said.replaceChildren(notice(`${plural(answer.selected, "fixture")} selected on ${deskName}.`, "ok"));
      } catch (error) { said.replaceChildren(notice(error.message, "error")); }
    } } : null,
    "-",
    { label: "Save Selection as Group…", get disabled() { return !kept.ticked.size; }, hint: "Name the selected fixtures, to select them again or hide them together", run: () => groupDialog(detail.name, [...kept.ticked], groups) },
  ]);
  const noPlace = !loose.length ? null : notice(`${plural(loose.length, "fixture")} ${loose.length === 1 ? "has" : "have"} no position in the MVR: the console patched ${loose.length === 1 ? "it" : "them"} but never placed ${loose.length === 1 ? "it" : "them"} in 3D. ` +
    `${loose.length === 1 ? "It is" : "They are"} hidden, since ${loose.length === 1 ? "it" : "they"} would all light up in one spot. Select ${loose.length === 1 ? "it" : "them"}, give the first a position and set the spacing for the rest, or place them on the Stage tab.`, "info");

  const wrap = el("div", { class: "tablewrap" }, el("table", { class: "select" },
    el("thead", {}, el("tr", {}, ["", "ID", "Name", "Address", "Fixture Type", "Mode", "Slots", inUnits("Position (m)"), "Layer", "Remarks"].map((title) => {
      const head = heads.find((h) => h.title === title);
      return head ? head.cell : el("th", {}, title);
    }))), body));
  draw();
  redrawInspector();
  wrap.addEventListener("scroll", () => { kept.scroll = wrap.scrollTop; });
  if (kept.scroll) afterDraw.push(() => { wrap.scrollTop = kept.scroll; });    // once it is on the page: before that it has no height to scroll
  return el("div", {}, summary, universes, said, noPlace, deskLine,
    el("div", { class: "patch-layout" },
      el("div", {},
        el("div", { class: "toolbar" }, el("div", { class: "search" }, icon("search"), filter),
          el("label", { class: "check small-text" }, problemsOnly, "Problems only"), selectMenu, count),
        wrap,
        el("p", { class: "help" }, "Addresses are universe.slot of each fixture's first DMX break. Positions are x, y, z: x toward stage left (house right), y upstage, z up. " +
          (detail.open ? "This show is open in the visualizer: edits appear there within half a second." : "A show that is open in the visualizer picks up edits immediately.") +
          " The MVR file itself is never modified; Export MVR writes a new one.")),
      inspector));
}

// What a console connected over CITP has patched, against the show: the addresses that differ, which can be
// taken over in one step, and what the console has that the show does not.
function consolePatchDialog(detail) {
  const desk = detail.console;
  dialog("Console Patch", (close) => {
    const said = el("div");
    const take = el("button", { class: "primary", disabled: !desk.differ.length }, desk.differ.length === 1 ? "Apply Console Address" : `Apply ${desk.differ.length} Console Addresses`);
    take.addEventListener("click", busy(take, async () => {
      const answer = await api("/api/citp/patch", { json: { name: detail.name } });
      close();
      (patchKept[detail.name] = patchKept[detail.name] || newPatchKept()).note = [`${plural(answer.changed, "fixture")} given the console's ${answer.changed === 1 ? "address" : "addresses"}. Undo in the show's header takes it back.`, "ok"];
      loadShows();
    }, said));
    const table = (heads, rows) => el("div", { class: "tablewrap" }, el("table", {}, el("thead", {}, el("tr", {}, heads.map((head, index) => el("th", { class: index === 0 || index > 1 ? "num" : "" }, head)))),
      el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map((cell, index) => el("td", { class: index === 0 || index > 1 ? "num" : "" }, String(cell))))))));
    return [[
      el("p", { class: "muted" }, `${desk.consoles.join(", ") || "A console"} told Openviz its patch over CITP: ${plural(desk.fixtures, "fixture")}, matched to this show's by fixture ID.`),
      desk.differ.length ? [el("h4", {}, "Addresses That Differ"), table(["ID", "Name", "This Show", "Console"], desk.differ.map((row) => [row.id, row.name, row.show, row.console]))]
        : el("p", {}, "Every fixture the console and this show share has the console's address."),
      desk.only_console.length ? [el("h4", {}, "On the Console, Not in This Show"), table(["ID", "Name", "Console"], desk.only_console.map((row) => [row.id, row.name, row.console])),
        el("p", { class: "help" }, "Openviz does not add these: a newer MVR from the console brings them (Replace MVR… in the show's menu).")] : null,
      desk.only_show ? el("p", { class: "help" }, `${plural(desk.only_show, "fixture")} of this show ${desk.only_show === 1 ? "has" : "have"} a fixture ID the console did not name.`) : null,
      said], [el("button", { onclick: close }, "Close"), take]];
  }, { wide: true });
}

// A visualizer that is showing this show marks the fixtures selected here with a box round each: told a moment
// after the selection settles, and only when it has changed.
let markTimer = null;
let markedLast = "";
function markInVisualizer(detail, chosen) {
  if (!detail.watching) return;
  const uuids = chosen.filter((row) => !row.notes.includes("removed")).map((row) => row.uuid);
  const key = `${detail.name}\n${uuids.join(",")}`;
  if (key === markedLast) return;
  clearTimeout(markTimer);
  markTimer = setTimeout(() => {
    markedLast = key;
    api("/api/show/mark", { json: { name: detail.name, uuids } }).catch(() => { markedLast = ""; });
  }, 150);
}

// Naming selected fixtures as a group of the show, or adding them to one it has.
function groupDialog(show, uuids, groups) {
  dialog("Save as Group", (close) => {
    const said = el("div");
    const name = el("input", { type: "text", class: "wide", placeholder: "Group name", "aria-label": "Group name", autocomplete: "off", autofocus: true });
    const into = el("select", { "aria-label": "Add to an existing group" }, el("option", { value: "" }, "A new group"),
      groups.map((group) => el("option", { value: group.id }, `Add to ${group.name}`)));
    into.addEventListener("change", () => { name.disabled = !!into.value; });
    const save = el("button", { class: "primary" }, "Save Group");
    save.addEventListener("click", busy(save, async () => {
      if (into.value) await api("/api/group/set", { json: { name: show, id: into.value, changes: { add: uuids } } });
      else await api("/api/group/add", { json: { name: show, group: name.value, uuids } });
      close();
      loadShows();
    }, said));
    const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
    return [[el("p", { class: "muted" }, `${plural(uuids.length, "fixture")} selected. A group can be selected again from the Select menu, and hidden in the visualizer from the Layers tab.`),
      groups.length ? field("Save To", into) : null, field("Name", name), said],
      [el("button", { onclick: close }, "Cancel"), save]];
  });
}

// The inspector beside the patch list, for the fixtures selected. For one fixture every field shows
// what it has, and what is changed is applied. For several an empty field leaves them as they are;
// a position is that of the first with the others spaced out from it, a patch runs on from one to
// the next, names and IDs count up.
function fixtureInspector(detail, chosen, kept) {
  const one = chosen.length === 1 ? chosen[0] : null;
  const many = chosen.length > 1;
  const live = chosen.filter((row) => !row.notes.includes("removed"));
  const said = el("div");
  const input = (label, value) => el("input", { type: "text", "aria-label": label, value: value == null ? "" : String(value), autocomplete: "off", placeholder: many ? "—" : "" });
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);

  const name = input("Name", one ? one.name : "");
  const numbered = input("Number names from", "");
  const id = input(many ? "First fixture ID" : "Fixture ID", one ? one.id : "");
  const patched = one && one.universe > 0;
  const universe = input("Universe", patched ? one.universe : "");
  const address = input("Address", patched ? one.address : "");
  // The modes every selected fixture has: one of them can be set for all.
  const shared = live.length && live.every((row) => row.modes.length) ? live[0].modes.filter((mode) => live.every((row) => row.modes.some((other) => other.name === mode.name))) : [];
  const mode = !shared.length ? null : el("select", { "aria-label": "Mode", class: "wide" },
    many ? el("option", { value: "" }, "Unchanged") : null,
    shared.map((entry) => el("option", { value: entry.name, selected: !!one && entry.name === one.mode }, `${entry.name} (${plural(entry.slots, "slot")})`)));
  const placed = one && one.place && !one.notes.includes("unplaced");
  const at = ["x", "y", "z"].map((axis, index) => input(`Position ${axis}`, placed ? metres(one.place[index]) : ""));
  const step = ["x", "y", "z"].map((axis) => input(`Spacing ${axis}`, ""));
  const by = ["x", "y", "z"].map((axis) => input(`Move by ${axis}`, ""));
  const turn = ["X", "Y", "Z"].map((axis, index) => input(`Rotation ${axis}`, one && one.place ? degrees(one.place[3 + index]) : ""));
  const mirror = (key, has) => !live.some((row) => row[has]) ? null : el("select", { "aria-label": key === "invert_pan" ? "Pan" : "Tilt", class: "wide" },
    many ? el("option", { value: "" }, "Unchanged") : null,
    el("option", { value: "0", selected: !!one && !one[key] }, "Normal"), el("option", { value: "1", selected: !!one && one[key] }, "Inverted"));
  const pan = mirror("invert_pan", "has_pan");
  const tilt = mirror("invert_tilt", "has_tilt");

  // What the form says is to change. Throws with what is wrong.
  const read = () => {
    const changes = {};
    const number = (box, what, whole) => {
      const text = box.value.trim().replace(",", ".");
      const value = Number(text);
      if (!text || !Number.isFinite(value) || (whole && !Number.isInteger(value))) throw new Error(`${what} must be ${whole ? "a whole number" : "a number"}.`);
      return value;
    };
    const was = (box, value) => one && box.value.trim() === String(value == null ? "" : value);    // one fixture, and the field as it was shown
    if (name.value.trim() && !was(name, one && one.name)) {
      changes.name = name.value.trim();
      if (many && numbered.value.trim()) changes.number = number(numbered, "The starting number", true);
    }
    if (!was(id, one && one.id) && (id.value.trim() || one)) changes.id = id.value.trim() ? number(id, "Fixture ID", true) : "";
    if (universe.value.trim() || address.value.trim()) {
      if (!(patched && was(universe, one.universe) && was(address, one.address))) {
        changes.universe = number(universe, "Universe", true);
        if (changes.universe > 0) changes.address = number(address, "Address", true);
      }
    } else if (patched) {
      changes.universe = 0;    // both emptied: unpatched
    }
    if (mode && mode.value && !(one && mode.value === one.mode)) changes.mode = mode.value;
    ["x", "y", "z"].forEach((axis, index) => {
      if (at[index].value.trim() && !(placed && was(at[index], metres(one.place[index])))) changes[axis] = lengthIn(at[index], `Position ${axis}`);
      if (many && step[index].value.trim()) changes[`step${axis}`] = lengthIn(step[index], `Spacing ${axis}`);
      if (by[index].value.trim()) changes[`d${axis}`] = lengthIn(by[index], `Move by ${axis}`);
    });
    ["rx", "ry", "rz"].forEach((key, index) => {
      if (turn[index].value.trim() && !(one && one.place && was(turn[index], degrees(one.place[3 + index])))) changes[key] = number(turn[index], "Rotation");
    });
    if (pan && pan.value && !(one && (pan.value === "1") === one.invert_pan)) changes.invertpan = pan.value === "1";
    if (tilt && tilt.value && !(one && (tilt.value === "1") === one.invert_tilt)) changes.inverttilt = tilt.value === "1";
    return changes;
  };
  const title = one ? `${one.id ? `${one.id} · ` : ""}${one.name}` : plural(chosen.length, "fixture");
  const send = async (changes, what, rows) => {
    await api("/api/show/set", { json: { name: detail.name, uuids: (rows || live).map((row) => row.uuid), changes } });
    kept.note = [what, "ok"];
    loadShows();
  };
  const apply = el("button", { class: "primary" }, "Apply");
  apply.addEventListener("click", busy(apply, async () => {
    const changes = read();
    if (!Object.keys(changes).length) throw new Error("Nothing was changed.");
    if (!live.length) throw new Error("Restore removed fixtures before editing them.");
    await send(changes, `${one ? title : plural(live.length, "fixture")} updated.`);
  }, said));
  for (const box of [name, numbered, id, universe, address, ...at, ...step, ...by, ...turn]) {
    box.addEventListener("keydown", (event) => { if (event.key === "Enter") apply.click(); });
  }
  const spin = el("button", { title: "Rotates each fixture 180° about its own vertical axis; a moving head then tilts the other way" }, "Rotate 180°");
  spin.addEventListener("click", busy(spin, () => send({ spin: 180 }, `${one ? title : plural(live.length, "fixture")} rotated 180°.`), said));
  const changed = live.filter((row) => row.notes.some((note) => CHANGED.includes(note)) && !row.notes.includes("added"));
  const reset = !changed.length ? null : el("button", { title: "Position, patch, mode, name, inversion, fixture type and pixel order as the MVR and the fixture type have them" }, "Reset to MVR");
  if (reset) reset.addEventListener("click", busy(reset, () => send({ reset: "all" }, `${plural(changed.length, "fixture")} reset to the MVR.`, changed), said));
  // Removing fixtures, or restoring those of the MVR. A fixture added in Openviz is deleted when removed.
  const gone = chosen.filter((row) => row.notes.includes("removed"));
  const remove = async (rows, restore) => {
    await api("/api/show/remove", { json: { name: detail.name, uuids: rows.map((row) => row.uuid), restore } });
    kept.note = [`${plural(rows.length, "fixture")} ${restore ? "restored" : "removed from the show"}.`, "ok"];
    loadShows();
  };
  const out = !live.length ? null : el("button", { class: "danger", title: "Removes them from the show. Fixtures from the MVR can be restored; fixtures added in Openviz are deleted." }, icon("trash"), "Remove");
  if (out) out.addEventListener("click", busy(out, () => remove(live, false), said));
  const restore = !gone.length ? null : el("button", {}, gone.length === chosen.length ? "Restore" : `Restore ${gone.length} Removed`);
  if (restore) restore.addEventListener("click", busy(restore, () => remove(gone, true), said));
  const retyped = live.filter((row) => row.notes.includes("retyped"));
  const changeType = !live.length ? null : el("button", { title: "Replace the fixture type of these fixtures with one from your library" }, "Change Type…");
  if (changeType) changeType.addEventListener("click", () => changeTypeDialog(detail, live, one ? title : plural(live.length, "fixture"), send));
  const revertType = !retyped.length ? null : el("button", { title: "The fixture type and mode the MVR specifies" }, "Revert Type");
  if (revertType) revertType.addEventListener("click", busy(revertType, () => send({ reset: "type" }, `${plural(retyped.length, "fixture")} reverted to the MVR's fixture type.`, retyped), said));

  // Aiming fixtures that do not pan or tilt: each is rotated where it hangs so that its beam points at a spot.
  const still = live.filter((row) => !row.has_pan && !row.has_tilt);
  const aimAt = ["x", "y", "z"].map((axis) => el("input", { type: "text", "aria-label": `Aim at ${axis}`, autocomplete: "off" }));
  // Somewhere to aim at: the rig file's focus points, and the show's set pieces once they are fetched.
  const targets = {};
  const focusPoints = detail.focus_points || [];
  focusPoints.forEach((point) => { targets[`focus:${point.uuid}`] = point.place; });
  const aimPick = el("select", { "aria-label": "Aim at a focus point or set piece", class: "wide" }, el("option", { value: "" }, "Choose…"),
    focusPoints.length ? el("optgroup", { label: "Focus Points" }, focusPoints.map((point) => el("option", { value: `focus:${point.uuid}` }, point.name))) : null);
  const aimPieces = el("div", { class: "grow", hidden: !focusPoints.length }, el("label", { class: "field" }, el("span", {}, "Focus Point or Set Piece"), aimPick));
  aimPick.addEventListener("change", () => {
    const place = targets[aimPick.value];
    if (place) place.forEach((value, index) => { aimAt[index].value = metres(value); });
  });
  // One fixture the rig file aims at a focus point: that point to start with.
  if (one && one.focus && targets[`focus:${one.focus}`]) {
    aimPick.value = `focus:${one.focus}`;
    targets[aimPick.value].forEach((value, index) => { aimAt[index].value = metres(value); });
  }
  const aimButton = el("button", {}, still.length === 1 ? "Aim Fixture" : "Aim Fixtures");
  // The spot typed, kept under a name: it is then on the plot and in the paperwork, with whatever is aimed at it.
  const aimKeep = el("button", { class: "subtle", title: "Keep this spot as a focus point of the show: marked on the plot and listed in the paperwork" }, "Save as Focus Point…");
  aimKeep.addEventListener("click", () => {
    let place;
    try {
      place = aimAt.map((box, index) => lengthIn(box, `Aim At ${"XYZ"[index]}`));
    } catch (error) { said.replaceChildren(notice(error.message, "error")); return; }
    dialog("Save as Focus Point", (close) => {
      const told = el("div");
      // The dialog opens in its name field (autofocus), not on its close button, where a space typed would close it.
      const named = el("input", { type: "text", class: "wide", placeholder: "Lectern, Drum Riser, Downstage Centre…", "aria-label": "Focus point name", autocomplete: "off", autofocus: true });
      const keep = el("button", { class: "primary" }, "Save Focus Point");
      keep.addEventListener("click", busy(keep, async () => {
        await api("/api/focus/add", { json: { name: detail.name, point: named.value, place } });
        close();
        kept.note = [`Focus point ${named.value.trim()} saved at ${placeText(place)}.`, "ok"];
        loadShows();
      }, told));
      named.addEventListener("keydown", (event) => { if (event.key === "Enter") keep.click(); });
      return [[el("p", { class: "muted" }, `At ${placeText(place)}. Focus points are marked on the plot, and the paperwork lists the fixtures aimed at each. Rename, move or remove them on the Paperwork tab.`),
        el("label", { class: "field" }, el("span", {}, "Name"), named), told],
        [el("button", { onclick: close }, "Cancel"), keep]];
    });
  });
  const unaimed = { moves: "they pan or tilt, so the console aims them", unplaced: "they have no position yet", nobeam: "they have no beam", unreadable: "their fixture type cannot be read" };
  aimButton.addEventListener("click", busy(aimButton, async () => {
    const point = aimAt.map((box, index) => lengthIn(box, `Aim At ${"XYZ"[index]}`));
    const answer = await api("/api/show/set", { json: { name: detail.name, uuids: still.map((row) => row.uuid), changes: { aimx: point[0], aimy: point[1], aimz: point[2] } } });
    const reasons = [...new Set(answer.not_aimed.map((entry) => unaimed[entry.why] || entry.why))];
    if (!answer.aimed.length) throw new Error(`Nothing was aimed: ${reasons.join("; ")}.`);
    kept.note = [`${plural(answer.aimed.length, "fixture")} aimed at ${placeText(point)}.` +
      (answer.not_aimed.length ? ` ${plural(answer.not_aimed.length, "fixture")} not aimed: ${reasons.join("; ")}.` : ""), "ok"];
    loadShows();
  }, said));
  for (const box of aimAt) box.addEventListener("keydown", (event) => { if (event.key === "Enter") aimButton.click(); });

  // Hanging them on a truss of the show's set pieces: at its height, spread evenly along it, rotated with it.
  const hang = el("div");
  if (live.length) {
    api(`/api/show/pieces?name=${encodeURIComponent(detail.name)}`).then((answer) => {
      if (still.length && answer.pieces.length) {
        // A set piece's middle, half way up: where a performer's chest or a deck's top would be lit.
        answer.pieces.forEach((piece) => { targets[`piece:${piece.id}`] = [piece.x, piece.y, piece.z + piece.height / 2]; });
        aimPick.append(el("optgroup", { label: "Set Pieces" }, answer.pieces.map((piece) => el("option", { value: `piece:${piece.id}` }, piece.name))));
        aimPieces.hidden = false;
      }
      const trusses = answer.pieces.filter((piece) => ["truss", "triangle", "pipe"].includes(piece.kind));
      if (!trusses.length) return;
      const pick = el("select", { "aria-label": "Truss", class: "wide" }, trusses.map((truss) => el("option", { value: truss.id }, `${truss.name} (${Lengths.say(truss.width / 1000)})`)));
      const hangButton = el("button", {}, "Hang");
      hangButton.addEventListener("click", busy(hangButton, () => {
        const truss = trusses.find((piece) => piece.id === pick.value);
        const angle = truss.turn * Math.PI / 180;
        const along = [Math.cos(angle), Math.sin(angle)];
        const spacing = truss.width / live.length;
        const first = -truss.width / 2 + spacing / 2;
        return send({ x: Math.round(truss.x + along[0] * first), y: Math.round(truss.y + along[1] * first), z: Math.round(truss.z),
                      stepx: Math.round(along[0] * spacing * 1000) / 1000, stepy: Math.round(along[1] * spacing * 1000) / 1000, rz: truss.turn },
          `${one ? title : plural(live.length, "fixture")} hung on ${truss.name}.`);
      }, said));
      put(hang, el("h4", {}, "Hang on Truss or Pipe"), el("div", { class: "grid2" }, pick, hangButton),
        el("p", { class: "help" }, many ? "Spaced evenly along it, at its height." : "At its middle, at its height."));
    }).catch(() => null);
  }
  // How their pixels are ordered, as each fixture's own menu would be set: applied at once, kept for these fixtures alone.
  const rowed = live.filter((row) => row.pixels && row.pixels.rows.length);
  let pixelBlock = null;
  if (rowed.length && rowed.length === live.length) {
    const same = (a, b) => a.toLowerCase() === b.toLowerCase();
    const rows = rowed[0].pixels.rows.filter((row) => rowed.every((other) => other.pixels.rows.some((theirs) => theirs.name === row.name)));
    const swaps = rowed[0].pixels.swaps.filter((kind) => rowed.every((other) => other.pixels.swaps.includes(kind)));
    const count = (key, name) => rowed.filter((row) => row.pixels[key].some((other) => same(other, name))).length;
    const names = rows.map((row) => row.name);
    const order = { invert: names.filter((name) => count("invert", name) === rowed.length), swap: swaps.filter((kind) => count("swap", kind) === rowed.length) };
    const mixed = { invert: names.filter((name) => count("invert", name) % rowed.length), swap: swaps.filter((kind) => count("swap", kind) % rowed.length) };
    const own = rowed.filter((row) => row.pixels.own);
    const what = one ? title : plural(rowed.length, "fixture");
    const controls = !rows.length ? [] : pixelOrderControls(rows, swaps, order, (next) => {
      // Only what this click changed, on top of what each fixture has.
      const gained = (from, to) => to.filter((name) => !from.some((other) => same(other, name)));
      const changes = {};
      for (const [key, list] of [["pixelinvert", gained(order.invert, next.invert)], ["pixelnormal", gained(next.invert, order.invert)],
        ["pixelswap", gained(order.swap, next.swap)], ["pixelunswap", gained(next.swap, order.swap)]]) {
        if (list.length) changes[key] = list;
      }
      const told = [].concat((changes.pixelinvert || []).map((row) => `${row} inverted`), (changes.pixelnormal || []).map((row) => `${row} no longer inverted`),
        (changes.pixelswap || []).map((kind) => `${kind} rows swapped`), (changes.pixelunswap || []).map((kind) => `${kind} rows no longer swapped`));
      if (told.length) send(changes, `${what}: ${told.join(", ")}.`, rowed).catch((error) => said.replaceChildren(notice(error.message, "error")));
    }, mixed);
    const typeOrder = !own.length ? null : el("button", { class: "small", title: "Each fixture's pixel order as set for its fixture type under Fixture Types" }, "Use Type's Order");
    if (typeOrder) typeOrder.addEventListener("click", busy(typeOrder, () => send({ reset: "pixels" }, `${plural(own.length, "fixture")} now ${own.length === 1 ? "follows its" : "follow their"} fixture type's pixel order.`, own), said));
    if (controls.length) {
      pixelBlock = [el("h4", {}, "Pixel Order"), el("div", { class: "stack tight" }, controls.map((group) => el("div", { class: "fields tight" }, group))),
        el("p", { class: "help" }, (own.length === rowed.length ? (one ? "Set for this fixture alone, as on its own menu. " : "Set for these fixtures alone, as on their own menus. ")
          : own.length ? `${plural(own.length, "fixture")} of these ${own.length === 1 ? "has its" : "have their"} own setting; the rest follow their fixture type. `
          : `As set for the fixture type under Fixture Types; a change here is kept for ${one ? "this fixture" : "these fixtures"} alone. `) +
          "For fixtures hung the other way round, or in pairs: the console addresses the pixels as always, and each fixture shows them where its setting puts them.",
          typeOrder ? " " : null, typeOrder)];
    }
  }
  // Barn doors: four leaves set by hand at the front of a fresnel or a par (on a moving fresnel they move with
  // its head). Not in the MVR: kept with the show. Folded away unless one of these already has them; a fixture
  // whose own channels frame its beam keeps its blades.
  let barnBlock = null;
  if (live.length) {
    const still = live;
    const LEAVES = [["top", "Top"], ["right", "Right"], ["bottom", "Bottom"], ["left", "Left"]];
    const doorsOf = (row) => row.barn_doors || { top: 0, right: 0, bottom: 0, left: 0, turn: 0 };
    const shared = (key) => { const first = doorsOf(still[0])[key]; return still.every((row) => doorsOf(row)[key] === first) ? first : null; };
    const leafBoxes = LEAVES.map(([key, label]) => {
      const value = shared(key);
      return [key, el("input", { type: "text", "aria-label": `Barn door ${label.toLowerCase()} leaf, percent`, autocomplete: "off",
        value: value == null ? "" : String(Math.round(value * 100)), placeholder: value == null ? "—" : "" })];
    });
    const turnValue = shared("turn");
    const barnTurn = el("input", { type: "text", "aria-label": "Barn doors rotation, degrees", autocomplete: "off", value: turnValue == null ? "" : degrees(turnValue), placeholder: turnValue == null ? "—" : "" });
    const withDoors = still.filter((row) => row.barn_doors);
    const what = one ? title : plural(still.length, "fixture");
    const applyDoors = el("button", {}, "Apply Barn Doors");
    applyDoors.addEventListener("click", busy(applyDoors, async () => {
      const changes = {};
      for (const [key, box] of leafBoxes) {
        const text = box.value.trim().replace(",", ".").replace("%", "");
        if (!text) continue;
        const value = Number(text);
        if (!Number.isFinite(value) || value < 0 || value > 100) throw new Error("A leaf comes in from 0% (open) to 100% (across the whole beam).");
        changes[`barn${key}`] = Math.round(value * 10) / 1000;
      }
      const turnText = barnTurn.value.trim().replace(",", ".");
      if (turnText) {
        const value = Number(turnText);
        if (!Number.isFinite(value) || value < -360 || value > 360) throw new Error("The rotation is in degrees, -360 to 360.");
        changes.barnturn = value;
      }
      if (!Object.keys(changes).length) throw new Error("Give at least one leaf, or the rotation.");
      await send(changes, `${what}: barn doors set.`, still);
    }, said));
    for (const box of [...leafBoxes.map(([, box]) => box), barnTurn]) box.addEventListener("keydown", (event) => { if (event.key === "Enter") applyDoors.click(); });
    const noDoors = !withDoors.length ? null : el("button", { class: "subtle" }, "Remove Barn Doors");
    if (noDoors) noDoors.addEventListener("click", busy(noDoors, () => send({ reset: "barndoors" }, `${plural(withDoors.length, "fixture")}: barn doors removed.`, withDoors), said));
    barnBlock = el("details", { class: "how", open: withDoors.length > 0 }, el("summary", {}, withDoors.length ? `Barn Doors (${withDoors.length === still.length ? "set" : `${withDoors.length} set`})` : "Barn Doors"),
      el("div", { class: "grid4" }, leafBoxes.map(([key, box], index) => field(`${LEAVES[index][1]} (%)`, box))),
      el("div", { class: "grid2" }, field("Rotation (°)", barnTurn)),
      el("div", { class: "fields tight" }, applyDoors, noDoors),
      el("p", { class: "help" }, "How far each leaf comes into the beam: 0% open, 50% to its centre. The MVR does not carry barn doors; they are kept with this show. " +
        "A fixture whose own channels move framing shutters keeps those instead."));
  }
  const loose = live.length && live.every((row) => row.notes.includes("unplaced"));
  return el("div", {},
    el("div", { class: "card-head" }, el("div", {}, el("h3", {}, title), many ? el("div", { class: "sub" }, "Empty fields leave each fixture unchanged.") : null),
      el("button", { class: "subtle small", onclick: () => { kept.ticked.clear(); loadShows(); } }, "Clear")),
    el("div", { class: "card-body" },
      !live.length ? el("p", { class: "muted" }, many ? "These fixtures are removed from the show. Restore them to edit them." : "This fixture is removed from the show. Restore it to edit it.") : [
        el("h4", {}, "Identity"),
        el("div", { class: "grid2" }, field("Name", name), field(many ? "IDs Starting At" : "Fixture ID", id)),
        many ? field("Number Names From", numbered) : null,
        el("h4", {}, "DMX"),
        el("div", { class: "grid2" }, field("Universe", universe), field(many ? "Start Address" : "Address", address)),
        mode ? field("Mode", mode) : null,
        el("h4", {}, inUnits(many ? "Position of First (m)" : "Position (m)")),
        el("div", { class: "grid3" }, at.map((box, index) => field(["X", "Y", "Z"][index], box))),
        many ? [el("h4", {}, inUnits("Spacing (m)")), el("div", { class: "grid3" }, step.map((box, index) => field(["X", "Y", "Z"][index], box)))] : null,
        el("h4", {}, inUnits("Move By (m)")),
        el("div", { class: "grid3" }, by.map((box, index) => field(["X", "Y", "Z"][index], box))),
        el("h4", {}, "Rotation (°)"),
        el("div", { class: "grid3" }, turn.map((box, index) => field(["X", "Y", "Z"][index], box))),
        still.length ? [el("h4", {}, inUnits("Aim At (m)")),
          el("div", { class: "grid3" }, aimAt.map((box, index) => field(["X", "Y", "Z"][index], box))),
          el("div", { class: "fields tight" }, aimPieces, aimButton, aimKeep),
          el("p", { class: "help" }, `Rotates ${still.length === 1 ? "the fixture" : `each of the ${still.length} fixtures`} where it hangs so that its beam points at this spot. ` +
            "0, 0, 0 is the rig's origin, usually centre stage on the floor." + (still.length < live.length ? ` ${plural(live.length - still.length, "moving head")} ${live.length - still.length === 1 ? "is" : "are"} left as ${live.length - still.length === 1 ? "it is" : "they are"}: the console aims them.` : ""))] : null,
        pan || tilt ? [el("h4", {}, "Pan and Tilt"), el("div", { class: "grid2" }, pan ? field("Pan", pan) : null, tilt ? field("Tilt", tilt) : null),
          el("p", { class: "help" }, "For a fixture hung the other way round. If a whole fixture type moves the wrong way, correct it under Fixture Types.")] : null,
        pixelBlock,
        barnBlock,
        loose ? el("p", { class: "help" }, many ? "These fixtures have no position yet. Give the first its X, Y and Z and a spacing (0.5 in X for a row half a metre apart); they appear once applied."
          : "This fixture has no position yet. Give it X, Y and Z; it appears once applied.") : null,
        hang],
      said,
      el("div", { class: "button-row" }, live.length ? apply : null, live.length ? spin : null, reset, changeType, revertType, restore, out)));
}

// Replacing the fixture type of selected fixtures with one from the library, for those fixtures alone.
async function changeTypeDialog(detail, live, what, send) {
  let types = [];
  try { types = await libraryTypes(); } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); return; }
  dialog("Change Fixture Type", (close) => {
    if (!types.length) return [el("p", { class: "muted" }, "Your fixture library is empty. Download fixture types under Fixture Library, or drop GDTF files on this window."), [el("button", { onclick: close }, "Close")]];
    const said = el("div");
    const type = el("select", { "aria-label": "Fixture type", class: "wide" }, types.map((row) => el("option", { value: row.file }, typeName(row.file))));
    const mode = el("select", { "aria-label": "Mode", class: "wide" });
    const fillModes = () => {
      const chosen = types.find((row) => row.file === type.value);
      mode.replaceChildren(el("option", { value: "" }, "Same channel count as now"),
        ...(chosen ? chosen.modes : []).map((entry) => el("option", { value: entry.name }, `${entry.name} (${plural(entry.footprint, "slot")})`)));
    };
    type.addEventListener("change", fillModes);
    fillModes();
    const apply = el("button", { class: "primary" }, "Change Type");
    apply.addEventListener("click", busy(apply, async () => {
      await send(Object.assign({ type: type.value }, mode.value ? { mode: mode.value } : {}), `${what}: fixture type changed to ${typeName(type.value)}.`);
      close();
    }, said));
    return [[el("p", { class: "muted" }, `Replaces the fixture type of ${what} only. The MVR is not modified, and an MVR export carries the new type. To replace a type for every fixture that uses it, use Fixture Types. The patch is kept; re-patch if the new mode has another channel count.`),
      el("div", { class: "stack" }, el("label", { class: "field" }, el("span", {}, "Fixture Type"), type), el("label", { class: "field" }, el("span", {}, "Mode"), mode)), said],
      [el("button", { onclick: close }, "Cancel"), apply]];
  });
}

// Adding fixtures of a library type to a show. They are placed in a row in front of the stage.
async function addFixturesDialog(detail) {
  let types = [];
  try { types = await libraryTypes(); } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); return; }
  dialog("Add Fixtures", (close) => {
    if (!types.length) return [el("p", { class: "muted" }, "Your fixture library is empty. Download fixture types under Fixture Library, or drop GDTF files on this window."), [el("button", { onclick: close }, "Close")]];
    const said = el("div");
    const type = el("select", { "aria-label": "Fixture type", class: "wide" }, types.map((row) => el("option", { value: row.file }, typeName(row.file))));
    const mode = el("select", { "aria-label": "Mode", class: "wide" });
    const fillModes = () => {
      const chosen = types.find((row) => row.file === type.value);
      mode.replaceChildren(...chosen.modes.map((entry) => el("option", { value: entry.name }, `${entry.name} (${plural(entry.footprint, "slot")})`)));
    };
    type.addEventListener("change", fillModes);
    fillModes();
    const number = (label, value, min, max) => el("input", { type: "number", "aria-label": label, value: String(value), min: String(min), max: String(max) });
    const count = number("Quantity", 1, 1, 512);
    const universe = number("Universe", 0, 0, 32767);
    const address = number("Start address", 1, 1, 512);
    const firstId = number("First fixture ID", 0, 0, 999999);
    const add = el("button", { class: "primary" }, icon("plus"), "Add Fixtures");
    add.addEventListener("click", busy(add, async () => {
      const answer = await api("/api/show/add", { json: { name: detail.name, fixture: type.value, mode: mode.value, count: Number(count.value),
        universe: Number(universe.value), address: Number(address.value), first_id: Number(firstId.value) } });
      close();
      pageNotice().replaceChildren(notice(`${plural(answer.added.length, "fixture")} added. They stand in a row in front of the stage: position them on the Stage tab or in the inspector.`, "ok"));
      loadShows();
    }, said));
    const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
    return [[
      el("div", { class: "stack" }, field("Fixture Type", type), el("div", { class: "grid2" }, field("Mode", mode), field("Quantity", count)),
        el("div", { class: "grid3" }, field("Universe", universe), field("Start Address", address), field("First Fixture ID", firstId))),
      el("p", { class: "help" }, "Universe 0 leaves them unpatched; ID 0 leaves them unnumbered. Each fixture is patched after the previous one, moving to the next universe when one is full."),
      said], [el("button", { onclick: close }, "Cancel"), add]];
  });
}

// ------------------------------------------------------------------------------- fixture types

// A show's fixture types. A console does not always say what its fixtures can do: grandMA3 sends
// every type of its own library as a placeholder. Each can be replaced with a real fixture file,
// from the library or from GDTF Share, matched to the modes in use by their channel count.
function typesPanel(name) {
  const panel = el("div", {}, el("p", { class: "muted" }, "Loading fixture types…"));
  const said = el("div");
  // Kept outside the panel: a change draws the page again, and this panel with it.
  const kept = typesKept[name] || (typesKept[name] = { found: {}, notes: {}, open: {} });
  kept.open = kept.open || {};    // types the MVR describes whose replacing was asked for
  const found = kept.found;    // what GDTF Share has for a type, once searched
  const notes = kept.notes;    // what there is to say under a type: what was done, or why it could not be
  let asking = null;           // the download that waits for a GDTF Share sign-in: { spec, row }
  const slots = (count) => plural(count, "slot");
  const fixtureName = (row) => [row.manufacturer, row.name || row.fixture].filter(Boolean).join(" ");
  const draw = (answer) => {
    // `spec` is the type the action is about: what comes of it is said under that type, where the click was.
    const act = async (path, body, done, spec) => {
      try {
        const next = await api(path, { json: { name, ...body } });
        const text = done ? done(next) : "";
        if (spec) notes[spec] = text ? notice(text, "ok") : null;
        said.replaceChildren(!spec && text ? notice(text, "ok") : "");
        draw(next);
        loadShows();
        return true;
      } catch (error) {
        if (spec) { notes[spec] = notice(error.message, "error"); draw(answer); }
        else said.replaceChildren(notice(error.message, "error"));
        return false;
      }
    };
    // Downloads a fixture from GDTF Share and makes it the type's replacement; GDTF Share wants a sign-in for that.
    const fetchFor = async (entry, row) => {
      try {
        const next = await api("/api/types/share", { json: { name, type: entry.spec, rid: row.rid } });
        asking = null;
        notes[entry.spec] = notice(`${fixtureName(row)} was downloaded and now replaces ${typeName(entry.name)}.`, "ok");
        draw(next);
        loadShows();
      } catch (error) {
        if (error.code === "login_required") {
          asking = { spec: entry.spec, row };
          notes[entry.spec] = null;
        } else {
          asking = null;
          notes[entry.spec] = notice(error.message, "error");
        }
        draw(answer);
      }
    };
    const signIn = (entry) => {
      const user = el("input", { type: "text", autocomplete: "username", placeholder: "User name", "aria-label": "GDTF Share user name" });
      const password = el("input", { type: "password", autocomplete: "current-password", placeholder: "Password", "aria-label": "GDTF Share password" });
      const remember = el("input", { type: "checkbox" });
      const wrong = el("div");
      const submit = el("button", { class: "primary", type: "submit" }, "Sign In and Download");
      const form = el("form", { class: "fields" }, user, password, el("label", { class: "check small-text" }, remember, `Stay signed in on ${thisComputer()}`), submit,
        el("button", { class: "subtle", type: "button", onclick: () => { asking = null; draw(answer); } }, "Cancel"));
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        submit.disabled = true;
        try {
          state.share = await api("/api/share/login", { json: { user: user.value, password: password.value, remember: remember.checked } });
          password.value = "";
          await fetchFor(entry, asking.row);
        } catch (error) {
          password.value = "";
          wrong.replaceChildren(notice(error.message, "error"));
          submit.disabled = false;
        }
      });
      return el("div", { class: "section-block" }, el("div", { class: "small-text muted" }, `Sign in to GDTF Share to download ${fixtureName(asking.row)}. Accounts are free at gdtf-share.com.`), form, wrong);
    };
    const todo = answer.types.filter((entry) => entry.bare && entry.standin_state !== "ok");
    const matchable = todo.filter((entry) => entry.library.some((row) => row.fits && row.score >= 0.75));
    const block = (entry) => {
      const head = el("div", { class: "entry-head" }, el("span", { class: "name", title: entry.spec }, typeName(entry.name)));
      const lines = [head];
      if (!entry.fixtures) {
        head.append(el("span", { class: "badge" }, "Removed from show"), el("span", { class: "grow" }),
          el("button", { class: "small", onclick: () => act("/api/types/remove", { type: entry.spec, restore: true }, (next) => `${typeName(entry.name)}: ${plural(next.count, "fixture")} restored.`, entry.spec) }, "Restore"));
        lines.push(el("div", { class: "sub" }, `${plural(entry.removed, "fixture")}, excluded from the visualizer, the plot and the patch.`));
        if (notes[entry.spec]) lines.push(notes[entry.spec]);
        return el("div", { class: "entry" }, lines);
      }
      const ok = entry.standin && entry.standin_state === "ok";
      head.append(entry.bare && !ok ? el("span", { class: "badge warn" }, "Placeholder") : ok ? el("span", { class: "badge good" }, "Replaced")
        : entry.standin ? el("span", { class: "badge bad" }, "Replacement missing") : el("span", { class: "badge", title: entry.added_only ? "Of fixtures added here; its file is in your fixture library" : "As the MVR packs it" }, entry.added_only ? "From Library" : "From MVR"));
      const inUse = entry.modes.map((mode) => `${mode.name} (${slots(mode.slots)}${entry.modes.length > 1 ? `, ${plural(mode.fixtures, "fixture")}` : ""})`).join(", ");
      lines.push(el("div", { class: "sub" }, `${plural(entry.fixtures, "fixture")} · ${entry.modes.length > 1 ? "modes" : "mode"} ${inUse}`,
        entry.removed ? [` · ${entry.removed} removed (`, el("button", { class: "link", onclick: () => act("/api/types/remove", { type: entry.spec, restore: true }, (next) => `${typeName(entry.name)}: ${plural(next.count, "fixture")} restored.`, entry.spec) }, "restore"), ")"] : null));
      if (ok) {
        const map = entry.modes.map((mode) => mode.standin ? `${mode.name} → ${mode.standin}` : `${mode.name} → no matching mode`).join("; ");
        lines.push(el("div", { class: "sub" }, el("span", { class: "good", title: bare(entry.standin) }, `Uses ${typeName(entry.standin)}. `), `Modes: ${map}. `,
          el("button", { class: "link", onclick: () => act("/api/types/clear", { type: entry.spec }, () => `${typeName(entry.name)} uses the MVR's fixture type again.`, entry.spec) }, "Revert to MVR type")));
        // The one thing a placeholder says is where its dimmer is: a replacement that has it elsewhere is in another order.
        const astray = entry.modes.filter((mode) => mode.dimmer === false).map((mode) => mode.name);
        if (astray.length) lines.push(notice(`The replacement's dimmer is not on the console's dimmer channel (${astray.join(", ")}), so its channel order differs from the console's and the result will be wrong. Try another revision or another file.`, "error"));
        else if (entry.modes.some((mode) => mode.dimmer === true)) lines.push(el("div", { class: "sub faint" }, "Dimmer channel matches the console's."));
      } else {
        if (entry.standin) lines.push(notice(`The replacement ${typeName(entry.standin)} is no longer in your fixture library.`, "error"));
        const worst = entry.modes.reduce((most, mode) => mode.silent > most.silent ? mode : most, entry.modes[0] || { silent: 0, channels: 0 });
        if (entry.bare) lines.push(el("div", { class: "sub" }, `The MVR describes ${worst.channels - worst.silent} of ${plural(worst.channels, "channel")}${worst.silent < worst.channels ? ", so these fixtures only dim" : ", so DMX has no effect on them"}.`));
      }
      // What to replace it with: offered while it still needs one, and when asked for.
      const replacing = (entry.bare && !ok) || (entry.standin && !ok) || kept.open[entry.spec];
      if (replacing) {
        const fits = (row) => row.fits ? "matches" : `no ${entry.needs.map(slots).join(" or ")} mode`;
        const candidates = [];
        // From the library: what is called alike.
        for (const row of entry.library.filter((row) => row.file !== entry.standin || !ok)) {
          candidates.push(el("div", { class: "candidate" }, el("div", { class: "name" }, fixtureName(row), el("small", {}, `Fixture library · ${fits(row)}`)),
            el("button", { class: "small", disabled: !row.fits, onclick: () => act("/api/types/set", { type: entry.spec, file: row.file }, () => `${fixtureName(row)} now replaces ${typeName(entry.name)}.`, entry.spec) }, "Replace")));
        }
        // From GDTF Share: searched when asked.
        const share = found[entry.spec];
        if (share) {
          // Those that match, and two of the others so that a near miss can be seen for what it is.
          const offered = share.rows.filter((row) => row.fits).concat(share.rows.filter((row) => !row.fits).slice(0, 2));
          for (const row of offered) {
            candidates.push(el("div", { class: "candidate" }, el("div", { class: "name" }, fixtureName(row),
              el("small", {}, `GDTF Share${row.by_manufacturer ? " · manufacturer's file" : ""}${row.revision ? ` · ${row.revision}` : ""} · ${fits(row)}${row.have ? " · in your library" : ""}`)),
              el("button", { class: "small", disabled: !row.fits, onclick: (event) => {
                const button = event.currentTarget;
                button.disabled = true;
                button.textContent = row.have ? "Replacing…" : "Downloading…";
                fetchFor(entry, row);
              } }, row.have ? "Replace" : "Download and Replace")));
          }
          if (!share.rows.length) lines.push(el("div", { class: "sub" }, "Nothing of that name on GDTF Share. Search the Fixture Library under another name, or get a GDTF file from the manufacturer and drop it on this window."));
        }
        if (candidates.length) lines.push(el("div", { class: "candidates" }, candidates));
        const other = el("select", { "aria-label": `Replace ${entry.name} with a file from your library` },
          el("option", { value: "" }, "Choose from library…"), answer.files.map((row) => el("option", { value: row.file }, fixtureName(row) || bare(row.file))));
        other.addEventListener("change", () => { if (other.value) act("/api/types/set", { type: entry.spec, file: other.value }, () => `${bare(other.value)} now replaces ${typeName(entry.name)}.`, entry.spec); });
        lines.push(el("div", { class: "fields tight" },
          el("button", { class: "small", onclick: busy(null, async () => {
            try { found[entry.spec] = await api(`/api/types/find?name=${encodeURIComponent(name)}&type=${encodeURIComponent(entry.spec)}`); notes[entry.spec] = null; }
            catch (error) { notes[entry.spec] = notice(error.code === "login_required" ? "Openviz has no GDTF Share fixture list yet. Sign in once under Fixture Library to download it." : error.message, "error"); }
            draw(answer);
          }) }, icon("search"), share ? "Search GDTF Share Again" : "Search GDTF Share"), other,
          el("button", { class: "small", title: "Describe the fixture from its manual and save it as a GDTF fixture type, when no file exists for it",
            onclick: () => builderDialog({ show: name, type: entry.spec, file: ok && builtHere(entry.standin) ? entry.standin : "", done: (next) => {
              notes[entry.spec] = notice(`${typeName(next.file)} is saved in your fixture library and replaces the console's placeholder.`, "ok");
              draw(next.types);
              loadShows();
            } }) }, icon("edit"), ok && builtHere(entry.standin) ? "Edit in Fixture Builder" : "Build Fixture Type")));
      }
      // Which way its pan and tilt run, and from where: for every fixture of the type.
      const moves = [];
      if (entry.has_pan || entry.has_tilt || entry.invert_pan || entry.invert_tilt || entry.pan_offset || entry.tilt_offset) {
        const send = (change, done) => act("/api/types/moves", Object.assign({ type: entry.spec, invert_pan: entry.invert_pan, invert_tilt: entry.invert_tilt,
          pan_offset: entry.pan_offset, tilt_offset: entry.tilt_offset }, change), () => done, entry.spec);
        const invert = (key, axis) => {
          const box = el("input", { type: "checkbox", checked: entry[key] });
          box.addEventListener("change", () => send({ [key]: box.checked }, `${typeName(entry.name)}: ${axis} ${box.checked ? "inverted" : "normal"}.`));
          return el("label", { class: "check small-text" }, box, `Invert ${axis}`);
        };
        const offset = (key, axis) => {
          const box = el("input", { type: "text", class: "narrow", value: degrees(entry[key]), "aria-label": `${axis} offset, degrees`, autocomplete: "off" });
          box.addEventListener("change", () => {
            const value = Number(box.value.trim().replace(",", "."));
            if (!box.value.trim() || !Number.isFinite(value) || value < -360 || value > 360) { notes[entry.spec] = notice("An offset is a number of degrees from −360 to 360.", "error"); draw(answer); return; }
            send({ [key]: value }, `${typeName(entry.name)}: ${axis} offset ${degrees(value)}°.`);
          });
          return el("label", { class: "check small-text" }, `${axis[0].toUpperCase()}${axis.slice(1)} offset`, box, "°");
        };
        moves.push(entry.has_pan || entry.invert_pan ? invert("invert_pan", "pan") : null, entry.has_tilt || entry.invert_tilt ? invert("invert_tilt", "tilt") : null,
          entry.has_pan || entry.pan_offset ? offset("pan_offset", "pan") : null, entry.has_tilt || entry.tilt_offset ? offset("tilt_offset", "tilt") : null);
      }
      // How its dimmer level becomes light: as the file has it, or bent as a dimmer rack would.
      const CURVES = [["linear", "Linear"], ["square", "Square Law"], ["inverse-square", "Inverse Square"], ["s-curve", "S-Curve"]];
      const curveBox = el("select", { class: "small", "aria-label": `${typeName(entry.name)}: dimmer curve`,
        title: "How the dimmer level becomes light. Linear is as the fixture file has it; Square Law is how many dimmer racks drive incandescent lamps (half the level, a quarter of the light)." },
        CURVES.map(([value, label]) => el("option", { value, selected: (entry.dimmer_curve || "linear") === value }, label)));
      curveBox.addEventListener("change", () => act("/api/types/curve", { type: entry.spec, curve: curveBox.value },
        () => `${typeName(entry.name)}: dimmer curve ${CURVES.find(([value]) => value === curveBox.value)[1]}.`, entry.spec));
      moves.push(el("label", { class: "check small-text" }, "Dimmer curve", curveBox));
      if (entry.glasses) moves.push(el("button", { class: entry.gobos.length ? "small on-mark" : "small", title: "Puts a picture of your own, such as a client's logo, in a slot of its gobo wheels",
        onclick: () => gobosDialog(name, entry, (next) => { entry.gobos = next; draw(answer); refreshShowTop(name); }) }, entry.gobos.length ? `Custom Gobos (${entry.gobos.length})…` : "Custom Gobos…"));
      // What the show takes its beams for, where the file says nothing or says it wrong: an empty field is as the file has it.
      const beam = [];
      const setBeams = (beams, done) => act("/api/types/beams", { type: entry.spec, beams }, () => `${typeName(entry.name)}: ${done}.`, entry.spec);
      const refuse = (text) => { notes[entry.spec] = notice(text, "error"); draw(answer); };
      const numberIn = (box) => box.value.trim() ? Number(box.value.trim().replace(/[\s,](?=\d{3}(\D|$))/g, "").replace(",", ".")) : 0;
      if (entry.file_lumens || entry.lumens) {
        const box = el("input", { type: "text", class: "narrow", inputmode: "numeric", value: entry.lumens ? Math.round(entry.lumens).toLocaleString("en-US") : "",
          placeholder: Math.round(entry.file_lumens).toLocaleString("en-US"), "aria-label": `${typeName(entry.name)}: light output, lumens`, autocomplete: "off" });
        box.addEventListener("change", () => {
          const value = numberIn(box);
          if (!(value === 0 || (value >= 1 && value <= 10e6))) { refuse("Light output is a number of lumens, as the fixture's data sheet gives it."); return; }
          setBeams({ lumens: value }, value ? `light output ${Math.round(value).toLocaleString("en-US")} lm` : "light output as in its file");
        });
        const shared = entry.stated_lumens > entry.file_lumens * 1.01;
        beam.push(el("label", { class: "check small-text", title: shared
          ? `Its file gives each of its cells the light of all of them together, ${Math.round(entry.stated_lumens).toLocaleString("en-US")} lm in all. Openviz shares that out.`
          : "What the whole fixture gives with everything full. Empty: as its file has it. Files sometimes state far too much or too little: the maker's data sheet has the figure." }, "Light output", box, "lm"));
      }
      if (entry.has_zoom || entry.zoom_from) {
        const end = (key, label) => el("input", { type: "text", class: "narrow", inputmode: "decimal", value: entry[key] ? degrees(entry[key]) : "", placeholder: entry[`file_${key}`] ? degrees(entry[`file_${key}`]) : "None",
          "aria-label": `${typeName(entry.name)}: ${label}, degrees`, autocomplete: "off" });
        const from = end("zoom_from", "zoom at DMX 0"), to = end("zoom_to", "zoom at DMX 255");
        const send = () => {
          const ends = [numberIn(from), numberIn(to)];
          if (ends.some((value) => !(value === 0 || (value >= 0.5 && value <= 170)))) { refuse("Zoom angles are between 0.5° and 170°."); return; }
          if ((ends[0] === 0) !== (ends[1] === 0)) { if (entry.zoom_from) refuse("A zoom range has an angle at each end."); return; }    // one end typed, the other still to come
          setBeams({ zoom_from: ends[0], zoom_to: ends[1] }, ends[0] ? `zoom ${degrees(ends[0])}° to ${degrees(ends[1])}°` : "zoom as in its file");
        };
        from.addEventListener("change", send);
        to.addEventListener("change", send);
        beam.push(el("label", { class: "check small-text", title: "The beam angle at the zoom channel's lowest value and at its highest. Empty: as its file has it." }, "Zoom at DMX 0", from, "°"),
          el("label", { class: "check small-text" }, "at 255", to, "°"));
      }
      if (entry.has_frost || entry.frost) {
        const box = el("input", { type: "text", class: "narrow", inputmode: "decimal", value: entry.frost ? degrees(entry.frost) : "", placeholder: "20", "aria-label": `${typeName(entry.name)}: full frost, degrees`, autocomplete: "off" });
        box.addEventListener("change", () => {
          const value = numberIn(box);
          if (!(value === 0 || (value >= 1 && value <= 120))) { refuse("A frost's angle is between 1° and 120°."); return; }
          setBeams({ frost: value }, value ? `full frost spreads by ${degrees(value)}°` : "frost as usual");
        });
        beam.push(el("label", { class: "check small-text", title: "How wide full frost spreads a narrow beam. Fixture files do not say; 20° unless set." }, "Full frost", box, "°"));
      }
      // How its pixels are ordered, as the fixtures' own menus are set: for every fixture of the type that has no setting of its own.
      const order = entry.pixel_rows.length ? pixelOrderControls(entry.pixel_rows, entry.pixel_swaps, { invert: entry.pixel_invert, swap: entry.pixel_swap },
        (next) => act("/api/types/pixels", { type: entry.spec, invert: next.invert, swap: next.swap }, () => `${typeName(entry.name)}: ${pixelOrderSaid(next)}.`, entry.spec)) : null;
      // A type the MVR describes can be replaced too: a console's generic dimmer by a PAR or a profile, say.
      const replaceToo = !replacing && !entry.added_only ? el("button", { class: "small subtle",
        title: ok ? "Choose another file from your library or GDTF Share, or edit it in the Fixture Builder"
          : "Replace this fixture type with one from your library, from GDTF Share or built in the Fixture Builder",
        onclick: () => { kept.open[entry.spec] = true; draw(answer); } }, ok ? "Change Replacement…" : "Replace Type…") : null;
      // What is done to the type as a whole sits at its head; how its fixtures are read, below.
      head.append(...[el("span", { class: "grow" }), replaceToo,
        entry.added_only ? null : el("button", { class: "small subtle", title: `Excludes ${entry.fixtures === 1 ? "this fixture" : `all ${entry.fixtures} fixtures of this type`} from the visualizer, the plot and the patch. The MVR keeps them; Restore brings them back.`,
          onclick: () => act("/api/types/remove", { type: entry.spec }, (next) => `${typeName(entry.name)}: ${plural(next.count, "fixture")} removed from the show.`, entry.spec) },
          "Remove from Show")].filter(Boolean));
      lines.push(el("div", { class: "fields tight" }, moves));
      if (beam.length) lines.push(el("div", { class: "fields tight" }, beam));
      if (order) lines.push(el("div", { class: "fields tight" }, el("span", { class: "small-text muted" }, "Pixel order"), order.flat()));
      // What came of the last click on this type, and the sign-in a download may be waiting for: here, where the click was.
      if (asking && asking.spec === entry.spec) lines.push(signIn(entry));
      if (notes[entry.spec]) lines.push(notes[entry.spec]);
      return el("div", { class: "entry" }, lines);
    };
    const gone = answer.types.filter((entry) => !entry.fixtures);
    const plain = answer.types.filter((entry) => entry.fixtures && !entry.bare && !entry.standin);
    const settled = (entry) => entry.standin && entry.standin_state === "ok" && !entry.modes.some((mode) => mode.dimmer === false);
    const replaced = answer.types.filter((entry) => entry.fixtures && !plain.includes(entry) && settled(entry));
    const rest = answer.types.filter((entry) => entry.fixtures && !plain.includes(entry) && !settled(entry));
    const card = (title, sub, entries, open) => !entries.length ? null : el("div", { class: "card" },
      el("div", { class: "card-head" }, el("div", {}, el("h3", {}, title), sub ? el("div", { class: "sub" }, sub) : null)), entries.map(block));
    put(panel,
      el("div", { class: "toolbar" }, el("p", { class: "muted grow" }, todo.length
        ? "Console placeholders carry only a channel count and a dimmer. Replace each with the manufacturer's GDTF to get colour, gobos, pan and tilt; modes are matched by channel count. The MVR is not modified."
        : replaced.length ? "Every placeholder in this show has been replaced with a real fixture type." : !answer.types.length ? "This show has no fixtures yet: add them on the Stage or in the Patch tab." : answer.types.every((entry) => entry.added_only) ? "Every fixture type in this show comes from your fixture library." : "Every fixture type in this show is described in full."),
        matchable.length ? el("button", { class: "primary", onclick: () => act("/api/types/all", {}, (next) =>
          `Replaced from your library: ${next.done.map((entry) => typeName(entry.type)).join(", ")}.${next.left.length ? ` Still placeholders: ${next.left.map(typeName).join(", ")}.` : ""}`) },
          `Auto-Match from Library (${matchable.length})`) : null),
      said,
      el("div", { class: "stack" },
        card("Needs Attention", "Placeholders, and replacements that are missing or do not match", rest),
        card("Replaced", "Read from a file in your fixture library", replaced),
        card(answer.types.some((entry) => entry.added_only) ? "Described in Full" : "Described by the MVR", "", plain),
        card("Removed from Show", "", gone)),
      el("p", { class: "help" }, "A file matches when it has a mode with the same channel count as each mode in use; check the channel order on first use. " +
        "Manufacturers' files and console profiles sometimes disagree on which side of a moving head is the front: if a type points backwards, invert tilt; if it then pans the wrong way, invert pan too; if it is a fixed angle off, set an offset. " +
        "Light output, zoom and frost show what the fixture file says; enter the maker's figures where it is wrong. " +
        "Pixel order is set as on the fixtures' own menus (on a Color STRIKE M, Pixel Invert and LED Array Swap): here for every fixture of a type, or for single fixtures in the Patch tab; what the console sets on a fixture's control channel is followed as well. " +
        "A show that is open in the visualizer picks up every change immediately."));
  };
  gather(api(`/api/show/types?name=${encodeURIComponent(name)}`)).then(draw).catch((error) => put(panel, notice(error.message, "error")));
  return panel;
}

// ----------------------------------------------------------------------------- pixel order

// How a fixture made of rows of pixels orders them, as its own menu can be set: rows that run end
// to end the other way, and the rows of one kind trading places. `rows` are [{ name, cells }] as the
// core names them ("Plate 1", or the kind alone where it has one row), `swaps` the kinds whose rows
// can trade places, `order` { invert, swap } as it stands; `mixed` (several fixtures) the names on
// which they differ. A kind of one or two rows offers each row; one of more rows offers them all at
// once, as a panel's menu flips the whole picture. `change(next)` gets the order wanted. The
// controls come kind by kind, a list for each.
function pixelOrderControls(rows, swaps, order, change, mixed = { invert: [], swap: [] }) {
  const has = (list, name) => list.some((item) => item.toLowerCase() === name.toLowerCase());
  const kinds = [];
  for (const row of rows) {
    const kind = row.name.replace(/ \d+$/, "");
    let entry = kinds.find((other) => other.kind === kind);
    if (!entry) kinds.push(entry = { kind, rows: [] });
    entry.rows.push(row);
  }
  const box = (checked, indeterminate, label, title, flip) => {
    const input = el("input", { type: "checkbox", checked });
    input.indeterminate = indeterminate;
    input.addEventListener("change", () => flip(input.checked));
    return el("label", { class: "check small-text", title }, input, label);
  };
  const next = (invert, swap) => change({ invert, swap });
  const groups = [];
  for (const { kind, rows: own } of kinds) {
    const controls = [];
    groups.push(controls);
    const cells = (row) => `${row.cells} ${row.cells === 1 ? "cell" : "cells"}`;
    if (own.length <= 2) {
      for (const row of own) {
        controls.push(box(has(order.invert, row.name), has(mixed.invert, row.name), `Invert ${row.name}`,
          `${row.name} (${cells(row)}) runs end to end the other way, as the fixture's Pixel Invert setting does`,
          (on) => next(on ? order.invert.filter((name) => !has([row.name], name)).concat(row.name) : order.invert.filter((name) => !has([row.name], name)), order.swap)));
      }
    } else {
      const inverted = own.filter((row) => has(order.invert, row.name)).length;
      controls.push(box(inverted === own.length, (inverted > 0 && inverted < own.length) || own.some((row) => has(mixed.invert, row.name)), `Invert ${kind} rows`,
        `Every ${kind} row (${own.length} of ${cells(own[0])}) runs end to end the other way: the picture flips left to right`,
        (on) => next(order.invert.filter((name) => !own.some((row) => has([row.name], name))).concat(on ? own.map((row) => row.name) : []), order.swap)));
    }
    if (has(swaps, kind)) {
      controls.push(box(has(order.swap, kind), has(mixed.swap, kind), own.length === 2 ? `Swap ${own[0].name} and ${own[1].name.replace(/^.* /, "")}` : `Reverse ${kind} row order`,
        own.length === 2 ? "The two rows trade places, as the fixture's LED Array Swap setting does" : "The rows trade places, first with last: the picture flips top to bottom",
        (on) => next(order.invert, on ? order.swap.filter((name) => !has([kind], name)).concat(kind) : order.swap.filter((name) => !has([kind], name)))));
    }
  }
  return groups;
}

// "Plate 1 inverted, Plate rows swapped", or how it is without a setting.
function pixelOrderSaid(order) {
  const said = order.invert.map((row) => `${row} inverted`).concat(order.swap.map((kind) => `${kind} rows swapped`));
  return said.length ? said.join(", ") : "pixels in the order the console addresses them";
}

// ----------------------------------------------------------------------------- fixture builder

// A file made by the Fixture Builder is named as GDTF Share names files, with Openviz as its revision.
const builtHere = (file) => /@Openviz\.gdtf$/i.test(file || "");

// The Fixture Builder: a fixture type described as its manual describes it, for a fixture that has
// no GDTF file anywhere. Openviz writes the file into the fixture library. Opened for a show's
// placeholder, it starts from the placeholder's modes and replaces the type when saved.
// `from`: { file } to edit one it made, { show, type } for a placeholder, `done(answer)` once saved.
// `again`: the dialog opened anew on a changed description (a template chosen), with what it had.
// A show laser for the fixture library: patched and hung like any fixture, and driven from the console.
function laserDialog(done) {
  dialog("Add a Show Laser", (close) => {
    const said = el("div");
    const watts = el("input", { type: "text", class: "narrow", value: "10", inputmode: "decimal", autofocus: true, "aria-label": "Power, watts" });
    const scan = el("input", { type: "text", class: "narrow", value: "60", inputmode: "decimal", "aria-label": "Scan angle, degrees" });
    const number = (box) => Number(box.value.trim().replace(",", "."));
    const add = el("button", { class: "primary" }, "Add to Library");
    add.addEventListener("click", busy(add, async () => {
      done(await api("/api/builder/laser", { json: { watts: number(watts), scan: number(scan) } }));
      close();
    }, said));
    const rows = [["1", "Dimmer"], ["2", "Shutter and strobe"], ["3", "Pattern: beam, fan, sheet, circle, square, triangle, star, cross, wave, spiral, grid, rain (21 values each)"], ["4", "Rotation: angle, then turning (192 is still)"],
      ["5", "Size"], ["6, 7", "Width, height"], ["8, 9", "X, Y (128 is the centre)"], ["10", "Number of beams (0 draws the pattern through)"], ["11", "Speed of waves and rain"], ["12, 13, 14", "Red, green, blue"],
      ["15", "Colour effect: as mixed, rainbow, running rainbow"], ["16", "How much of the pattern is drawn"]];
    return [[
      el("p", { class: "muted" }, "A laser with built-in patterns, driven by 16 DMX channels. Add it to a show under Patch, Add Fixtures; its MVR export or the file in your fixture library brings it to the console."),
      el("div", { class: "fields" }, el("label", { class: "field" }, el("span", {}, "Power (W)"), watts), el("label", { class: "field" }, el("span", {}, "Scan Angle (°)"), scan)),
      el("details", { class: "how" }, el("summary", {}, "DMX channels"), el("table", {}, el("tbody", {}, rows.map(([slot, what]) => el("tr", {}, el("td", { class: "num" }, slot), el("td", {}, what)))))),
      said], [el("button", { onclick: close }, "Cancel"), add]];
  });
}

async function builderDialog(from, again) {
  const query = from.file ? `file=${encodeURIComponent(from.file)}` : from.show ? `name=${encodeURIComponent(from.show)}&type=${encodeURIComponent(from.type)}` : "";
  let start = again;
  if (!start) {
    try { start = await api(`/api/builder${query ? `?${query}` : ""}`); }
    catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); return; }
  }
  const catalogue = start.catalogue;
  const spec = JSON.parse(JSON.stringify(start.spec));
  spec.ranges = spec.ranges || {};
  spec.pixels = spec.pixels || 16;
  spec.pixel_rows = spec.pixel_rows || 1;
  const allPixels = () => (Math.round(Number(spec.pixels)) || 16) * (Math.round(Number(spec.pixel_rows)) || 1);
  // What the console's placeholder takes in each mode: a replacement must take as many.
  // How many DMX channels a mode takes: one a row, and a bar's pixels as many as they have.
  const pixelSlots = (mode) => (mode.pixels || allPixels()) * (catalogue.pixels.find((entry) => entry.key === (mode.pixel || "rgb")) || { channels: 3 }).channels;
  const slotsOf = (mode) => mode.channels.reduce((sum, key) => sum + (key === "pixels" ? pixelSlots(mode) : 1), 0);
  const consoleLengths = again ? again.console : from.show && !start.file ? Object.fromEntries(spec.modes.map((mode) => [mode.name, slotsOf(mode)])) : {};
  const labels = {};
  for (const group of catalogue.groups) for (const entry of group.functions) labels[entry.key] = entry.label;
  const field = (text, control, help) => el("label", { class: "field" }, el("span", {}, text), control, help ? el("span", { class: "help" }, help) : null);
  const textBox = (key, label) => {
    const box = el("input", { type: "text", value: spec[key] || "", "aria-label": label, autocomplete: "off", spellcheck: "false" });
    box.addEventListener("input", () => { spec[key] = box.value; });
    return field(label, box);
  };
  // Numbers as the page shows them: `scale` turns the description's unit into the one shown (metres to millimetres).
  const numberBox = (key, label, scale = 1) => {
    const box = el("input", { type: "number", step: "any", value: String(Math.round(spec[key] * scale * 100) / 100), "aria-label": label });
    box.addEventListener("input", () => { spec[key] = box.value.trim() === "" ? NaN : Number(box.value) / scale; });
    return field(label, box);
  };
  const choiceBox = (key, label, options, then) => {
    const box = el("select", { "aria-label": label }, options.map(([value, words]) => el("option", { value: String(value), selected: String(spec[key]) === String(value) }, words)));
    box.addEventListener("change", () => { spec[key] = typeof options[0][0] === "number" ? Number(box.value) : box.value; if (then) then(); });
    return field(label, box);
  };

  dialog(start.file ? `Edit ${typeName(start.file)}` : "Build Fixture Type", (close) => {
    const said = el("div", { class: "grow" });
    const movement = el("div", { class: "stack" }, el("h4", {}, "Movement"),
      el("div", { class: "grid2" }, numberBox("pan_range", "Pan Range (°)"), numberBox("tilt_range", "Tilt Range (°)")));
    const bar = el("div", { class: "stack" }, el("div", { class: "grid2" }, numberBox("pixels", "Pixels Across"), numberBox("pixel_rows", "Rows of Pixels")),
      el("p", { class: "help" }, "One row for a bar. A panel's pixels count row by row from the top left, as the audience sees it when it is tilted toward them."));
    let allOf = allPixels();    // modes that drive every pixel go on doing so
    bar.addEventListener("change", () => {
      const now = allPixels();
      for (const mode of spec.modes) if (mode.channels.includes("pixels") && mode.pixels === allOf) mode.pixels = now;
      allOf = now;
      drawModes();
    });
    const showKind = () => {
      movement.hidden = spec.kind === "static"; bar.hidden = spec.kind !== "bar";
      movement.querySelector("[aria-label^='Pan Range']").closest("label").hidden = spec.kind === "bar";
    };
    showKind();

    // The colour wheel: slot 1 is open; each colour after it is a slot.
    const colours = el("div", { class: "builder-list" });
    const drawColours = () => put(colours, spec.colors.map((colour, index) => {
      const pick = el("input", { type: "color", value: colour.hex, "aria-label": `Colour of slot ${index + 2}` });
      pick.addEventListener("input", () => { colour.hex = pick.value; });
      const named = el("input", { type: "text", value: colour.name, "aria-label": `Name of slot ${index + 2}`, autocomplete: "off" });
      named.addEventListener("input", () => { colour.name = named.value; });
      named.addEventListener("change", () => drawModes());
      return el("div", { class: "builder-row" }, el("span", { class: "slot" }, String(index + 2)), pick, named,
        el("button", { class: "subtle icon-only small", "aria-label": `Remove ${colour.name}`, title: "Remove", onclick: () => {
          spec.colors.splice(index, 1);
          // Ranges name slots: those after it move up by one, its own become the open one.
          for (const entry of spec.ranges.color_wheel || []) if (entry.slot === index + 2) entry.slot = 1; else if (entry.slot > index + 2) entry.slot -= 1;
          drawColours(); drawModes();
        } }, icon("close")));
    }), el("div", { class: "button-row tight" },
      el("button", { class: "small", disabled: spec.colors.length >= 30, onclick: () => { spec.colors.push({ name: "Colour", hex: "#ffffff" }); drawColours(); drawModes(); } }, icon("plus"), "Add Colour"),
      spec.colors.length ? null : el("span", { class: "small-text faint" }, "No colour wheel.")));
    drawColours();

    // What each stretch of a channel's values does, as the manual lists it: shown below the channel it is asked for.
    let opened = "";
    const rangesOf = (key) => {
      const block = el("div", { class: "builder-ranges" }, el("span", { class: "small-text faint" }, "Loading…"));
      const trouble = el("div");
      const slots = () => key === "color_wheel" ? ["Open", ...spec.colors.map((colour) => colour.name)] : ["Open", ...catalogue.patterns.slice(0, spec.gobos)];
      const kinds = catalogue.ranges[key];
      const draw = (entries, unread = []) => {
        const keep = () => { spec.ranges[key] = entries; };
        const lines = entries.map((entry, index) => {
          const from = el("input", { type: "number", min: "0", max: "255", step: "1", value: String(entry.from), "aria-label": `Range ${index + 1} from` });
          from.addEventListener("change", () => { entry.from = from.value.trim() === "" ? NaN : Number(from.value); entries.sort((a, b) => a.from - b.from); keep(); draw(entries, unread); });
          const does = el("select", { "aria-label": `Range ${index + 1} does` }, kinds.map((kind) => el("option", { value: kind.key, selected: kind.key === entry.does }, kind.label)));
          does.addEventListener("change", () => {
            entry.does = does.value;
            if (kinds.find((kind) => kind.key === entry.does).slot) entry.slot = entry.slot || 1; else delete entry.slot;
            keep(); draw(entries, unread.filter((line) => line[0] !== entry.from));
          });
          const slot = !kinds.find((kind) => kind.key === entry.does).slot ? null : el("select", { "aria-label": `Range ${index + 1} slot` },
            slots().map((name, at) => el("option", { value: String(at + 1), selected: at + 1 === entry.slot }, `${at + 1} ${name}`)));
          if (slot) slot.addEventListener("change", () => { entry.slot = Number(slot.value); keep(); });
          const missed = unread.find((line) => line[0] === entry.from);
          const to = index + 1 < entries.length ? entries[index + 1].from - 1 : 255;
          return el("div", { class: "builder-row" }, from, el("span", { class: "to" }, `– ${to}`), does, slot,
            missed ? el("span", { class: "badge warn", title: missed[1] || "The table says nothing here" }, "Check") : null,
            el("button", { class: "subtle icon-only small", title: "Remove Range", "aria-label": `Remove range ${index + 1}`, disabled: entries.length === 1, onclick: () => { entries.splice(index, 1); if (index === 0) entries[0].from = 0; keep(); draw(entries, unread); } }, icon("close")));
        });
        const pasted = el("textarea", { rows: "6", spellcheck: "false", "aria-label": "Table from the manual", placeholder: "0–9  Open\n10–19  Red\n20–29  Blue\n128–255  Rotation, slow to fast" });
        const read = el("button", { class: "small primary" }, "Read Table");
        const paste = el("div", { class: "stack", hidden: true }, pasted,
          el("div", { class: "button-row tight" }, read, el("span", { class: "small-text faint" }, `Copy this channel's lines out of the manual.${key === "color_wheel" ? " The colours it names become the wheel, in its order." : key === "gobo" ? " The gobos it names become the wheel." : ""}`)));
        read.addEventListener("click", busy(read, async () => {
          const answer = await api("/api/builder/ranges", { json: { key, text: pasted.value, colors: spec.colors, gobos: spec.gobos } });
          spec.ranges[key] = answer.ranges;
          if (key === "color_wheel") { spec.colors.splice(0, spec.colors.length, ...answer.colors); drawColours(); }
          if (key === "gobo") { spec.gobos = answer.gobos; gobos.querySelector("select").value = String(answer.gobos); }
          draw(answer.ranges, answer.unread);
          if (answer.unread.length) trouble.replaceChildren(notice(`Read ${plural(answer.ranges.length, "range")}. Check ${answer.unread.map((line) => `${line[0]} "${line[1]}"`).join(", ")}: ${key === "color_wheel" ? "choose what it does, or its colour in the wheel" : "choose what it does"}.`, "info"));
          marks();
        }, trouble));
        const more = el("button", { class: "small", onclick: () => { paste.hidden = !paste.hidden; if (!paste.hidden) pasted.focus(); } }, "Paste From Manual…");
        trouble.replaceChildren();
        put(block, lines, el("div", { class: "button-row tight" }, more,
          el("button", { class: "small", disabled: entries.length >= 128 || entries[entries.length - 1].from >= 255, onclick: () => {
            entries.push({ from: Math.min(255, entries[entries.length - 1].from + 10), does: "nothing" }); keep(); draw(entries, unread); marks(); } }, icon("plus"), "Add Range"),
          spec.ranges[key] ? el("button", { class: "small subtle", title: "The usual ranges for this kind of channel, in place of these", onclick: async () => { delete spec.ranges[key]; await usual(); marks(); } }, "Reset to Usual") : null),
          paste, trouble);
      };
      const usual = async () => {
        try { draw((await api("/api/builder/ranges", { json: { key, colors: spec.colors, gobos: spec.gobos } })).ranges); }
        catch (error) { block.replaceChildren(notice(error.message, "error")); }
      };
      if (spec.ranges[key]) draw(spec.ranges[key]); else usual();
      return block;
    };
    // Which channels have ranges of their own is said on their buttons.
    const marks = () => { for (const button of modes.querySelectorAll("button[data-ranges]")) button.classList.toggle("set", !!spec.ranges[button.dataset.ranges]); };

    // The DMX modes, one at a time, each a list of channels in DMX order.
    let current = 0;
    const modes = el("div", { class: "stack" });
    const functionBox = (key, label) => el("select", { "aria-label": label }, catalogue.groups.map((group) =>
      el("optgroup", { label: group.name }, group.functions.map((entry) => el("option", { value: entry.key, selected: entry.key === key }, entry.label)))));
    const drawModes = () => {
      const mode = spec.modes[current];
      const named = el("input", { type: "text", value: mode.name, "aria-label": "Mode name", autocomplete: "off" });
      named.addEventListener("input", () => { mode.name = named.value; });
      named.addEventListener("change", drawModes);
      const move = (from, to) => { const [key] = mode.channels.splice(from, 1); mode.channels.splice(to, 0, key); delete mode.pairs; drawModes(); };
      // The placeholder's 16-bit pairs, as a hint while the channels are not yet set.
      const pairs = mode.pairs || [];
      const pairNote = (slot) => {
        if (!pairs.length) return null;
        const pair = pairs.find((entry) => entry.includes(slot));
        return el("span", { class: "pair" }, pair ? el("span", { class: "badge", title: "The console's placeholder joins these two channels: a 16-bit channel and its Fine channel" },
          slot === pair[0] ? `16-bit with ${pair[1]}` : `Fine of ${pair[0]}`) : null);
      };
      let next = 1;    // the DMX channel the next row begins at
      const rows = mode.channels.map((key, index) => {
        const slot = next;
        next += key === "pixels" ? pixelSlots(mode) : 1;
        const box = functionBox(key, `Channel ${slot}`);
        box.addEventListener("change", () => {
          mode.channels[index] = box.value;
          if (box.value === "pixels") Object.assign(mode, { pixels: mode.pixels || allPixels(), pixel: mode.pixel || "rgb" });
          drawModes();
        });
        const many = key !== "pixels" ? null : el("input", { type: "number", min: "1", max: "170", step: "1", value: String(mode.pixels), "aria-label": "Number of pixels", title: "How many pixels this mode drives" });
        if (many) many.addEventListener("change", () => { mode.pixels = Math.max(1, Math.round(Number(many.value)) || 1); drawModes(); });
        const each = key !== "pixels" ? null : el("select", { "aria-label": "Channels of each pixel" }, catalogue.pixels.map((entry) => el("option", { value: entry.key, selected: entry.key === mode.pixel }, `× ${entry.label}`)));
        if (each) each.addEventListener("change", () => { mode.pixel = each.value; drawModes(); });
        const ranged = catalogue.ranges[key];
        const line = el("div", { class: "builder-row" }, el("span", { class: key === "pixels" ? "slot wide" : "slot" }, key === "pixels" ? `${slot}–${next - 1}` : String(slot)), box, many, each, pairNote(slot),
          ranged ? el("button", { class: spec.ranges[key] ? "small subtle set" : "small subtle", "data-ranges": key, "aria-expanded": String(opened === key),
            title: `What each range of ${labels[key]}'s values does, as the manual lists it`, onclick: () => { opened = opened === key ? "" : key; drawModes(); } }, "Ranges") : null,
          el("button", { class: "subtle icon-only small", title: "Move Up", "aria-label": `Move channel ${index + 1} up`, disabled: index === 0, onclick: () => move(index, index - 1) }, icon("up")),
          el("button", { class: "subtle icon-only small", title: "Move Down", "aria-label": `Move channel ${index + 1} down`, disabled: index === mode.channels.length - 1, onclick: () => move(index, index + 1) }, icon("down")),
          el("button", { class: "subtle icon-only small", title: "Insert Channel Below", "aria-label": `Insert a channel after ${index + 1}`, disabled: mode.channels.length >= 512,
            onclick: () => { mode.channels.splice(index + 1, 0, "unused"); delete mode.pairs; drawModes(); } }, icon("plus")),
          el("button", { class: "subtle icon-only small", title: "Remove Channel", "aria-label": `Remove channel ${index + 1}`, disabled: mode.channels.length === 1,
            onclick: () => { mode.channels.splice(index, 1); delete mode.pairs; drawModes(); } }, icon("close")));
        return ranged && opened === key ? [line, rangesOf(key)] : line;
      });
      const wanted = consoleLengths[mode.name];
      const layouts = [["beam", "Beam Moving Head"], ["spot", "Spot Moving Head"], ["wash", "Wash Moving Head"], ["par", "LED Par"], ["bar", "LED Bar"]];
      put(modes,
        el("div", { class: "toolbar" }, el("div", { class: "seg" }, spec.modes.map((entry, index) =>
          el("button", { class: index === current ? "on" : "", onclick: () => { current = index; drawModes(); } }, `${entry.name || "Mode"} · ${slotsOf(entry)}`))),
          el("span", { class: "grow" }),
          menuButton([icon("more")], [
            { label: "Add Mode", icon: "plus", disabled: spec.modes.length >= 12, run: () => {
              spec.modes.push({ ...mode, name: `Mode ${spec.modes.length + 1}`, channels: [...mode.channels], pairs: undefined }); current = spec.modes.length - 1; drawModes(); } },
            { label: "Remove This Mode", icon: "trash", danger: true, disabled: spec.modes.length === 1, run: () => { spec.modes.splice(current, 1); current = 0; drawModes(); } },
            "-",
            ...layouts.map(([key, words]) => ({ label: `Channels of a Typical ${words}`, hint: `${catalogue.layouts[key].length} channels, replacing these`,
              run: () => { mode.channels = [...catalogue.layouts[key]]; if (key === "bar") Object.assign(mode, { pixels: allPixels(), pixel: "rgb" }); delete mode.pairs; drawModes(); } })),
          ], { class: "small subtle icon-only", title: "Mode actions" })),
        field("Mode Name", named),
        wanted && wanted !== slotsOf(mode) ? notice(`The console uses ${plural(wanted, "channel")} in this mode and this has ${slotsOf(mode)}. ` +
          "A fixture type can only replace a placeholder whose channel count it matches.", "error") : null,
        el("div", { class: "builder-list" }, rows),
        el("div", { class: "button-row tight" }, el("button", { class: "small", disabled: mode.channels.length >= 512, onclick: () => { mode.channels.push("unused"); drawModes(); } }, icon("plus"), "Add Channel"),
          el("span", { class: "small-text faint" }, "16-bit channels are a channel and its Fine channel, as the manual lists them. Ranges says which values bring which colour, gobo or strobe; it holds for every mode.")));
    };
    drawModes();

    const gobos = choiceBox("gobos", "Gobos", [[0, "None"], ...catalogue.patterns.map((pattern, index) => [index + 1, String(index + 1)])], () => drawModes());
    // A template's typical figures over what is here; the dialog opens again with them.
    const fromConsole = Object.keys(consoleLengths).length > 0;
    const template = el("select", { "aria-label": "Start from a template", class: "wide" }, el("option", { value: "" }, "Choose…"),
      catalogue.templates.map((entry) => el("option", { value: entry.key }, entry.label)));
    template.addEventListener("change", busy(template, async () => {
      if (!template.value) return;
      const answer = await api("/api/builder/template", { json: { template: template.value, spec, keep_modes: fromConsole } });
      close();
      builderDialog(from, { catalogue, spec: answer.spec, file: start.file, console: consoleLengths, templated: true });
    }, said));
    const save = el("button", { class: "primary" }, icon("check"), from.show ? "Save and Replace" : "Save to Library");
    save.addEventListener("click", busy(save, async () => {
      const answer = await api("/api/builder/build", { json: Object.assign({ spec }, from.show ? { name: from.show, type: from.type } : {}) });
      close();
      if (from.done) from.done(answer);
    }, said));
    return [[el("div", { class: "builder" },
      el("div", { class: "fields tight" }, el("label", { class: "field grow" }, el("span", {}, "Start From a Template"), template),
        el("p", { class: "help grow" }, fromConsole ? "Fills in the beam, size, colours, gobos and prism with typical figures for the kind; the console's modes stay. Correct the figures from the manual."
          : "Fills in everything with typical figures for the kind, channels included. Correct them from the manual.")),
      again && again.templated ? notice("Template applied. Check the figures against the fixture's manual.", "info") : null,
      from.show && !start.file && !again ? notice("Set up from the console's placeholder: its modes with their channel counts, and its dimmer channel. " +
        "Fill in the rest from the fixture's manual: what each channel does, the beam, colours, gobos and prism.", "info") : null,
      el("div", { class: "builder-columns" },
        el("div", { class: "stack" },
          el("h4", {}, "Fixture"),
          el("div", { class: "grid2" }, textBox("manufacturer", "Manufacturer"), textBox("name", "Name")),
          choiceBox("kind", "Kind", [["moving", "Moving head"], ["static", "Static fixture"], ["bar", "LED bar or panel"]], showKind),
          bar,
          el("h4", {}, "Beam"),
          el("div", { class: "grid3" }, choiceBox("lamp", "Light Source", [["LED", "LED"], ["Discharge", "Discharge lamp"], ["Tungsten", "Tungsten"]]),
            choiceBox("beam_type", "Beam Type", [["Beam", "Beam"], ["Spot", "Spot"], ["Wash", "Wash"]]), numberBox("lumens", "Output (lm)")),
          el("div", { class: "grid3" }, numberBox("beam_angle", "Beam Angle (°)"), numberBox("field_angle", "Field Angle (°)"), numberBox("color_temperature", "White (K)")),
          el("div", { class: "grid2" }, numberBox("zoom_min", "Zoom, Narrowest (°)"), numberBox("zoom_max", "Zoom, Widest (°)")),
          el("p", { class: "help" }, "Leave the zoom at 0 for a fixture without zoom. The beam angle is where the light falls to half; the field angle, to a tenth."),
          movement,
          el("h4", {}, "Size and Power"),
          el("div", { class: "grid3" }, numberBox("width", "Width (mm)", 1000), numberBox("depth", "Depth (mm)", 1000), numberBox("height", "Height (mm)", 1000)),
          el("div", { class: "grid2" }, numberBox("weight", "Weight (kg)"), numberBox("power", "Power (W)")),
          el("h4", {}, "Colour Wheel"),
          el("p", { class: "help" }, "Slot 1 is open. Add the wheel's colours in order."),
          colours,
          el("h4", {}, "Gobos and Prism"),
          el("div", { class: "grid2" }, gobos, choiceBox("prism_facets", "Prism", [[0, "None"], [3, "3-facet"], [4, "4-facet"], [5, "5-facet"], [6, "6-facet"], [8, "8-facet"]])),
          el("p", { class: "help" }, `Openviz draws simple gobo patterns in wheel order: ${catalogue.patterns.join(", ")}.`)),
        el("div", { class: "stack" }, el("h4", {}, "DMX Modes"), modes)))],
      [said, el("button", { onclick: close }, "Cancel"), save]];
  }, { wide: true });
}

// --------------------------------------------------------------------------------- set pieces

// A show's set pieces: a rig from a console often has no stage at all. Decks, drapes, trusses,
// boxes, figures and 3D models are added here; they take light and stop beams like the MVR's own
// scenery, and a show that is open shows every change at once.
function piecesPanel(name) {
  const panel = el("div", {}, el("p", { class: "muted" }, "Loading set pieces…"));
  const said = el("div");
  // A colour as the picker has it (sRGB, #rrggbb) and as the stage has it (linear, 0 to 1).
  const toHex = (colour) => "#" + colour.map((part) => {
    const lit = part <= 0.0031308 ? part * 12.92 : 1.055 * Math.pow(part, 1 / 2.4) - 0.055;
    return Math.round(Math.max(0, Math.min(1, lit)) * 255).toString(16).padStart(2, "0");
  }).join("");
  const fromHex = (hex) => [1, 3, 5].map((at) => {
    const lit = parseInt(hex.slice(at, at + 2), 16) / 255;
    return Math.round((lit <= 0.04045 ? lit / 12.92 : Math.pow((lit + 0.055) / 1.055, 2.4)) * 10000) / 10000;
  });
  const title = (text) => text.replace(/\b\w/g, (letter) => letter.toUpperCase()).replace(/ (On|A|Of) /g, (word) => word.toLowerCase()).replace(" A ", " a ");
  // Which of its measures a kind has, and what each is called.
  const MEASURES = {
    deck: [["width", "Width"], ["depth", "Depth"], ["height", "Height"]],
    drape: [["width", "Width"], ["height", "Height"]],
    truss: [["width", "Length"], ["depth", "Profile"]],
    box: [["width", "Width"], ["depth", "Depth"], ["height", "Height"]],
    person: [["height", "Height"]],
    circle: [["width", "Diameter"], ["depth", "Profile"]],
    corner: [["width", "Arm Length"], ["depth", "Profile"]],
    triangle: [["width", "Length"], ["depth", "Profile"]],
    pipe: [["width", "Length"], ["depth", "Diameter"]],
    boom: [["height", "Height"], ["width", "Base"]],
    crowd: [["width", "Width"], ["depth", "Depth"], ["height", "Height"]],
    stairs: [["width", "Width"], ["depth", "Run"], ["height", "Height"]],
    rail: [["width", "Length"], ["depth", "Pipe Diameter"], ["height", "Height"]],
    mirror: [["width", "Width"], ["height", "Height"]],
    ball: [["width", "Diameter"]],
    model: [],
  };
  const UNITS = [["", "As in file"], ["mm", "Millimetres"], ["cm", "Centimetres"], ["m", "Metres"], ["in", "Inches"], ["ft", "Feet"]];
  const UPS = [["", "As in file"], ["y", "Y up"], ["z", "Z up"]];
  const draw = (answer) => {
    const act = async (path, body) => {
      try { draw(await api(path, { json: { name, ...body } })); said.replaceChildren(); loadShows(); }
      catch (error) { said.replaceChildren(notice(error.message, "error")); }
    };
    const line = (piece) => {
      // A field that is changed is saved by itself, and the list is left as it is: whoever tabs on to the next field stays in it.
      const send = async (changes, box) => {
        try { await api("/api/piece/set", { json: { name, id: piece.id, changes } }); Object.assign(piece, changes); said.replaceChildren(); }
        catch (error) { said.replaceChildren(notice(error.message, "error")); if (box) box.focus(); }
      };
      const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
      const length = (key, label) => {
        const box = el("input", { type: "text", class: "narrow", value: metres(piece[key]), "aria-label": `${piece.name}: ${label}`, autocomplete: "off" });
        box.addEventListener("change", () => {
          try { send({ [key]: lengthIn(box, label.replace(/ \(.*\)/, "")) }, box); } catch (error) { said.replaceChildren(notice(error.message, "error")); }
        });
        return field(label, box);
      };
      const named = el("input", { type: "text", class: "mid", value: piece.name, "aria-label": "Name", autocomplete: "off" });
      named.addEventListener("change", () => send({ name: named.value.trim() }, named));
      const number = (key, label, unit) => {
        const box = el("input", { type: "text", class: "narrow", value: degrees(piece[key] || 0), "aria-label": `${piece.name}: ${label.toLowerCase()}, ${unit}`, autocomplete: "off" });
        box.addEventListener("change", () => {
          const value = Number(box.value.trim().replace(",", "."));
          if (!box.value.trim() || !Number.isFinite(value)) { said.replaceChildren(notice(`${label} is a number of ${unit}.`, "error")); return; }
          send({ [key]: value }, box);
        });
        return box;
      };
      const turns = [["rx", "X"], ["ry", "Y"], ["turn", "Z"]].map(([key, axis]) => field(`Rotation ${axis} (°)`, number(key, `Rotation ${axis}`, "degrees")));
      // A mirror leans back; a mirror ball turns.
      const moves = piece.kind === "mirror" ? field("Tilt (°)", number("tilt", "Tilt", "degrees")) : piece.kind === "ball" ? field("Speed (rpm)", number("spin", "Speed", "turns a minute")) : null;
      const colour = el("input", { type: "color", value: toHex(piece.colour), "aria-label": `${piece.name}: colour` });
      colour.addEventListener("change", () => send({ colour: fromHex(colour.value) }));
      const kind = answer.kinds.find((entry) => entry.kind === piece.kind);
      const trousers = el("input", { type: "color", value: toHex(piece.lower || [0.012, 0.014, 0.022]), "aria-label": `${piece.name}: trousers` });
      trousers.addEventListener("change", () => send({ lower: fromHex(trousers.value) }));
      const choose = (key, options, label) => {
        const box = el("select", { "aria-label": `${piece.name}: ${label}` }, options.map(([value, text]) => el("option", { value: String(value), selected: (piece[key] ?? options[0][0]) === value }, text)));
        box.addEventListener("change", () => send({ [key]: options[box.selectedIndex][0] }, box));
        return field(label, box);
      };
      // Somebody in clothes, or a plain figure that only gives the stage its scale.
      const figures = el("select", { "aria-label": `${piece.name}: figure` }, [0, 1, 2, 3, 4, 5, 6].map((value) => el("option", { value: String(value), selected: (piece.skin || 0) === value }, value ? `Clothed, Skin Tone ${value}` : "Plain Figure"))), figure = field("Figure", figures);
      figures.addEventListener("change", async () => { await send({ skin: Number(figures.value) }, figures); draw(await api(`/api/show/pieces?name=${encodeURIComponent(name)}`)); });
      // A drape, box or deck can carry a picture on its side toward the house.
      const picture = !["drape", "box", "deck"].includes(piece.kind) ? null : field("Picture", el("span", { class: "badges" },
        el("button", { title: piece.picture || "", onclick: busy(null, async () => {
          const chosen = await api("/api/screen/choose", { json: { kind: "picture" } });
          if (chosen.path) { await send({ picture: chosen.path }); draw(await api(`/api/show/pieces?name=${encodeURIComponent(name)}`)); }
        }, said) }, piece.picture ? piece.picture.split(/[\\/]/).pop() : "Browse…"),
        piece.picture ? el("button", { class: "subtle icon-only", "aria-label": "Remove the picture", onclick: async () => { await send({ picture: "" }); draw(await api(`/api/show/pieces?name=${encodeURIComponent(name)}`)); } }, icon("close")) : null));
      // A tracker of a tracking system (PosiStageNet) it follows while a show is watched: a performer, a moving set piece.
      const tracker = el("input", { type: "text", class: "narrow", value: piece.tracker ? String(piece.tracker) : "", placeholder: "None",
        "aria-label": `${piece.name}: PosiStageNet tracker`, autocomplete: "off", inputmode: "numeric" });
      tracker.addEventListener("change", async () => {
        const text = tracker.value.trim();
        const value = Number(text);
        if (text && !(Number.isInteger(value) && value >= 1 && value <= 65535)) { said.replaceChildren(notice("A tracker is a number from 1 to 65535, or empty for none.", "error")); return; }
        await send({ tracker: text ? value : null }, tracker);
        draw(await api(`/api/show/pieces?name=${encodeURIComponent(name)}`));
      });
      const height = el("input", { type: "checkbox", checked: !!piece.follow_height, "aria-label": `${piece.name}: follow the tracker's height` });
      height.addEventListener("change", () => send({ follow_height: height.checked }));
      const walks = !["person", "box", "deck", "model"].includes(piece.kind) || piece.tracker ? null : field("Path", el("span", { class: "badges" },
        el("button", { title: "Drawn on the Stage", onclick: () => go("show", { show: name, tab: "stage" }) }, piece.walk ? `${plural(piece.walk.points.length, "point")}…` : "Draw on Stage…"),
        piece.walk ? el("button", { class: "subtle icon-only", "aria-label": `${piece.name}: remove the path`, onclick: async () => { await send({ walk: null }); draw(await api(`/api/show/pieces?name=${encodeURIComponent(name)}`)); } }, icon("close")) : null));
      const follows = [walks, field("Follows Tracker", tracker),
        piece.tracker ? el("label", { class: "check", title: "Off: the piece stays at its own Z and follows the tracker across the floor" }, height, "Follow Height") : null];
      const model = piece.kind !== "model" ? [] : [
        choose("file", [...new Set([piece.file, ...answer.models])].map((file) => [file, file]), "File"),
        choose("units", UNITS, "Units"), choose("up", UPS, "Up Axis")];
      return el("div", { class: "entry" },
        el("div", { class: "entry-head" }, el("span", { class: "badge" }, kind ? title(kind.label) : piece.kind), el("span", { class: "grow" }),
          el("button", { class: "small", title: "Adds a copy beside it", onclick: () => act("/api/piece/remove", { id: piece.id, copy: true }) }, "Duplicate"),
          el("button", { class: "small subtle danger", onclick: () => act("/api/piece/remove", { id: piece.id }) }, icon("trash"), "Remove")),
        el("div", { class: "fields" }, field("Name", named), model, (MEASURES[piece.kind] || [["width", "Width"], ["depth", "Depth"], ["height", "Height"]]).map(([key, label]) => length(key, inUnits(`${label} (m)`))),
          length("x", inUnits("X (m)")), length("y", inUnits("Y (m)")), length("z", inUnits("Z (m)")), turns, moves,
          piece.kind === "person" && piece.skin ? choose("pose", answer.poses.map((one) => [one.pose, one.label]), "Pose") : null,
          piece.kind === "person" ? figure : null,
          piece.kind === "model" ? null : field(piece.kind === "person" && piece.skin ? "Top" : "Colour", colour), piece.kind === "person" && piece.skin ? field("Trousers", trousers) : null, piece.kind === "model" || piece.kind === "mirror" || piece.kind === "ball" ? null : choose("finish", FINISHES, "Finish"),
          piece.kind === "drape" && !piece.picture ? choose("fullness", FULLNESS.some(([value]) => value === piece.fullness) ? FULLNESS : [...FULLNESS, [piece.fullness, `${Math.round(piece.fullness * 100)}%`]], "Folds") : null,
          piece.kind === "deck" ? choose("legs", UNDER, "Underneath") : null, picture, follows),
        piece.trouble ? notice(piece.trouble, "error") : null);
    };
    const addModel = async () => {
      try {
        const chosen = await api("/api/model/choose", { json: {} });
        if (!chosen.name) return;
        if (chosen.warnings && chosen.warnings.length) said.replaceChildren(notice(chosen.warnings.join(" "), ""));
        await act("/api/piece/add", { kind: "model", changes: { file: chosen.name } });
      } catch (error) { said.replaceChildren(notice(error.message, "error")); }
    };
    const adds = menuButton([icon("plus"), "Add Set Piece"], [
      ...["", ...new Set(answer.kinds.map((kind) => kind.group).filter(Boolean))].flatMap((group, k) => [k ? "-" : null, ...answer.kinds.filter((kind) => kind.kind !== "model" && kind.group === group).map((kind) => ({ label: title(kind.label), run: () => act("/api/piece/add", { kind: kind.kind }) }))]),
      "-",
      ...answer.models.map((file) => ({ label: file, hint: "3D model from your library", run: () => act("/api/piece/add", { kind: "model", changes: { file } }) })),
      { label: "3D Model File…", hint: "GLB, glTF, FBX, OBJ, 3DS or DXF: a venue or set from a 3D or CAD program", run: addModel },
    ], { class: "primary" });
    put(panel,
      el("div", { class: "toolbar" }, el("p", { class: "muted grow" }, answer.pieces.length
        ? "Everything on stage besides the rig. A position is the centre of the piece at floor level."
        : "Rigs from consoles often arrive without a stage. Add decks, drapes, truss, boxes, figures for scale, or a 3D model of the venue."), adds),
      said,
      answer.pieces.length ? el("div", { class: "card" }, answer.pieces.map(line))
        : el("div", { class: "empty" }, el("b", {}, "No set pieces"), "Use Add Set Piece to build the stage."),
      el("details", { class: "how" }, el("summary", {}, "How set pieces are positioned and sized"),
        el("p", {}, el("b", {}, "Axes. "), "X runs toward stage left (house right), Y upstage, Z up. A position is the centre of the piece at floor level."),
        el("p", {}, el("b", {}, "Rigging. "), "Truss and pipes lie along X until rotated, with Z at their underside where fixtures hang. A truss circle lies flat around its centre; a corner's arms run along X and Y; a boom stands on its base."),
        el("p", {}, el("b", {}, "Stage and people. "), "A drape faces the house and can carry a printed picture (a box or deck too, on its front). Stairs climb upstage to their height, about 18 cm a step, so set in front of a deck they lead onto it. A guard rail stands on the deck's height; on the Stage tab, select a deck and add one, and it goes along the deck's upstage edge. A mirror faces the house until rotated, leans back by its tilt (90° lies on the floor facing up, -90° faces down), and throws beams back; a mirror ball throws a small beam from every tile that is lit, and turns at its speed. A crowd fills its width and depth with people about its height, facing upstage."),
        el("p", {}, el("b", {}, "3D models. "), "A model's size comes from its file (GLB and glTF in metres, 3DS in millimetres, OBJ as written, FBX and DXF by the units they state): if it is far too large or lying down, set its units and up axis. " +
          "GLB files carry their colours and textures; an OBJ needs its MTL file and textures beside it, and a text glTF its data files, which 3D Model File… brings along. " +
          "From a DXF, faces, meshes and whatever is drawn with a thickness are taken, a colour per layer; plain outlines are not surfaces. DWG and SketchUp files are closed formats: save a DWG as DXF, and export from SketchUp as glTF, OBJ, FBX or DXF."),
        el("p", {}, el("b", {}, "In the show. "), "Beams land on and are cut by set pieces, which also appear on the light plot and in MVR exports. A piece given a tracker moves with it while a show is watched, as a tracking system sends it over PosiStageNet (Connections); it stands at its own position until the tracker is heard. Without a tracking system, a person can walk a path drawn on the Stage. Cameras can follow either: on screens (Screens, Camera on Stage), in the visualizer's window and in videos.")));
  };
  gather(api(`/api/show/pieces?name=${encodeURIComponent(name)}`)).then(draw).catch((error) => put(panel, notice(error.message, "error")));
  return panel;
}

// ------------------------------------------------------------------------------------ screens

// A show's screens: the video screens its MVR has, and screens added here. Each shows a test
// pattern, a picture, a film, an NDI stream or DMX pixels. What is chosen is kept beside the show,
// and a show that is open takes it up at once.
// The live streams on the network, as last looked for, NDI's and media servers' (over CITP): shared by
// every Screens tab. NDI's are looked for again after a minute; Openviz keeps the media servers' at hand.
const STREAMS = {
  ndi: { label: "NDI stream", placeholder: "COMPUTER (Stream)", fresh: 60000, none: "No NDI streams are being sent on the network right now.",
    look: () => api("/api/ndi").then((answer) => ({ names: answer.sources, off: false })) },
  citp: { label: "media server stream", placeholder: "SERVER (Output)", fresh: 3000, none: "No media server on the network offers a stream over CITP right now.",
    look: () => api("/api/citp").then((answer) => ({ names: answer.streams.map((stream) => stream.name), off: !answer.running, details: answer.streams })) },
};
for (const one of Object.values(STREAMS)) Object.assign(one, { found: null, at: 0, looking: null });
function findStreams(kind, again) {
  const one = STREAMS[kind];
  if (one.looking) return one.looking;
  if (!again && one.found && Date.now() - one.at < one.fresh) return Promise.resolve(one.found);
  one.looking = one.look().then((found) => { one.found = found; one.at = Date.now(); return found; }).finally(() => { one.looking = null; });
  return one.looking;
}
const isStream = (source) => source in STREAMS;
// Looks for the kinds of stream that `contents` show, and has the menus in `fills` filled again.
const lookForStreams = (contents, fills) => {
  for (const kind of Object.keys(STREAMS)) {
    if (contents.some((one) => one.source === kind)) findStreams(kind).then(() => { for (const fill of fills()) fill(); }, () => {});
  }
};

// A camera on the stage itself (IMAG): which of the show's stored views it stands at, and its lens.
function cameraFields(target, label, views, send, performers = []) {
  const [place, whom] = String(target.value || "1@30").split(">"), [number, lens] = place.split("@");
  const stored = views || [1, 2, 3, 4, 5, 6, 7, 8, 9];
  const tell = (changes) => { const now = Object.assign({ number, lens, whom }, changes); send({ value: `${now.number}@${now.lens}${now.whom ? `>${now.whom}` : ""}` }); };
  const view = el("select", { "aria-label": `View the camera for ${label} stands at`, onchange: () => tell({ number: view.value }) },
    [1, 2, 3, 4, 5, 6, 7, 8, 9].map((one) => el("option", { value: String(one), selected: String(one) === number }, stored.includes(one) ? `View ${one}` : `View ${one} (not stored)`)));
  const wide = el("input", { type: "text", class: "narrow", value: lens, "aria-label": `Lens of the camera for ${label}, degrees`, autocomplete: "off", inputmode: "decimal",
    title: "How wide the camera sees: about 10° for a face from the back of the house, 30° for a band, 60° for the whole stage", onchange: () => tell({ lens: wide.value.trim() }) });
  return [el("label", { class: "field" }, el("span", {}, "Stands At"), view),
    !whom || whom.split(":")[1] === "lens" ? el("label", { class: "field" }, el("span", {}, "Lens (°)"), wide) : null,
    followFields(whom || "", `the camera for ${label}`, performers, (value) => tell({ whom: value })),
    stored.includes(Number(number)) ? null : el("span", { class: "small-text faint" }, `While watching the show, fly to where the camera stands and store it as view ${number}.`)];
}

// Whom a camera follows and how ("piece-3:waist:smooth:stay", vizcore/follow.h): nobody, or one of the show's performers.
const SHOTS = [["head", "Face"], ["waist", "Waist Up"], ["full", "Full Body"], ["wide", "Wide"], ["lens", "Fixed Lens"]];
const PACES = [["tight", "Tight"], ["smooth", "Smooth"], ["loose", "Relaxed"]];
const STAYS = [["stay", "Stays and Turns"], ["along", "Travels Along"]];
function followFields(value, label, performers, send, needed = false) {
  const [who, shot, pace, stays] = [...value.split(":"), "", "", ""].slice(0, 4).map((part, index) => part || ["", "waist", "smooth", "stay"][index]);
  const pick = (name, said, options, now, build) => el("label", { class: "field" }, el("span", {}, name), el("select", { "aria-label": `${said} ${label}`, onchange: (event) => send(build(event.target.value)) },
    options.map(([key, text]) => el("option", { value: key, selected: key === now }, text))));
  const all = [...(needed ? (who ? [] : [["", performers.length ? "Choose…" : "Nobody on Stage"]]) : [["", performers.length ? "Nobody" : "Nobody (add a person first)"]]), ...performers.map((one) => [one.id, one.name])];
  if (who && !performers.some((one) => one.id === who)) all.push([who, "Somebody who is gone"]);
  return [pick("Follows", "Whom to follow with", all, who, (chosen) => chosen ? [chosen, shot, pace, stays].join(":") : ""),
    who ? [pick("Shot", "Shot of", SHOTS, shot, (chosen) => [who, chosen, pace, stays].join(":")),
      pick("Operator", "How eagerly to follow with", PACES, pace, (chosen) => [who, shot, chosen, stays].join(":")),
      pick("Camera", "Whether to travel with", STAYS, stays, (chosen) => [who, shot, pace, chosen].join(":"))] : null];
}

// The Stream field of a screen, a section or a projector: a menu of the streams found, the one chosen if it
// is not among them, and a name typed by hand for a stream not sent yet; Refresh looks again. `fills` keeps
// what fills each menu on the panel; `after` is told what a refresh found.
function streamField(target, label, send, fills, said, after) {
  const kind = target.source, one = STREAMS[kind];
  const OTHER = "\u0000other";
  const typed = el("input", { type: "text", class: "mid", hidden: true, value: target.value, placeholder: one.placeholder, "aria-label": `Name of the ${one.label} for ${label}`,
    onchange: (event) => { if (event.target.value.trim()) send({ value: event.target.value.trim() }); } });
  const picker = el("select", { class: "mid", "aria-label": `${one.label[0].toUpperCase()}${one.label.slice(1)} for ${label}`, onchange: () => {
    if (picker.value === OTHER) { picker.value = target.value; typed.hidden = false; typed.focus(); return; }
    if (picker.value && picker.value !== target.value) send({ value: picker.value });
  } });
  const join = el("button", { hidden: true, title: "Media servers are heard over CITP, which is off", onclick: busy(null, async () => {
    await api("/api/citp", { json: { citp: true } });
    await new Promise((resolve) => setTimeout(resolve, 2500));    // servers announce themselves once a second
    const found = await findStreams(kind, true);
    for (const fill of fills()) fill();
    said.replaceChildren(found.names.length ? "" : notice(one.none, "info"));
  }, said) }, "Join CITP");
  const fill = () => {
    const names = one.found ? one.found.names : [];
    const waiting = !one.found || one.looking;
    const off = !!(one.found && one.found.off);
    put(picker,
      target.value ? null : el("option", { value: "", selected: true, disabled: true }, waiting ? "Looking for Streams…" : off ? "CITP Is Off" : names.length ? "Choose a Stream" : "No Streams Found"),
      names.map((name) => el("option", { value: name, selected: name === target.value }, name)),
      target.value && !names.includes(target.value) ? el("option", { value: target.value, selected: true }, waiting ? target.value : off ? `${target.value} (CITP is off)` : `${target.value} (not found)`) : null,
      el("option", { value: OTHER }, "Enter Name…"));
    join.hidden = !off;
  };
  fill();
  fills().push(fill);
  return el("label", { class: "field" }, el("span", {}, "Stream"), el("span", { class: "badges" }, picker, typed, join, el("button", { title: `Look for ${one.label}s on the network again`, onclick: busy(null, async () => {
    const looking = findStreams(kind, true);
    for (const again of fills()) again();
    const found = await looking;
    for (const again of fills()) again();
    said.replaceChildren(found.names.length || found.off ? "" : notice(one.none, "info"));
    if (after) after(found.names);
  }, said) }, "Refresh")));
}

function screensPanel(name) {
  const panel = el("div", {}, el("p", { class: "muted" }, "Loading screens…"));
  const said = el("div");
  let pickers = [];    // the Stream menus on the panel, each filled again when streams have been looked for
  // What the visualizer says about each screen while this show is open: "playing ...", "waiting for ...".
  const word = {};
  const hearVisualizer = (run) => {
    const fresh = {};
    if (run && run.running && run.name === name) {
      for (const line of run.lines || []) {
        const found = /^screen (.+?): (.*)$/.exec(line.text);
        if (found) fresh[found[1]] = { text: found[2], note: line.note };
      }
    }
    for (const screenName of Object.keys({ ...word, ...fresh })) {
      const now = fresh[screenName];
      const node = panel.querySelector(`[data-screen-word="${CSS.escape(screenName)}"]`);
      if (!node) continue;
      node.textContent = now ? `Visualizer: ${now.text}` : "";
      node.className = `small-text ${now && now.note ? "bad" : "faint"}`;
    }
    for (const screenName of Object.keys(word)) delete word[screenName];
    Object.assign(word, fresh);
  };

  // After a change: the page may have been built again meanwhile (the window came back to the front while a
  // dialog was open), and then it is that page's panel that has to show it.
  const redraw = (answer) => { draw(answer); if (!panel.isConnected) loadShows(); };
  const draw = (answer) => {
    pickers = [];
    // A screen shows a live stream: its menu lists the streams on the network, looked for in the background.
    lookForStreams(answer.screens.flatMap((one) => [one, ...one.sections]), () => pickers);
    const change = async (id, changes) => {
      try { redraw(await api("/api/screen/set", { json: { name, id, changes } })); said.replaceChildren(); }
      catch (error) { said.replaceChildren(notice(error.message, "error")); }
    };
    const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
    // The controls for what a screen shows, or one section of a split screen: `target` is the screen or the
    // section, `label` what it is called, `send` takes the changes, and `extent` is its size in millimetres.
    const content = (screen, target, label, send, extent) => {
      // DMX pixels start out a hand's width apart, from universe 1: the numbers are there to be changed.
      const firstPixels = `1.1 ${Math.max(1, Math.min(1024, Math.round(extent[0] / 100)))}x${Math.max(1, Math.min(1024, Math.round(extent[1] / 100)))}`;
      const kinds = [["pattern", "Test Pattern"], ["picture", "Picture"], ["film", "Video File"], ["ndi", "NDI Stream"], ["citp", "Media Server (CITP)"], ["view", "Camera on Stage"], ["pixels", "DMX Pixels"], ["off", "Off"]];
      if (screen.replaces.length) kinds.unshift(["fixtures", "Fixtures (DMX as patched)"]);
      const source = el("select", { "aria-label": `Source for ${label}`, onchange: (event) =>
        send(event.target.value === "pixels" ? { source: "pixels", value: firstPixels } : { source: event.target.value, value: "" }) },
        kinds.map(([key, text]) => el("option", { value: key, selected: key === target.source }, text)));
      const controls = [field("Source", source)];
      if (target.source === "picture" || target.source === "film") {
        const what = target.source;
        const path = el("input", { type: "text", class: "mid", value: target.value, placeholder: "Full path of the file", "aria-label": `File for ${label}`,
          onchange: (event) => send({ value: event.target.value }) });
        controls.push(field("File", el("span", { class: "badges" }, path, el("button", { onclick: busy(null, async () => {
          const chosen = await api("/api/screen/choose", { json: { kind: what } });
          if (chosen.path) await send({ value: chosen.path });
        }, said) }, "Browse…"))));
      } else if (isStream(target.source)) {
        controls.push(streamField(target, label, send, () => pickers, said, target.source !== "ndi" ? null : (streams) => {
          // A stream the show names that is not there, and one that is called nearly the same: every screen showing it, in one go.
          const plain = (text) => text.toLowerCase().replace(/[^a-z0-9]/g, "");
          const named = new Set(answer.screens.flatMap((one) => [one, ...one.sections]).filter((one) => one.source === "ndi" && one.value).map((one) => one.value));
          for (const missing of [...named].filter((value) => !streams.includes(value))) {
            const near = streams.filter((stream) => plain(stream).includes(plain(missing).replace(/^.*?(mix|out)/, "$1")) || plain(stream) === plain(missing));
            said.append(notice(`${missing} is not on the network. `, "info", near.length === 1
              ? el("button", { class: "link", onclick: busy(null, async () => {
                redraw(await api("/api/screen/stream", { json: { name, old: missing, new: near[0] } }));
                said.replaceChildren(notice(`Every screen that showed ${missing} now shows ${near[0]}.`, "ok"));
              }, said) }, `Use ${near[0]} on every screen that shows it`) : "Is its sender on, and on this network?"));
          }
        }));
      } else if (target.source === "pixels" && target.pixels) {
        // An LED strip or a low-resolution wall: its pixels take their levels from DMX, in order, from an address on.
        const map = target.pixels;
        const sendMap = (changes) => {
          const now = { ...map, ...changes };
          send({ value: `${now.universe}.${now.address} ${now.across}x${now.down} ${now.order} ${now.wiring} ${now.start}` });
        };
        const count = (key, what, max) => el("input", { type: "number", class: "narrow", min: "1", max: String(max), step: "1", value: String(map[key]), "aria-label": `${what} of ${label}`,
          onchange: (event) => sendMap({ [key]: Math.round(Number(event.target.value)) }) });
        const pick = (key, what, options) => el("select", { "aria-label": `${what} of ${label}`, onchange: (event) => sendMap({ [key]: event.target.value }) },
          options.map(([value, text]) => el("option", { value, selected: value === map[key] }, text)));
        controls.push(field("Universe", count("universe", "Universe", 32767)), field("Address", count("address", "Address", 512)),
          field("Pixels Across", count("across", "Pixels across", 1024)), field("Pixels Down", count("down", "Pixels down", 1024)),
          field("Colour Order", pick("order", "Colour order", ["RGB", "GRB", "BGR", "RBG", "GBR", "BRG", "RGBW", "GRBW"].map((order) => [order, order]))),
          field("Wiring", pick("wiring", "Wiring", [["rows", "Row by row"], ["snake", "Rows, snake"], ["columns", "Column by column"], ["snake-columns", "Columns, snake"]])),
          field("First Pixel", pick("start", "First pixel", [["top-left", "Top Left"], ["top-right", "Top Right"], ["bottom-left", "Bottom Left"], ["bottom-right", "Bottom Right"]])));
      }
      if (target.source === "view") controls.push(cameraFields(target, label, answer.views, send, answer.performers));
      if (["picture", "film", "ndi", "citp", "view"].includes(target.source)) {
        // Which part of the picture: all of it, a half, a section's share of the screen's picture (so that one
        // picture spreads over the sections), or any other part, drawn on the picture or typed in pixels (Custom).
        const same = (one, other) => one.every((edge, index) => Math.abs(edge - other[index]) < 0.0005);
        const parts = [["whole", "Whole Picture", [0, 0, 1, 1]]];
        if (target.own) parts.unshift(["own", "Section's Share", target.own]);
        parts.push(["left", "Left Half", [0, 0, 0.5, 1]], ["right", "Right Half", [0.5, 0, 1, 1]]);
        const now = target.map ? null : parts.find((entry) => same(entry[2], target.part));    // none: a custom part, or a map's
        // What else shows this picture or stream, to be seen (and snapped to) in the crop window.
        const others = answer.screens.flatMap((one) => one.sections.length
          ? one.sections.map((part, index) => ({ label: `${one.name}, section ${index + 1}`, target: part }))
          : [{ label: one.name, target: one }])
          .filter((one) => one.target !== target && one.target.source === target.source && one.target.value === target.value && target.value)
          .map((one) => ({ label: one.label, part: one.target.part, map: one.target.map }));
        const custom = () => partDialog(name, screen, target, label, extent, send, others);
        const crop = el("select", { "aria-label": `Which part of its picture ${label} shows`, onchange: (event) => {
          const chosen = parts.find((entry) => entry[0] === event.target.value);
          if (!chosen) {
            event.target.value = now ? now[0] : "custom";    // as it is until the dialog's Apply
            custom();
            return;
          }
          send({ part: chosen[0] === "own" || chosen[0] === "whole" ? (target.own ? chosen[0] : chosen[2]) : chosen[2] });
        } }, parts.map((entry) => el("option", { value: entry[0], selected: entry === now }, entry[1])),
          el("option", { value: "custom", selected: !now }, now ? "Custom…" : "Custom"));
        const edit = now ? null : el("button", { class: "small", onclick: custom }, "Edit…");
        controls.push(field("Crop", el("span", { class: "badges" }, crop, edit)));
      }
      if (target.source !== "off" && target.source !== "fixtures") {
        controls.push(field("Brightness (nits)", el("input", { type: "number", class: "narrow", min: "0", max: "10000", step: "50", value: String(Math.round(target.nits)),
          "aria-label": `Brightness of ${label} in nits`, onchange: (event) => send({ nits: Number(event.target.value) }) })));
      }
      const reach = !target.pixels ? null : el("p", { class: "help" },
        `${plural(target.pixels.across * target.pixels.down, "pixel")} from the ${target.pixels.start.replace("-", " ")}, on ${target.pixels.universes === 1 ? `universe ${target.pixels.universe}` :
          `universes ${target.pixels.universe}–${target.pixels.universe + target.pixels.universes - 1}`}. A pixel that does not fit in a universe starts the next, as pixel mappers count.`);
      return [el("div", { class: "fields" }, controls), reach];
    };

    const blocks = answer.screens.map((screen) => {
      const title = screen.name || "Screen";
      const split = screen.sections.length > 0;
      const where = screen.replaces.length ? `over ${plural(screen.replaces.length, "fixture")}${screen.stands_for < screen.replaces.length ? ` (${screen.replaces.length - screen.stands_for} no longer there)` : ""}`
        : screen.added ? "added in Openviz" : `from the MVR${screen.layer ? `, layer ${screen.layer}` : ""}`;
      const head = el("div", { class: "entry-head" }, el("span", { class: "name" }, title), el("span", { class: "muted small-text" }, `${Lengths.say(screen.width / 1000)} × ${Lengths.say(screen.height / 1000)} · ${where}`),
        !screen.added && screen.named ? el("span", { class: "faint small-text" }, `MVR source: ${screen.named}`) : null);
      const block = el("div", { class: "entry" }, head, !split && screen.trouble ? notice(screen.trouble, "error") : null);
      if (!split) {
        block.append(...content(screen, screen, title, (changes) => change(screen.id, changes), [screen.width, screen.height]).filter(Boolean), el("div", { "data-screen-word": title }));
      } else {
        // Split into a grid, each section is a screen of its own in all but its place, as wide and high as its column and row.
        const part = (sizes, count, at) => sizes.length ? sizes[at] / sizes.reduce((sum, size) => sum + size, 0) : 1 / count;
        const sized = (index) => [screen.width * part(screen.widths, screen.columns, index % screen.columns), screen.height * part(screen.heights, screen.rows, Math.floor(index / screen.columns))];
        screen.sections.forEach((section, index) => {
          const label = `${title}, section ${index + 1}`;
          const send = async (changes) => {
            try { redraw(await api("/api/screen/section", { json: { name, id: screen.id, section: index, changes } })); said.replaceChildren(); }
            catch (error) { said.replaceChildren(notice(error.message, "error")); }
          };
          block.append(el("div", { class: "section-block" },
            el("div", { class: "small-text muted" }, `Section ${index + 1} · row ${Math.floor(index / screen.columns) + 1}, column ${index % screen.columns + 1} · ${sized(index).map((side) => Lengths.say(side / 1000)).join(" × ")}`),
            section.trouble ? notice(section.trouble, "error") : null,
            ...content(screen, section, label, send, sized(index)).filter(Boolean),
            el("div", { "data-screen-word": label })));
        });
      }
      // In one piece, or in a grid of sections that each show something of their own.
      const columns = el("input", { type: "number", class: "narrow", min: "1", max: String(answer.max_split), step: "1", value: String(screen.columns || 2), "aria-label": `Sections across ${title}` });
      const rows = el("input", { type: "number", class: "narrow", min: "1", max: String(answer.max_split), step: "1", value: String(screen.rows || 1), "aria-label": `Sections down ${title}` });
      // Columns and rows of unequal size, in proportion: 128, 1152, 128 for a wall with a strip at each side.
      const sizesBox = (label, kept) => el("input", { type: "text", class: "mid", value: kept.join(", "), placeholder: "All alike", "aria-label": `${label} of ${title}`, autocomplete: "off" });
      const widths = sizesBox("Column widths", screen.widths), heights = sizesBox("Row heights", screen.heights);
      const sizesIn = (box) => box.value.split(/[\s,;]+/).filter(Boolean).map((size) => Number(size) || 0);
      for (const [sizes, count] of [[widths, columns], [heights, rows]]) sizes.addEventListener("input", () => { const many = sizesIn(sizes).length; if (many) count.value = String(many); });    // five widths are five columns
      const cut = async (across, down, plain) => {
        try { redraw(await api("/api/screen/split", { json: { name, id: screen.id, columns: across, rows: down, ...(plain ? {} : { widths: sizesIn(widths), heights: sizesIn(heights) }) } })); said.replaceChildren(); }
        catch (error) { said.replaceChildren(notice(error.message, "error")); }
      };
      const splitter = el("div", { class: "fields tight" },
        field("Columns", columns), field("Rows", rows), field("Column Widths", widths), field("Row Heights", heights),
        el("button", { class: "small", onclick: () => cut(Math.round(Number(columns.value)), Math.round(Number(rows.value))) }, split ? "Apply" : "Split"),
        split ? el("button", { class: "small subtle", onclick: () => cut(1, 1, true) }, "Merge Sections") : null);
      // A screen in one piece keeps this out of the way: most screens are never split.
      splitter.append(el("p", { class: "help" }, "Widths and heights are in proportion, in pixels, panels or any measure: 128, 128, 1152, 128, 128 makes five columns with a wide one in the middle."));
      block.append(split ? splitter : el("details", { class: "how" }, el("summary", {}, "Split into Sections"), splitter));
      if (screen.added) {
        const number = (label, key, scale, step) => field(label, el("input", { type: "number", class: "narrow", step: String(step), value: String(+(screen[key] / scale).toFixed(3)), "data-key": key, "data-scale": String(scale) }));
        const named = el("input", { type: "text", class: "mid", value: screen.name, "aria-label": "Name", "data-key": "name" });
        const wall = screen.replaces.length > 0;    // as large as its fixtures and where they hang: only its name is its own
        const span = (label, key) => field(inUnits(label), el("input", { type: "text", class: "narrow", value: metres(screen[key]), "data-length": key, "aria-label": label.replace(" (m)", ""), autocomplete: "off" }));
        const numbers = wall ? [] : [span("Width (m)", "width"), span("Height (m)", "height"), span("X (m)", "x"), span("Y (m)", "y"),
          span("Bottom Edge Z (m)", "z"), number("Rotation (°)", "turn", 1, 5), number("Curve (°)", "curve", 1, 5)];
        const place = el("details", { class: "how" }, el("summary", {}, wall ? "Name" : "Name, Size and Position"),
          el("div", { class: "fields" }, field("Name", named), numbers,
            el("button", { class: "primary", onclick: () => {
              const changes = { name: named.value };
              for (const input of place.querySelectorAll("input[type=number]")) changes[input.dataset.key] = Number(input.value) * Number(input.dataset.scale);
              try { for (const input of place.querySelectorAll("input[data-length]")) if (input.value !== metres(screen[input.dataset.length])) changes[input.dataset.length] = lengthIn(input, input.getAttribute("aria-label")); }
              catch (error) { said.replaceChildren(notice(error.message, "error")); return; }
              change(screen.id, changes);
            } }, "Apply")),
          el("p", { class: "help" }, wall ? "This screen covers the fixtures it replaces. While it shows its own content, those fixtures are hidden in the visualizer; set to Fixtures, or removed, it gives them back."
            : "Measured from the centre of the stage: X toward stage left, Y upstage, Z the bottom edge. At 0° the screen faces the house; positive rotation is counter-clockwise seen from above."),
          el("button", { class: "small subtle danger", onclick: async () => {
            try { redraw(await api("/api/screen/remove", { json: { name, id: screen.id } })); said.replaceChildren(); }
            catch (error) { said.replaceChildren(notice(error.message, "error")); }
          } }, icon("trash"), wall ? "Remove Screen (Show Fixtures)" : "Remove Screen"));
        block.append(place);
      }
      return block;
    });
    // Walls of LED panels among the fixtures, which a screen can take the place of.
    const walls = !answer.walls.length ? null : el("div", { class: "card" },
      el("div", { class: "card-head" }, el("div", {}, el("h3", {}, answer.walls.length === 1 ? "LED Wall Detected" : "LED Walls Detected"),
        el("div", { class: "sub" }, "Fixtures hung edge to edge as one surface. Convert them to a screen to show a picture, video or NDI stream across them, or across some sections while the rest stay DMX-driven."))),
      answer.walls.map((wall) => el("div", { class: "entry" }, el("div", { class: "entry-head" },
        el("span", { class: "name" }, wall.count === 1 ? wall.first : `${wall.first} – ${wall.last}`),
        el("span", { class: "muted small-text" }, `${plural(wall.count, "fixture")} of ${typeName(wall.type)} · ${Lengths.say(wall.width / 1000)} × ${Lengths.say(wall.height / 1000)}`),
        el("span", { class: "grow" }),
        el("button", { class: "small", onclick: busy(null, async () => {
          redraw(await api("/api/screen/wall", { json: { name, fixtures: wall.uuids } }));
          said.replaceChildren();
        }, said) }, "Convert to Screen")))));
    put(panel,
      el("div", { class: "toolbar" }, el("p", { class: "muted grow" }, answer.screens.length
        ? "The content of each screen. A show that is open picks up changes immediately; videos restart, and NDI streams take about ten seconds to appear."
        : "This show has no screens yet. The MVR has no video screen with a shape."),
        el("button", { class: "primary", onclick: async () => {
          try { redraw(await api("/api/screen/add", { json: { name } })); said.replaceChildren(); }
          catch (error) { said.replaceChildren(notice(error.message, "error")); }
        } }, icon("plus"), "Add Screen")),
      said,
      walls,
      blocks.length ? el("div", { class: "card" }, blocks) : null,
      el("p", { class: "help" }, `New screens are ${Lengths.say(4)} wide and stand upstage. Pictures: ${answer.pictures.join(", ").toUpperCase()}. Video: ${answer.films.join(", ").toUpperCase()} in H.264, HEVC or ProRes (HAP and DXV are not supported). Content is stretched to the screen. NDI streams are named as NDI lists them, for example Resolume's output with NDI enabled.`));
  };
  gather(api(`/api/show/screens?name=${encodeURIComponent(name)}`)).then((answer) => { draw(answer); watchRun(panel, hearVisualizer); })
    .catch((error) => put(panel, notice(error.message, "error")));
  return panel;
}

// --------------------------------------------------------------------------------- projectors

// A show's projectors: each throws a test pattern, a picture, a film or an NDI stream onto whatever
// is in front of it, as light. Kept beside the show; a show that is open takes changes up at once.
const ASPECTS = [[16 / 9, "16:9"], [16 / 10, "16:10"], [4 / 3, "4:3"], [17 / 9, "17:9 (DCI)"], [21 / 9, "21:9"], [1, "1:1"]];

const projectorsOpen = new Set();    // which of a projector's sections are open, by show, projector and section: kept over redraws

function projectorsPanel(name) {
  const panel = el("div", {}, el("p", { class: "muted" }, "Loading projectors…"));
  const said = el("div");
  const redraw = (answer) => { draw(answer); if (!panel.isConnected) loadShows(); };
  // A typed number or name is saved when it is left, and the list is not drawn again, so that tabbing on works
  // (as on the Set Pieces tab); what changes which controls there are draws it again.
  const change = async (id, changes, quiet) => {
    try {
      const answer = await api("/api/projector/set", { json: { name, id, changes } });
      said.replaceChildren();
      if (!quiet) redraw(answer);
    } catch (error) { said.replaceChildren(notice(error.message, "error")); }
  };
  const section = (projector, key, summary, open, ...kids) => {
    const mark = `${name}\u0000${projector.id}\u0000${key}`;
    const box = el("details", { class: "how", open: open || projectorsOpen.has(mark) || undefined }, el("summary", {}, summary), ...kids);
    box.addEventListener("toggle", () => { if (box.open) projectorsOpen.add(mark); else projectorsOpen.delete(mark); });
    return box;
  };
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
  const draw = (answer) => {
    const fills = [];    // the Stream menus, each filled again when streams have been looked for
    lookForStreams(answer.projectors, () => fills);
    const line = (projector) => {
      const label = projector.name;
      const send = (changes, quiet) => change(projector.id, changes, quiet);
      // A number typed in the units shown, kept in the units stored.
      const number = (text, key, scale, step, width = "narrow") => {
        const box = el("input", { type: "text", class: width, value: String(+(projector[key] / scale).toFixed(3)), "aria-label": `${label}: ${text}`, autocomplete: "off", inputmode: "decimal" });
        box.addEventListener("change", () => {
          const value = Number(box.value.trim().replace(",", "."));
          if (!box.value.trim() || !Number.isFinite(value)) { said.replaceChildren(notice(`${text} is a number.`, "error")); return; }
          send({ [key]: Math.round(value * scale * 10000) / 10000 }, true);
        });
        return field(text, box);
      };
      const named = el("input", { type: "text", class: "mid", value: projector.name, "aria-label": "Name", autocomplete: "off" });
      named.addEventListener("change", () => send({ name: named.value.trim() }, true));

      // What it throws.
      const kinds = [["pattern", "Test Pattern"], ["picture", "Picture"], ["film", "Video File"], ["ndi", "NDI Stream"], ["citp", "Media Server (CITP)"], ["view", "Camera on Stage"], ["off", "Off"]];
      const source = el("select", { "aria-label": `Source for ${label}`, onchange: (event) => send({ source: event.target.value, value: "" }) },
        kinds.map(([key, text]) => el("option", { value: key, selected: key === projector.source }, text)));
      const content = [field("Source", source)];
      if (projector.source === "picture" || projector.source === "film") {
        const what = projector.source;
        const path = el("input", { type: "text", class: "mid", value: projector.value, placeholder: "Full path of the file", "aria-label": `File for ${label}`,
          onchange: (event) => send({ value: event.target.value }) });
        content.push(field("File", el("span", { class: "badges" }, path, el("button", { onclick: busy(null, async () => {
          const chosen = await api("/api/screen/choose", { json: { kind: what } });
          if (chosen.path) await send({ value: chosen.path });
        }, said) }, "Browse…"))));
      } else if (isStream(projector.source)) {
        content.push(streamField(projector, label, send, () => fills, said));
      }
      if (projector.source === "view") content.push(cameraFields(projector, label, answer.views, send, answer.performers));
      if (["picture", "film", "ndi", "citp", "view"].includes(projector.source)) {
        const same = (one, other) => one.every((edge, index) => Math.abs(edge - other[index]) < 0.0005);
        const parts = [["whole", "Whole Picture", [0, 0, 1, 1]], ["left", "Left Half", [0, 0, 0.5, 1]], ["right", "Right Half", [0.5, 0, 1, 1]]];
        const now = projector.map ? null : parts.find((entry) => same(entry[2], projector.part));
        content.push(field("Crop", el("select", { "aria-label": `Which part of its picture ${label} throws`, onchange: (event) => {
          const chosen = parts.find((entry) => entry[0] === event.target.value);
          if (chosen) send({ part: chosen[2] });
        } }, parts.map((entry) => el("option", { value: entry[0], selected: entry === now }, entry[1])), now ? null : el("option", { value: "custom", selected: true }, "Custom"))));
      }
      content.push(number("Brightness (lm)", "lumens", 1, 500, "mid"));

      // Its lens: throw ratio, the picture's shape, lens shift.
      const known = ASPECTS.find(([value]) => Math.abs(value - projector.aspect) < 0.001);
      const aspect = el("select", { "aria-label": `${label}: picture shape`, onchange: (event) => send({ aspect: Math.round(Number(event.target.value) * 1e6) / 1e6 }) },
        ASPECTS.map(([value, text]) => el("option", { value: String(value), selected: known && known[0] === value }, text)),
        known ? null : el("option", { value: String(projector.aspect), selected: true }, `${projector.aspect.toFixed(3)}:1`));
      const across = 10000 / projector.throw;
      const lens = [number("Throw Ratio", "throw", 1, 0.1), field("Shape", aspect), number("Shift Across (%)", "shift_x", 0.01, 5), number("Shift Up (%)", "shift_y", 0.01, 5),
        el("span", { class: "small-text faint" }, `At ${Lengths.say(10)}: ${Lengths.say(across / 1000)} × ${Lengths.say(across / projector.aspect / 1000)}`)];

      // Soft edges, for two pictures that overlap and blend into one.
      const edges = ["Left", "Right", "Top", "Bottom"].map((side, index) => {
        const box = el("input", { type: "text", class: "narrow", value: String(Math.round(projector.blend[index] * 1000) / 10), "aria-label": `${label}: soft ${side.toLowerCase()} edge, percent`, autocomplete: "off", inputmode: "decimal" });
        box.addEventListener("change", () => {
          const value = Number(box.value.trim().replace(",", ".") || "0");
          if (!Number.isFinite(value) || value < 0 || value > 50) { said.replaceChildren(notice("A soft edge is from 0% to 50% of the picture.", "error")); return; }
          projector.blend[index] = Math.round(value * 10) / 1000;
          send({ blend: projector.blend.slice() }, true);
        });
        return field(`${side} (%)`, box);
      });

      // Where it stands and where it throws.
      const fit = !answer.screens.length ? null : el("select", { "aria-label": `Fit ${label} to a screen`, onchange: (event) => { if (event.target.value) send({ fit: event.target.value }); } },
        el("option", { value: "", selected: true }, "Fit to Screen…"), answer.screens.map((screen) => el("option", { value: screen.id }, screen.name)));
      const spot = (axis) => {
        const box = el("input", { type: "text", class: "narrow", value: metres(projector[axis]), "aria-label": `${label}: ${axis.toUpperCase()}`, autocomplete: "off" });
        box.addEventListener("change", () => { try { projector[axis] = lengthIn(box, axis.toUpperCase()); send({ [axis]: projector[axis] }, true); } catch (error) { said.replaceChildren(notice(error.message, "error")); } });
        return field(inUnits(`${axis.toUpperCase()} (m)`), box);
      };
      const place = [spot("x"), spot("y"), spot("z"), number("Rotation (°)", "turn", 1, 5), number("Tilt (°)", "tilt", 1, 5), number("Roll (°)", "roll", 1, 90), fit];

      const where = [projector.x, projector.y, projector.z].map((value) => Lengths.say(value / 1000)).join(", ");
      return el("div", { class: "entry" },
        el("div", { class: "entry-head" }, el("span", { class: "name" }, projector.name), el("span", { class: "muted small-text" }, `${+projector.throw.toFixed(2)}:1 · ${Math.round(projector.lumens).toLocaleString()} lm · at ${where}`),
          el("span", { class: "grow" }),
          el("button", { class: "small subtle danger", onclick: async () => {
            try { redraw(await api("/api/projector/remove", { json: { name, id: projector.id } })); said.replaceChildren(); }
            catch (error) { said.replaceChildren(notice(error.message, "error")); }
          } }, icon("trash"), "Remove")),
        projector.trouble ? notice(projector.trouble, "error") : null,
        el("div", { class: "fields" }, content),
        section(projector, "place", "Name, Position and Aim", false, el("div", { class: "fields" }, field("Name", named), place)),
        section(projector, "lens", "Lens", projector.shift_x !== 0 || projector.shift_y !== 0, el("div", { class: "fields" }, lens)),
        section(projector, "blend", "Soft Edges (Blending)", projector.blend.some((edge) => edge > 0),
          el("div", { class: "fields" }, edges),
          el("p", { class: "help" }, "Where two pictures overlap, give each a soft edge as wide as the overlap: the two fade into each other and the overlap is as bright as the rest.")));
    };
    put(panel,
      el("div", { class: "card" },
        el("div", { class: "card-head" }, el("div", { class: "grow" }, el("h3", {}, "Projectors"),
          el("div", { class: "sub" }, "Each throws its picture onto whatever is in front of it, as light: the stage, the set, a screen, the people on it.")),
          el("button", { class: answer.projectors.length ? "" : "primary", onclick: async () => {
            try { redraw(await api("/api/projector/add", { json: { name } })); said.replaceChildren(); }
            catch (error) { said.replaceChildren(notice(error.message, "error")); }
          } }, icon("plus"), "Add Projector")),
        said,
        answer.projectors.length ? answer.projectors.map(line) : el("div", { class: "card-body" }, el("p", { class: "muted" }, "No projectors. Add one, then fit it to a screen or place and aim it.")),
        answer.projectors.length ? el("div", { class: "card-body" }, el("p", { class: "help" },
          "Positions are of the lens, from the centre of the stage: X toward stage left, Y upstage, Z up. At 0° a projector throws upstage; positive rotation is counter-clockwise seen from above, a tilt of -90° throws straight down, and a roll of 90° stands the picture upright. Projectors can also be moved in the Unreal Editor. " +
          "Throw ratio is the distance over the picture's width.")) : null));
  };
  gather(api(`/api/show/projectors?name=${encodeURIComponent(name)}`)).then(draw).catch((error) => put(panel, notice(error.message, "error")));
  return panel;
}

// ------------------------------------------------------------------------------ scenes and cues

// A show's cues, played to the visualizer without a console: scenes (looks captured from the console,
// a recording or the rig itself), the cues that bring them in, and times of day at which they start.
const cueName = (cue, scenes) => cue.name || (scenes.find((scene) => scene.id === cue.scene) || {}).name || "";
const seconds = (value) => `${+value.toFixed(2)} s`;

// Whom the window's camera follows, in the status bar: one of the show's performers, and the shot.
let followShot = "waist:smooth:stay";    // as last chosen
function followBar(run, said) {
  const [who, ...how] = (run.following || "").split(":");
  if (who) followShot = how.join(":") || followShot;
  const [shot, pace, stays] = followShot.split(":");
  const tell = async (value) => {
    try { await api("/api/visualizer", { json: { command: "follow", value: value || "off" } }); said.textContent = ""; setTimeout(refreshRun, 400); }
    catch (error) { said.textContent = ` ${error.message}`; }
  };
  const pick = (label, options, now, change) => el("select", { "aria-label": label, title: label, onchange: (event) => change(event.target.value) }, options.map(([key, text]) => el("option", { value: key, selected: key === now }, text)));
  return [el("span", { class: "label" }, "Follow"), pick("Whom the camera follows", [["", "Nobody"], ...run.performers.map((one) => [one.id, one.name])], who, (chosen) => tell(chosen ? `${chosen}:${followShot}` : "")),
    who ? [pick("Shot", SHOTS, shot, (chosen) => tell([who, chosen, pace, stays].join(":"))), pick("Operator: how eagerly the camera follows", PACES, pace, (chosen) => tell([who, shot, chosen, stays].join(":"))),
      pick("Camera", STAYS, stays, (chosen) => tell([who, shot, pace, chosen].join(":")))] : null];
}

// Go and Back for the show being watched, in the status bar.
function cueButtons(run, said) {
  const press = (what) => async (event) => {
    event.currentTarget.disabled = true;
    try { await api("/api/cues/run", { json: { name: run.name, what } }); said.textContent = ""; }
    catch (error) { said.textContent = ` ${error.message}`; }
    try { renderRun(await api("/api/run")); } catch (error) { /* the next look will tell */ }
  };
  return [el("span", { class: "label" }, "Cues"), run.cues.running ? el("button", { class: "small", onclick: press("back") }, "Back") : null,
    el("button", { class: run.cues.running ? "small primary" : "small", disabled: !run.cues.next, title: run.cues.running ? `Now: ${run.cues.now}` : "Takes the visualizer over from the console until released", onclick: press("go") },
      run.cues.next ? `Go: ${run.cues.next}` : "Last Cue"),
    run.cues.running ? el("button", { class: "small", onclick: press("release") }, "Release") : null];
}

const atText = (value) => `${Math.floor(value / 60)}:${(value % 60).toFixed(1).padStart(4, "0")}`;
// A time as typed: seconds, or minutes and seconds with a colon.
function atTyped(text) {
  const parts = text.trim().replace(",", ".").split(":").map(Number);
  return !text.trim() || parts.length > 3 || parts.some((part) => !Number.isFinite(part) || part < 0) ? null : parts.reduce((sum, part) => sum * 60 + part, 0);
}

// The cues and views of a show along a song. `cues` is what the Cues tab has: { name, data(), send, took(state) }.
// A show's own glasses in a type's gobo wheels: every slot with its picture; one is clicked to put another in.
function gobosDialog(name, entry, changed) {
  const wheels = el("div", { class: "stack" }), told = el("div"), choice = el("div");
  let data = null, at = null;    // { wheel, slot } that is being changed
  const urls = [];
  const picture = (base64) => { const url = URL.createObjectURL(new Blob([Uint8Array.from(atob(base64), (letter) => letter.charCodeAt(0))], { type: "image/png" })); urls.push(url); return url; };
  const set = async (what) => {
    put(told, notice("Saving…", "info"));
    try {
      data = await api("/api/types/gobo", { json: Object.assign({ name, type: entry.spec, wheel: at.wheel, slot: at.slot }, what) });
      put(told, notice(data.file ? `${data.file.replace(/\.png$/, "")} is in ${at.wheel}, slot ${at.slot}. A visualizer that is open shows it.` : `The fixture's own gobo is back in ${at.wheel}, slot ${at.slot}.`, "ok"));
      changed(data.wheels.flatMap((wheel) => wheel.slots.filter((slot) => slot.own).map((slot) => ({ wheel: wheel.name, slot: slot.slot, file: slot.own }))));
      draw();
    } catch (error) { put(told, notice(error.message, "error")); }
  };
  const draw = () => {
    urls.splice(0).forEach((url) => URL.revokeObjectURL(url));
    put(wheels, data.wheels.length ? data.wheels.map((wheel) => el("div", {}, el("h4", {}, wheel.name), el("div", { class: "gobos" }, wheel.slots.map((slot) => {
      const chosen = at && at.wheel === wheel.name && at.slot === slot.slot;
      return el("button", { class: chosen ? "gobo on" : slot.own ? "gobo own" : "gobo", "aria-pressed": String(!!chosen), title: slot.own ? `${slot.own.replace(/\.png$/, "")}, in the place of the fixture's own` : slot.name,
        onclick: () => { at = { wheel: wheel.name, slot: slot.slot }; put(told); draw(); } }, el("img", { src: picture(slot.picture), alt: "" }), el("span", {}, `${slot.slot} ${slot.own ? slot.own.replace(/\.png$/, "") : slot.name}`));
    })))) : el("p", {}, "This fixture type has no gobos with a picture."));
    if (!at) return put(choice, el("p", { class: "help" }, "Click the gobo to replace."));
    const slot = data.wheels.find((wheel) => wheel.name === at.wheel).slots.find((row) => row.slot === at.slot);
    const dark = el("input", { type: "checkbox" });
    const pick = el("button", { class: "primary", onclick: busy(null, async () => { const chosen = await api("/api/gobo/choose", { json: {} }); if (chosen.path) await set({ source: chosen.path, dark: dark.checked }); }, told) }, "Choose Picture…");
    const made = el("select", { "aria-label": "A gobo made before" }, el("option", { value: "" }, "Made before…"), data.gobos.map((file) => el("option", { value: file, selected: file === slot.own }, file.replace(/\.png$/, ""))));
    made.addEventListener("change", () => { if (made.value) set({ file: made.value }); });
    put(choice, el("h4", {}, `${at.wheel}, Slot ${at.slot}`), el("div", { class: "fields" }, pick, data.gobos.length ? made : null,
      el("label", { class: "check small-text", title: "For a dark logo on a white or see-through background" }, dark, "Dark parts let the light through"),
      slot.own ? el("button", { class: "subtle", onclick: () => set({}) }, "Use the Fixture's Own") : null),
      el("p", { class: "help" }, "The picture's bright parts let the light through, in their colour; a square picture fills the gobo, any other is fitted inside it. It is kept with this show, for every fixture of this type."));
  };
  dialog(`Custom Gobos: ${typeName(entry.name)}`, (close) => [[wheels, choice, told], [el("button", { onclick: close }, "Done")]], { wide: true });
  put(wheels, el("p", { class: "muted" }, "Reading the wheels…"));
  api(`/api/types/gobos?name=${encodeURIComponent(name)}&type=${encodeURIComponent(entry.spec)}`).then((answer) => { data = answer; draw(); }).catch((error) => put(wheels, notice(error.message, "error")));
}

// What a set piece is like, beyond its size and colour (Set Pieces and Stage).
const FINISHES = [["", "Standard"], ["matte", "Matte"], ["satin", "Satin"], ["gloss", "Gloss"], ["metal", "Metal"]];
const FULLNESS = [[0, "Flat"], [0.25, "Light (25%)"], [0.5, "Half (50%)"], [1, "Full (100%)"]];    // how much more cloth than width: what a drape shop calls its fullness
const UNDER = [[false, "Skirt"], [true, "Legs"]];

const field2 = (label, control) => el("label", { class: "beside" }, el("span", {}, label), control);    // its name before it, on one line

function timelineCard(cues) {
  const { name } = cues;
  const said = el("div");    // what there is to say of the timeline, beside it
  const send = (path, body) => cues.send(path, body, { said });
  const line = () => cues.data().timeline;
  let place = timelineCard.places.get(name) || 0;    // where the playhead stands while nothing plays, kept over redraws
  let playing = null;                                 // { at, since } while it plays: the playhead runs on between two looks at the server
  let peaks = null;
  let zoom = timelineCard.zooms.get(name) || 1;
  const WIDE = 1000, HIGH = 96;
  const now = () => playing ? Math.min(playing.at + (performance.now() - playing.since) / 1000, line().length) : place;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${WIDE} ${HIGH}`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("class", "tape-wave");
  const over = el("div", { class: "tape-over" });
  const head = el("div", { class: "tape-head" });
  const tape = el("div", { class: "tape", role: "slider", tabindex: "0", "aria-label": "Playhead", "aria-valuemin": "0" }, svg, over, head);
  const scroller = el("div", { class: "tape-scroll" }, tape);
  const clockText = el("span", { class: "tape-clock num" }), codeText = el("span", { class: "num muted" });
  const play = el("button", { class: "primary" }), stop = el("button", {}, icon("stop"), "Stop");
  const share = (at) => `${line().length > 0 ? Math.min(at / line().length, 1) * 100 : 0}%`;

  const showHead = () => {
    const at = now();
    head.style.left = share(at);
    clockText.textContent = `${atText(at)} / ${atText(line().length)}`;
    tape.setAttribute("aria-valuemax", String(line().length));
    tape.setAttribute("aria-valuenow", at.toFixed(1));
    tape.setAttribute("aria-valuetext", atText(at));
  };
  const run = () => {
    if (!playing || !tape.isConnected) return;
    showHead();
    if (zoom > 1) {    // keeps the playhead in sight
      const x = head.offsetLeft;
      if (x < scroller.scrollLeft || x > scroller.scrollLeft + scroller.clientWidth * 0.9) scroller.scrollLeft = x - scroller.clientWidth * 0.1;
    }
    requestAnimationFrame(run);
  };
  // What the server says of it, each time the tab looks.
  const follow = (state) => {
    if (state.timecode) put(codeText, timecodeSays(state.timecode));
    const mine = state.show === name && state.timeline && !state.releasing ? state.timeline : null;
    const was = playing;
    if (mine && mine.playing) {
      const drift = was ? Math.abs(now() - mine.at) : Infinity;
      if (drift > 0.12) playing = { at: mine.at, since: performance.now() };
      if (!was) requestAnimationFrame(run);
    } else {
      if (was) place = mine ? mine.at : now();
      else if (mine) place = mine.at;
      playing = null;
    }
    timelineCard.places.set(name, now());
    put(play, mine && mine.playing ? [icon("pause"), "Pause"] : [icon("play"), "Play"]);
    play.disabled = !(line().length > 0);
    stop.disabled = !(state.show === name && state.timeline) || state.releasing;
    showHead();
  };
  const ask = async (what, at) => {
    try { const state = await api("/api/timeline/run", { json: { name, what, at } }); said.replaceChildren(); playing = null; cues.took(state); }
    catch (error) { said.replaceChildren(notice(error.message, "error")); }
  };
  const goTo = (at) => {
    place = Math.max(0, Math.min(at, line().length));
    const state = cues.data().run;
    if (state.show === name && state.timeline && !state.releasing) ask("seek", place);
    else { timelineCard.places.set(name, place); showHead(); }
  };
  play.addEventListener("click", busy(play, () => ask(playing ? "pause" : "play", playing ? undefined : now()), said, true));
  stop.addEventListener("click", () => ask("stop"));
  const timeAt = (event) => { const box = tape.getBoundingClientRect(); return Math.max(0, Math.min((event.clientX - box.left) / box.width, 1)) * line().length; };
  tape.addEventListener("pointerdown", (event) => { if (event.button === 0 && !event.target.closest(".tape-mark") && line().length > 0) goTo(timeAt(event)); });
  tape.addEventListener("keydown", (event) => {
    if (event.target !== tape) return;
    const step = { ArrowLeft: -1, ArrowRight: 1, PageUp: -10, PageDown: 10 }[event.key];
    if (step) goTo(now() + step * (event.shiftKey ? 0.1 : 1));
    else if (event.key === "Home") goTo(0);
    else if (event.key === " ") play.click();
    else return;
    event.preventDefault();
  });

  const cueOf = (ident) => cues.data().cues.find((cue) => cue.id === ident);
  const screenOf = (mark) => (cues.data().screens.find((one) => one.id === mark.screen && one.section === mark.section) || { name: "A screen that is gone" }).name;
  const shownBy = (mark) => mark.source === "off" ? "Off" : mark.source === "pattern" ? "Test Pattern" : mark.source === "view" ? `Camera at View ${mark.value.split("@")[0]}`
    : ["picture", "film"].includes(mark.source) ? mark.value.split(/[\\/]/).pop() || "No file" : mark.value || "No stream";
  const actionOf = (mark) => cues.data().actions.find((one) => one.key === mark.action) || { label: mark.action, kind: "press", names: "" };
  const didBy = (mark) => {    // "Haze 40%", "Group Visible Off: Drums", "Send OSC /cue/3"
    const what = actionOf(mark), named = ["group", "layer"].includes(what.names) ? (cues.data().choices[what.names].find((one) => one.value === mark.value) || { label: "gone" }).label : "";
    if (what.names === "osc") return `OSC ${mark.value.address || "(no address)"}`;
    return what.label + (what.kind === "level" ? ` ${Math.round(mark.level * 100)}%` : what.kind === "switch" ? (mark.level >= 0.5 ? " On" : " Off") : "") + (named ? `: ${named}` : "");
  };
  const told = (mark) => mark.action !== undefined ? didBy(mark) : mark.screen !== undefined ? `${screenOf(mark)}: ${shownBy(mark)}` : mark.view !== undefined ? (mark.view ? `View ${mark.view}` : "Start View") : `${cueOf(mark.cue).number} ${cueName(cueOf(mark.cue), cues.data().scenes)}`.trim();
  const addMark = (what) => send("/api/mark/add", { mark: Object.assign({ at: Math.round(now() * 1000) / 1000 }, what) });
  // What a screen shows from a mark on: a dialog, for a new mark at the playhead or one that is there.
  const screenMark = (mark) => dialog(mark.id ? "Edit Screen Mark" : "Add Screen Mark", (close) => {
    const data = cues.data(), note = el("div", { class: "grow" }), holder = el("div", { class: "fields" }), at = mark.id ? mark.at : Math.round(now() * 1000) / 1000;
    const wish = { screen: mark.screen || data.screens[0].id, section: mark.screen ? mark.section : data.screens[0].section, source: mark.source || "film", value: mark.value || "" };
    const key = (one) => `${one.id || one.screen}\u0000${one.section === null ? "" : one.section}`;
    const which = el("select", { "aria-label": "Screen", autofocus: true, onchange: () => { const [id, section] = which.value.split("\u0000"); Object.assign(wish, { screen: id, section: section === "" ? null : Number(section) }); } },
      data.screens.map((one) => el("option", { value: key(one), selected: key(one) === key(wish) }, one.name)));
    const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
    const draw = () => {
      const text = (label, placeholder, list) => { const box = el("input", { type: "text", class: "wide", value: wish.value, placeholder, "aria-label": label, autocomplete: "off", spellcheck: "false", list }); box.addEventListener("input", () => { wish.value = box.value.trim(); }); return box; };
      if (["picture", "film"].includes(wish.source)) {
        put(holder, field("File", el("span", { class: "badges" }, text("File", "Full path of the file"), el("button", { onclick: busy(null, async () => { const chosen = await api("/api/screen/choose", { json: { kind: wish.source } }); if (chosen.path) { wish.value = chosen.path; draw(); } }, note) }, "Browse…"))),
          wish.source === "film" ? el("p", { class: "help" }, "The film begins at the mark and runs with the timeline.") : null);
      } else if (wish.source === "view") put(holder, cameraFields(wish, "the screen", data.views, (chosen) => { Object.assign(wish, chosen); draw(); }, data.choices.follow));
      else if (isStream(wish.source)) {
        const names = el("datalist", { id: "mark-streams" });
        findStreams(wish.source).then(() => names.replaceChildren(...(STREAMS[wish.source].found || []).map((one) => el("option", { value: one })))).catch(() => {});
        put(holder, field("Stream", text("Stream", STREAMS[wish.source].placeholder, "mark-streams")), names);
      } else put(holder);
    };
    const source = el("select", { "aria-label": "Source", onchange: () => { Object.assign(wish, { source: source.value, value: "" }); draw(); } },
      [["film", "Video File"], ["picture", "Picture"], ["ndi", "NDI Stream"], ["citp", "Media Server (CITP)"], ["view", "Camera on Stage"], ["pattern", "Test Pattern"], ["off", "Off"]].map(([value, label]) => el("option", { value, selected: value === wish.source }, label)));
    const save = el("button", { class: "primary" }, mark.id ? "Save Mark" : "Add Mark");
    save.addEventListener("click", busy(save, async () => {
      if (await cues.send(mark.id ? "/api/mark/set" : "/api/mark/add", mark.id ? { id: mark.id, changes: wish } : { mark: { at, ...wish } }, { said: note })) close();
    }, note));
    draw();
    return [[el("div", { class: "fields" }, field("Screen", which), field("Shows", source)), holder, el("p", { class: "help" }, `From ${atText(at)} until the screen's next mark. Before its first mark, and when the timeline is stopped, it shows what is set on the Screens tab.`)],
      [note, el("button", { onclick: close }, "Cancel"), save]];
  });
  // Something the control panel can do, done as the playhead passes: the haze up, a group away, a word to the media server.
  const actionMark = (mark) => dialog(mark.id ? "Edit Action Mark" : "Add Action Mark", (close) => {
    const data = cues.data(), note = el("div", { class: "grow" }), holder = el("div", { class: "fields" }), at = mark.id ? mark.at : Math.round(now() * 1000) / 1000;
    const wish = { action: mark.action || "haze", value: mark.value === undefined ? "" : mark.value, level: mark.level === undefined ? 1 : mark.level };
    const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
    const type = (label, value, placeholder, kind, keep) => { const box = el("input", { type: "text", class: kind, value, placeholder, "aria-label": label, autocomplete: "off", spellcheck: "false" }); box.addEventListener("input", () => keep(box.value.trim())); return field(label, box); };
    const draw = () => {
      const what = actionOf(wish), out = [];
      if (["group", "layer"].includes(what.names)) {
        const list = data.choices[what.names];
        if (!list.some((one) => one.value === wish.value)) wish.value = list.length ? list[0].value : "";
        out.push(field(what.names === "group" ? "Group" : "Layer", list.length ? el("select", { "aria-label": what.names, onchange: (event) => { wish.value = event.target.value; } }, list.map((one) => el("option", { value: one.value, selected: one.value === wish.value }, one.label)))
          : el("span", { class: "muted" }, what.names === "group" ? "None yet: groups are made in the Patch tab" : "This show has none")));
      } else if (what.names === "osc") {
        if (typeof wish.value !== "object") wish.value = { to: "", address: "" };
        out.push(type("Send To", wish.value.to, "192.168.1.20:7000", "mid", (value) => { wish.value.to = value; }), type("OSC Address", wish.value.address, "/composition/columns/3/connect", "wide", (value) => { wish.value.address = value; }));
      } else if (what.names === "follow") {
        if (typeof wish.value !== "string") wish.value = "";
        out.push(followFields(wish.value, "the mark", data.choices.follow, (value) => { wish.value = value; draw(); }, true));
      } else if (what.names === "size") {
        out.push(field("Size", el("select", { "aria-label": "Size", onchange: (event) => { wish.value = event.target.value; } }, [["", "As on Screen"], ["3840x2160", "4K"], ["7680x4320", "8K"]].map(([value, label]) => el("option", { value, selected: value === wish.value }, label)))));
      }
      if (what.kind === "level") out.push(type("Level (%)", String(Math.round(wish.level * 100)), "100", "narrow", (value) => { wish.level = value === "" ? NaN : Number(value.replace(",", ".")) / 100; }));
      if (what.kind === "switch") out.push(field("Set To", el("select", { "aria-label": "On or off", onchange: (event) => { wish.level = Number(event.target.value); } }, [[1, "On"], [0, "Off"]].map(([value, label]) => el("option", { value: String(value), selected: value === (wish.level >= 0.5 ? 1 : 0) }, label)))));
      put(holder, out);
    };
    const groups = [...new Set(data.actions.map((one) => one.group))];
    const what = el("select", { "aria-label": "Action", autofocus: true, onchange: () => { Object.assign(wish, { action: what.value, value: "", level: 1 }); draw(); } }, groups.map((group) => el("optgroup", { label: group },
      data.actions.filter((one) => one.group === group).map((one) => el("option", { value: one.key, selected: one.key === wish.action }, one.label)))));
    const save = el("button", { class: "primary" }, mark.id ? "Save Mark" : "Add Mark");
    save.addEventListener("click", busy(save, async () => {
      if (!Number.isFinite(wish.level)) throw new Error("A level is a number from 0 to 100.");
      if (await cues.send(mark.id ? "/api/mark/set" : "/api/mark/add", mark.id ? { id: mark.id, changes: wish } : { mark: { at, ...wish } }, { said: note })) close();
    }, note));
    draw();
    return [[el("div", { class: "fields" }, field("Action", what)), holder, el("p", { class: "help" }, `Done as the playhead passes ${atText(at)} while the timeline plays. A jump past it leaves it out, and so does a rendered video.`)],
      [note, el("button", { onclick: close }, "Cancel"), save]];
  });
  const drawMarks = () => {
    over.replaceChildren(...line().marks.map((mark) => {
      const flag = el("button", { class: mark.action !== undefined ? "tape-mark action" : mark.screen !== undefined ? "tape-mark screen" : mark.view !== undefined ? "tape-mark view" : "tape-mark", title: `${told(mark)} at ${atText(mark.at)}. Drag to move it.`, "aria-label": `${told(mark)} at ${atText(mark.at)}` }, el("span", {}, told(mark)));
      flag.style.left = share(mark.at);
      flag.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) return;
        event.preventDefault();
        flag.setPointerCapture(event.pointerId);
        const from = event.clientX;
        let to = null;
        const move = (next) => { if (to === null && Math.abs(next.clientX - from) < 3) return; to = Math.round(timeAt(next) * 100) / 100; flag.style.left = share(to); flag.classList.add("moving"); clockText.textContent = atText(to); };
        const end = (done) => {
          flag.removeEventListener("pointermove", move);
          flag.removeEventListener("pointerup", end);
          flag.removeEventListener("pointercancel", end);
          if (done.type === "pointerup" && to !== null) send("/api/mark/set", { id: mark.id, changes: { at: to } });
          else if (done.type === "pointerup") goTo(mark.at);
          else flag.style.left = share(mark.at);
        };
        flag.addEventListener("pointermove", move);
        flag.addEventListener("pointerup", end);
        flag.addEventListener("pointercancel", end);
      });
      flag.addEventListener("keydown", (event) => {
        const step = { ArrowLeft: -0.1, ArrowRight: 0.1 }[event.key];
        if (step) { event.preventDefault(); send("/api/mark/set", { id: mark.id, changes: { at: Math.max(0, Math.round((mark.at + step) * 1000) / 1000) } }); }
        else if (event.key === "Delete" || event.key === "Backspace") { event.preventDefault(); send("/api/mark/remove", { id: mark.id }); }
      });
      return flag;
    }));
  };
  // The song, as loud as it is along its length, where it lies on the timeline.
  const drawWave = () => {
    svg.replaceChildren();
    if (!peaks || !peaks.peaks.length || !(line().length > 0)) return;
    const count = peaks.peaks.length;
    const x = (index) => ((index / count * peaks.seconds - line().sound_start) / line().length * WIDE).toFixed(1);
    const y = (value, up) => (HIGH / 2 - (up ? 1 : -1) * Math.max(value, 0.6) / 100 * HIGH * 0.46).toFixed(1);
    const top = peaks.peaks.map((value, index) => `${x(index)},${y(value, true)}`), foot = peaks.peaks.map((value, index) => `${x(index)},${y(value, false)}`).reverse();
    const shape = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
    shape.setAttribute("points", [...top, ...foot].join(" "));
    svg.append(shape);
  };
  const draw = () => {
    const data = cues.data(), at = line();
    const tapped = [...data.cues];
    const next = () => {    // the cue after the last one on the timeline before the playhead
      const before = at.marks.filter((mark) => mark.cue && mark.at <= now()).pop();
      const index = before ? data.cues.findIndex((cue) => cue.id === before.cue) + 1 : 0;
      return data.cues[index] || null;
    };
    const mark = menuButton([icon("plus"), "Add Mark"], [
      ...tapped.map((cue) => ({ label: `Cue ${cue.number} ${cueName(cue, data.scenes)}`.trim(), hint: "At the playhead", run: () => addMark({ cue: cue.id }) })),
      data.cues.length ? "-" : null,
      ...[0, ...data.views].map((view) => ({ label: view ? `View ${view}` : "Start View", hint: "The camera glides there", run: () => addMark({ view }) })),
      data.screens.length ? "-" : null, data.screens.length ? { label: "Screen…", hint: "What a screen shows from the playhead on", run: () => screenMark({}) } : null,
      { label: "Action…", hint: "Haze, exposure, a group, OSC to a media server", run: () => actionMark({}) }].filter(Boolean), { wide: true });
    const tap = el("button", { disabled: !data.cues.length, title: "Puts the cue after the last one at the playhead. Press it in time with the music while the timeline plays.", onclick: () => {
      const cue = next();
      if (cue) addMark({ cue: cue.id }); else said.replaceChildren(notice("Every cue after the last mark is on the timeline already. Add Mark puts any of them there again.", "warn"));
    } }, "Mark Next Cue");
    const pick = busy(null, async () => { const chosen = await api("/api/sound/choose", { json: {} }); if (chosen.path) await send("/api/timeline/set", { changes: { sound: chosen.path } }); }, said);
    const start = el("input", { type: "text", class: "narrow", inputmode: "decimal", value: String(at.sound_start), "aria-label": "Where the timeline starts in the sound, seconds", autocomplete: "off" });
    start.addEventListener("change", () => { const value = Number(start.value.replace(",", ".")); if (start.value.trim() && Number.isFinite(value)) send("/api/timeline/set", { changes: { sound_start: value } }); else said.replaceChildren(notice("Where the sound starts is a number of seconds.", "error")); });
    const long = el("input", { type: "text", class: "narrow", value: at.set_length ? atText(at.set_length) : "", placeholder: "Auto", "aria-label": "Length of the timeline", autocomplete: "off" });
    long.addEventListener("change", () => { const value = long.value.trim() ? atTyped(long.value) : 0; if (value !== null) send("/api/timeline/set", { changes: { length: value } }); else said.replaceChildren(notice("A length is minutes and seconds, such as 3:45.", "error")); });
    const from = el("input", { type: "text", class: "mid num", value: at.follow_from, "aria-label": "The timecode at which the timeline starts", autocomplete: "off" });
    from.addEventListener("change", () => send("/api/timeline/set", { changes: { follow_from: from.value } }));
    const zoomed = el("select", { "aria-label": "Zoom", onchange: (event) => {
      const middle = now() / (at.length || 1);
      zoom = Number(event.target.value); timelineCard.zooms.set(name, zoom); tape.style.width = `${zoom * 100}%`;
      scroller.scrollLeft = middle * tape.offsetWidth - scroller.clientWidth / 2;
    } }, [1, 2, 4, 8, 16].map((times) => el("option", { value: times, selected: times === zoom }, times === 1 ? "Whole Timeline" : `Zoom ${times}×`)));
    tape.style.width = `${zoom * 100}%`;
    const keep = el("button", { onclick: busy(null, async () => { const made = await api("/api/timeline/export", { json: { name } }); said.replaceChildren(notice(`Saved ${clock(made.seconds)} as ${made.name.replace(/\.dmxrec$/, "")}, under Recordings.`, "ok")); }, said), disabled: !at.marks.some((each) => each.cue) }, "Save as Recording");
    const film = el("button", { disabled: !at.marks.some((each) => each.cue), title: "The timeline with its sound and its views, frame by frame, in the size set under Visualizer. The show opens in the visualizer to do it.", onclick: busy(null, async () => {
      await api("/api/timeline/render", { json: { name } }); said.replaceChildren(notice("Rendering. The bar at the foot of the window shows how far it is, and the video when it is done.", "ok")); watchRun();
    }, said) }, "Render to Video");
    const overBox = (each) => {    // how long the camera takes to get there
      const box = el("input", { type: "text", class: "narrow", inputmode: "decimal", value: String(each.glide || 0.5), "aria-label": `${told(each)}: seconds the camera takes`, title: "A long time makes a slow move from the view before", autocomplete: "off" });
      box.addEventListener("change", () => { const value = Number(box.value.replace(",", ".")); if (box.value.trim() && Number.isFinite(value)) send("/api/mark/set", { id: each.id, changes: { glide: value } }); else said.replaceChildren(notice("Enter a number of seconds.", "error")); });
      // Where the time runs up to the next view the camera does not rest here: it flies through, in one curve.
      const next = at.marks.filter((other) => other.view !== undefined && other.at > each.at).sort((a, b) => a.at - b.at)[0];
      if (!next || next.view === each.view) return box;
      const gap = Math.round((next.at - each.at) * 100) / 100, on = (each.glide || 0.5) >= gap - 0.05;
      const flies = el("input", { type: "checkbox", checked: on, "aria-label": `${told(each)}: fly on to the next view` });
      flies.addEventListener("change", () => send("/api/mark/set", { id: each.id, changes: { glide: flies.checked ? Math.max(0.1, gap) : 0.5 } }));
      return el("span", { class: "badges" }, box, el("label", { class: "check", title: "The camera takes until the next view comes up, and flies through this one without stopping" }, flies, "Fly On"));
    };
    const row = (each) => {
      const when = el("input", { type: "text", class: "narrow", value: atText(each.at), "aria-label": `${told(each)}: time`, autocomplete: "off" });
      when.addEventListener("change", () => { const value = atTyped(when.value); if (value !== null) send("/api/mark/set", { id: each.id, changes: { at: value } }); else said.replaceChildren(notice("A time is minutes and seconds, such as 1:12.5.", "error")); });
      return el("tr", {}, el("td", {}, when),
        each.action !== undefined ? el("td", {}, el("button", { class: "small", title: "Change what is done", onclick: () => actionMark(each) }, `${told(each)}…`)) :
        each.screen !== undefined ? el("td", {}, el("button", { class: "small", title: "Change what the screen shows", onclick: () => screenMark(each) }, `${told(each)}…`)) :
        el("td", {}, el("select", { "aria-label": `At ${atText(each.at)}`, onchange: (event) => { const [kind, value] = event.target.value.split(":"); send("/api/mark/set", { id: each.id, changes: kind === "view" ? { view: Number(value) } : { cue: value } }); } },
          data.cues.map((cue) => el("option", { value: `cue:${cue.id}`, selected: cue.id === each.cue }, `Cue ${cue.number} ${cueName(cue, data.scenes)}`.trim())),
          [...new Set([0, ...data.views, ...(each.view !== undefined ? [each.view] : [])])].sort().map((view) => el("option", { value: `view:${view}`, selected: view === each.view }, view ? `View ${view}` : "Start View")))),
        el("td", {}, each.screen !== undefined || each.action !== undefined ? el("span", { class: "muted" }, "At once") : each.view === undefined ? el("span", { class: "muted" }, "Cue's fade") : overBox(each)),
        el("td", {}, el("span", { class: "badges" }, el("button", { class: "small", onclick: () => goTo(each.at) }, "Go To"),
          el("button", { class: "small subtle danger icon-only", "aria-label": `Remove ${told(each)} at ${atText(each.at)}`, onclick: () => send("/api/mark/remove", { id: each.id }) }, icon("trash")))));
    };
    put(card,
      el("div", { class: "card-head" }, el("div", { class: "grow" }, el("h3", {}, "Timeline"), el("div", { class: "sub" }, "Cues, stored views, screens and actions at set times, along a song. Video files on screens run with it.")), keep, film, tap, mark),
      el("div", { class: "card-body" },
        said, at.trouble ? notice(at.trouble, "error") : null,
        at.length > 0 ? [el("div", { class: "toolbar" }, play, stop, clockText, el("span", { class: "grow" }), zoomed), scroller] : el("p", { class: "muted" }, "Choose a song, or add a mark, to begin."),
        el("div", { class: "fields tape-fields" },
          el("div", { class: "field" }, el("span", {}, "Sound"), el("span", { class: "badges" }, at.sound ? el("span", { class: "clip", title: at.sound }, at.sound_name) : null, el("button", { class: "small", onclick: pick }, at.sound ? "Replace…" : "Choose Sound…"),
            at.sound ? el("button", { class: "small subtle", onclick: () => send("/api/timeline/set", { changes: { sound: "" } }) }, "Remove") : null)),
          at.sound ? el("label", { class: "field" }, el("span", {}, "Starts at (s into the sound)"), start) : null,
          el("label", { class: "field" }, el("span", {}, "Length"), long),
          el("div", { class: "field" }, el("span", {}, "Follow Timecode"), el("span", { class: "badges" },
            el("button", { class: "switch", role: "switch", "aria-checked": String(at.follow), "aria-label": "Follow timecode", title: "The timeline runs with the timecode that arrives and pauses with it. Its own sound stays silent then.", onclick: () => send("/api/timeline/set", { changes: { follow: !at.follow } }) }),
            at.follow ? codeText : null)),
          at.follow ? el("label", { class: "field" }, el("span", {}, "Timeline Starts at Timecode"), from) : null),
        at.marks.length ? el("details", { open: timelineCard.open.has(name), ontoggle: (event) => event.target.open ? timelineCard.open.add(name) : timelineCard.open.delete(name) }, el("summary", {}, plural(at.marks.length, "mark")),
          el("div", { class: "tablewrap" }, el("table", { class: "select cues" }, el("thead", {}, el("tr", {}, ["Time", "Brings In", "Over (s)", ""].map((text) => el("th", {}, text)))), el("tbody", {}, at.marks.map(row))))) : null));
    drawMarks();
    drawWave();
    const wanted = at.sound && !at.trouble ? at.sound : "";
    if (wanted && (!peaks || peaks.sound !== wanted)) {
      peaks = { sound: wanted, peaks: [], seconds: 0 };
      api(`/api/timeline/peaks?name=${encodeURIComponent(name)}`).then((answer) => { peaks = Object.assign({ sound: wanted }, answer); drawWave(); }).catch(() => { /* the timeline does without */ });
    } else if (!wanted) peaks = null;
    follow(data.run);
  };
  const card = el("div", { class: "card" });
  return { card, draw, follow };
}
timelineCard.places = new Map();
timelineCard.zooms = new Map();
timelineCard.open = new Set();

function cuesPanel(name) {
  const panel = el("div", { class: "stack cue-page" }, el("p", { class: "muted" }, "Loading cues…"));
  const said = el("div");
  let data = null;
  let timer = null;
  const redraw = (answer) => { draw(answer); if (!panel.isConnected) loadShows(); };
  // What is typed is saved when it is left; what changes the order or the choices draws the tab again.
  const send = async (path, body, options = {}) => {
    const into = options.said || said;
    try {
      const answer = await api(path, { json: Object.assign({ name }, body) });
      into.replaceChildren(options.done ? notice(options.done, "ok") : "");
      if (options.quiet) Object.assign(data, answer); else redraw(answer);
      return answer;
    } catch (error) { into.replaceChildren(notice(error.message, "error")); return null; }
  };
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
  const typed = (value, label, kind, change, more = {}) => {
    const box = el("input", Object.assign({ type: "text", class: kind, value, "aria-label": label, autocomplete: "off" }, more));
    box.addEventListener("change", () => change(box));
    return box;
  };
  const asNumber = (box, what) => {
    const value = Number(box.value.trim().replace(",", "."));
    if (!box.value.trim() || !Number.isFinite(value)) { said.replaceChildren(notice(`${what} is a number.`, "error")); return null; }
    return value;
  };

  // How the cues are doing, asked for while the tab is open: often while they run.
  const status = el("div", { class: "grow" });
  const go = el("button", { class: "primary" }, icon("play"), "Go");
  const back = el("button", {}, "Back");
  const release = el("button", {}, icon("stop"), "Release");
  const grade = gradeControls((state) => { if (data) { data.run = state; show(state); } });
  const show = (state) => {
    grade.show(state);
    tape.follow(state);
    const mine = state.show === name;
    const cueOf = (ident) => data.cues.find((cue) => cue.id === ident);
    const said = (cue) => cue ? `${cue.number} ${cueName(cue, data.scenes)}`.trim() : "";
    const next = cueOf(mine ? state.next : (data.cues[0] || {}).id);
    if (mine && state.timeline && !state.releasing) {
      put(status, el("div", { class: "cue-now" }, state.timeline.playing ? "Timeline Playing" : "Timeline Paused"), el("div", { class: "muted small-text num" }, [state.cue ? `Cue ${said(cueOf(state.cue))}` : "Before the first cue", next ? `next: ${said(next)}` : "no more cues"].join(" · ")));
      go.disabled = !data.cues.length; back.disabled = true; release.disabled = false;
      for (const row of panel.querySelectorAll("tr[data-cue]")) row.classList.toggle("chosen", row.dataset.cue === state.cue);
      return;
    }
    let title = "Not Running", sub = next ? `Go starts with cue ${said(next)}. The console's DMX is held back until the cues are released.` : "Add scenes and cues below, then press Go.";
    if (mine && state.releasing) { title = "Releasing…"; sub = "The dimmers fade out, then the console's DMX comes through again."; }
    else if (mine) {
      title = `Cue ${said(cueOf(state.cue)) || "(removed)"}`;
      sub = [state.faded < 1 ? `Fading, ${Math.round(state.faded * 100)}%` : "In", next ? `Next: ${said(next)}${state.follows_in !== undefined ? ` in ${Math.ceil(state.follows_in)} s` : " on Go"}` : "Last cue"].join(" · ");
    } else if (state.show) { title = "Not Running"; sub = `The cues of ${bare(state.show)} are running. Go takes over from them.`; }
    put(status, el("div", { class: "cue-now" }, title), el("div", { class: "muted small-text num" }, sub));
    go.disabled = !next;
    back.disabled = !mine || state.releasing;
    release.disabled = !mine || state.releasing;
    for (const row of panel.querySelectorAll("tr[data-cue]")) row.classList.toggle("chosen", mine && row.dataset.cue === state.cue);
  };
  const poll = (first) => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (!panel.isConnected && !first) return;    // the tab was left
      let wait = 2000;
      try {
        const state = await api("/api/cues/state");
        if (data) { data.run = state; show(state); }
        if (state.show === name) wait = 300;
      } catch (error) { /* Openviz is closing, or busy: look again */ }
      if (panel.isConnected) poll();
    }, first ? 1500 : data && data.run.show === name ? 300 : 2000);
  };
  const press = (what, cue) => async () => {
    try { const state = await api("/api/cues/run", { json: { name, what, cue } }); data.run = state; show(state); said.replaceChildren(); poll(); }
    catch (error) { said.replaceChildren(notice(error.message, "error")); }
  };
  const tape = timelineCard({ name, data: () => data, send, took: (state) => { data.run = state; show(state); poll(); } });
  go.addEventListener("click", press("go"));
  back.addEventListener("click", press("back"));
  release.addEventListener("click", press("release"));

  // A scene out of a recording, at a time in it.
  const fromRecording = (then) => dialog("Scene from Recording", (close) => {
    const trouble = el("div");
    const pick = el("select", { "aria-label": "Recording", class: "wide" }, data.recordings.map((take) => el("option", { value: take.name }, `${take.name.replace(/\.dmxrec$/, "")} (${clock(take.seconds)})`)));
    const at = el("input", { type: "number", min: "0", step: "0.1", value: "0", class: "wide", "aria-label": "Time in the recording, seconds" });
    const take = el("button", { class: "primary" }, "Add Scene");
    take.addEventListener("click", busy(take, async () => {
      const answer = await api("/api/scene/add", { json: { name, scene: { kind: "recording", recording: pick.value, seconds: Number(at.value) } } });
      close();
      if (then) await then(answer); else redraw(answer);
    }, trouble));
    return [[el("p", { class: "muted" }, "The scene is the look as it stood at that moment."), el("div", { class: "grid2" }, field("Recording", pick), field("Time (s)", at)), trouble],
      [el("button", { onclick: close }, "Cancel"), take]];
  });

  const draw = (answer) => {
    data = answer;
    const sceneItems = (then) => [
      { label: "Capture from Console", hint: data.live ? "The look the console is sending now" : "Openviz is not receiving the console's DMX", disabled: !data.live, run: () => then({ kind: "live" }) },
      { label: "From Recording…", hint: "The look at a moment of a recording", disabled: !data.recordings.length, run: () => fromRecording(then === addScene ? null : withCue) },
      { label: "All Dimmers Full", hint: "Every fixture at its defaults, lit", run: () => then({ kind: "full" }) },
      { label: "Rig Dark", hint: "Every fixture at its defaults", run: () => then({ kind: "dark" }) }];
    const addScene = (scene) => send("/api/scene/add", { scene });
    const withCue = async (made) => send("/api/cue/add", { cue: { scene: made.made } });
    const captureCue = async (scene) => { const made = await send("/api/scene/add", { scene }, { quiet: true }); if (made) await withCue(made); };
    const addCue = menuButton([icon("plus"), "Add Cue"], [
      ...data.scenes.map((scene) => ({ label: scene.name, hint: "A cue for this scene", run: () => send("/api/cue/add", { cue: { scene: scene.id } }) })),
      data.scenes.length ? "-" : null,
      ...sceneItems(captureCue).map((item) => Object.assign(item, { label: `New Scene: ${item.label}` }))], { class: "primary", wide: true });

    // A cue's effects: ready-made ones (a circle, a rainbow, a chase...), and the swing between its look and another scene's.
    // Whatever is changed is saved at once, so that it can be tuned while the cue is in.
    const SPREADS = [[0, "All Together"], [0.25, "A Quarter Wave"], [0.5, "Half a Wave"], [1, "One Wave"], [2, "Two Waves"], [4, "Four Waves"]];
    const ORDERS = [["left", "Left to Right"], ["right", "Right to Left"], ["out", "From the Middle Out"], ["back", "From the House Upstage"], ["number", "One after Another, by Patch"], ["other", "Every Other One"], ["random", "At Random"]];
    const HINTS = { circle: "Heads draw circles round where they point", eight: "Heads draw lying eights", across: "Heads swing toward stage left and right", updown: "Heads nod up and down",
      ballyhoo: "Heads sweep all over, each its own way", rainbow: "Through all colours and round again; along the pixels of a bar", color: "From the look's own colour to another and back", pulse: "Light swells and sinks",
      chase: "A quarter of the fixtures lit at a time", sparkle: "Short flashes here and there", zoom: "Beams open and close" };
    const effectName = (cue) => [...cue.effects.map((move) => data.moves.find((one) => one.kind === move.kind).label), cue.effect ? `to ${(data.scenes.find((scene) => scene.id === cue.effect.scene) || {}).name}` : null].filter(Boolean).join(", ");
    const effectDialog = (cue) => {
      const told = el("div"), rows = el("div", { class: "effect-list" }), swing = el("div");
      let changed = false;
      const pickOne = (label, options, value, change) => el("select", { "aria-label": label, onchange: (event) => change(event.target.value) }, options.map(([key, text]) => el("option", { value: String(key), selected: String(key) === String(value) }, text)));
      const keep = async (changes) => {
        const made = await send("/api/cue/set", { id: cue.id, changes }, { said: told, quiet: true });
        if (!made) return false;
        changed = true;
        Object.assign(cue, made.cues.find((one) => one.id === cue.id));
        return true;
      };
      const seconds = (label, value, change) => {
        const box = el("input", { type: "text", class: "narrow", inputmode: "decimal", value: String(value), "aria-label": label, autocomplete: "off" });
        box.addEventListener("change", () => { const typed = Number(box.value.trim().replace(",", ".")); if (!box.value.trim() || !Number.isFinite(typed)) told.replaceChildren(notice("Enter a number.", "error")); else change(typed); });
        return box;
      };
      const spreads = (value) => SPREADS.some(([known]) => known === value) ? SPREADS : [...SPREADS, [value, `${value} Waves`]];
      const drawRows = () => {
        put(rows, cue.effects.map((move, index) => {
          const kind = data.moves.find((one) => one.kind === move.kind), degrees = kind.unit === "deg";
          const set = (changes) => keep({ effects: cue.effects.map((one, at) => at === index ? Object.assign({}, one, changes) : one) });
          const who = [["", "All Fixtures"], ...data.choices.group.map((group) => [`group:${group.value}`, `Group: ${group.label}`]), ...data.types.map((type) => [type.value, type.label])];
          if (!who.some(([value]) => value === move.who)) who.push([move.who, move.who.startsWith("group:") ? "A group that is gone" : "A type that is gone"]);
          const colour = el("input", { type: "color", value: move.colour, "aria-label": "Colour" });
          colour.addEventListener("change", () => set({ colour: colour.value }));
          const mirrored = el("input", { type: "checkbox", checked: move.mirrored });
          mirrored.addEventListener("change", () => set({ mirrored: mirrored.checked }));
          return el("div", { class: "effect" }, el("div", { class: "effect-head" }, el("b", {}, kind.label), el("span", { class: "muted small-text grow" }, HINTS[move.kind]),
            el("button", { class: "small subtle danger icon-only", "aria-label": `Remove ${kind.label}`, onclick: async () => { if (await keep({ effects: cue.effects.filter((one, at) => at !== index) })) drawRows(); } }, icon("trash"))),
            el("div", { class: "fields" }, labelled3("For", pickOne("For", who, move.who, (value) => set({ who: value }))),
              move.kind === "color" ? labelled3("Colour", colour) : null,
              labelled3(degrees ? "Size (°)" : kind.group === "Colour" ? "Strength (%)" : kind.group === "Intensity" ? "Depth (%)" : "Range (%)", seconds("Size", degrees ? move.size : Math.round(move.size * 100), (value) => set({ size: degrees ? value : value / 100 }))),
              labelled3("Every (s)", seconds("Seconds for a round", move.seconds, (value) => set({ seconds: value }))),
              labelled3("Across the Rig", pickOne("Across the rig", spreads(move.spread), move.spread, (value) => set({ spread: Number(value) }))),
              labelled3("Runs", pickOne("Runs", ORDERS, move.order, (value) => set({ order: value }))),
              kind.group === "Movement" && move.kind !== "updown" ? el("label", { class: "check small-text" }, mirrored, "Mirror Left and Right") : null));
        }), cue.effects.length ? null : el("p", { class: "muted" }, "No ready-made effect yet."));
      };
      const drawSwing = () => {
        const others = data.scenes.filter((scene) => scene.id !== cue.scene), now = cue.effect;
        const set = (changes) => keep({ effect: Object.assign({}, now, changes) });
        const to = pickOne("Moves to", [["", others.length ? "Not Used" : "Add another scene first"], ...others.map((row) => [row.id, row.name])], now ? now.scene : "", async (value) => {
          if (await keep({ effect: value ? Object.assign({ seconds: 4, shape: "smooth", spread: 1, order: "left" }, now, { scene: value }) : null })) drawSwing();
        });
        put(swing, el("div", { class: "effect" }, el("div", { class: "effect-head" }, el("b", {}, "Between Two Looks"), el("span", { class: "muted small-text grow" }, `From ${cueName(cue, data.scenes) || "this cue's scene"} to another scene and back: what differs between them moves`)),
          el("div", { class: "fields" }, labelled3("Moves To", to), now ? [
            labelled3("Every (s)", seconds("Seconds for a round of the swing", now.seconds, (value) => set({ seconds: value }))),
            labelled3("Movement", pickOne("Movement", [["smooth", "Smooth, there and back"], ["step", "Step from one to the other"], ["chase", "Chase: a quarter of the time there"], ["ramp", "Ramp up, then jump back"]], now.shape, (value) => set({ shape: value }))),
            labelled3("Across the Rig", pickOne("Across the rig, swing", spreads(now.spread), now.spread, (value) => set({ spread: Number(value) }))),
            labelled3("Runs", pickOne("Runs, swing", ORDERS, now.order, (value) => set({ order: value })))] : null)));
      };
      const add = (kind) => async () => { if (await keep({ effects: [...cue.effects, { kind }] })) { drawRows(); rows.lastElementChild.scrollIntoView({ block: "nearest" }); } };
      const items = [];
      for (const move of data.moves) {
        if (items.length && move.group !== items[items.length - 1].group) items.push("-");
        items.push({ label: move.label, hint: HINTS[move.kind], group: move.group, run: add(move.kind) });
      }
      dialog(`Effects of Cue ${cue.number}`, (close) => [[
        el("p", { class: "help" }, `They go on for as long as the cue is in, round the look of its scene, and are saved as you change them${data.run.show === name && data.run.cue === cue.id ? ": the cue is in, so the visualizer shows every change at once" : ". Start the cue to watch while you change them"}.`),
        el("div", { class: "effect-list" }, rows, el("div", {}, menuButton([icon("plus"), "Add Effect"], items, { wide: true })), swing), told],
        [data.run.show === name && data.run.cue === cue.id ? null : el("button", { onclick: press("start", cue.id) }, icon("play"), "Start Cue"), el("button", { class: "primary", onclick: close, autofocus: true }, "Done")].filter(Boolean)], { wide: true, closed: () => { if (changed) draw(data); } });
      drawRows();
      drawSwing();
    };
    // Intensity and position may take times of their own: heads that move for five seconds under light that is there in one.
    const timesDialog = (cue) => dialog(`Fade Times of Cue ${cue.number}`, (close) => {
      const told = el("div"), box = (key, label) => el("input", { type: "text", class: "narrow", inputmode: "decimal", value: cue[key] === null ? "" : String(cue[key]), placeholder: String(cue.fade), "aria-label": label, autocomplete: "off" });
      const light = box("intensity_fade", "Intensity, seconds"), move = box("position_fade", "Position, seconds"), save = el("button", { class: "primary" }, "Apply");
      light.autofocus = true;
      save.addEventListener("click", async () => {
        const seconds = (input) => input.value.trim() === "" ? null : Number(input.value.trim().replace(",", "."));
        const changes = { intensity_fade: seconds(light), position_fade: seconds(move) };
        if (Object.values(changes).some((value) => Number.isNaN(value))) { told.replaceChildren(notice("Enter a time in seconds, or leave the field empty.", "bad")); return; }
        if (await send("/api/cue/set", { id: cue.id, changes }, { said: told })) close();
      });
      return [[el("p", { class: "help" }, `Colour, zoom and everything else that fades takes the cue's own ${cue.fade} s. A field left empty takes that too.`),
        el("div", { class: "fields" }, labelled3("Intensity (s)", light), labelled3("Position (s)", move)), told], [el("button", { onclick: close }, "Cancel"), save]];
    });
    const ownTimes = (cue) => [[cue.intensity_fade, "Int."], [cue.position_fade, "Pos."]].filter(([value]) => value !== null).map(([value, label]) => `${label} ${value}`).join(", ");
    const labelled3 = (label, control) => el("label", { class: "field" }, el("span", {}, label), control);
    const cueRow = (cue) => {
      const label = `Cue ${cue.number}`;
      const change = (changes, options) => send("/api/cue/set", { id: cue.id, changes }, options);
      const quiet = async (key, value) => { if (await change({ [key]: value }, { quiet: true })) cue[key] = value; };
      const after = typed(cue.follow === null ? "" : String(cue.follow), `${label}: follows after, seconds`, "narrow", (box) => { const value = asNumber(box, "The time"); if (value !== null) quiet("follow", value); }, { inputmode: "decimal", hidden: cue.follow === null });
      const follow = el("select", { "aria-label": `${label}: what the next cue waits for`, onchange: (event) => change({ follow: event.target.value === "go" ? null : Math.max(cue.fade, cue.intensity_fade || 0, cue.position_fade || 0, 5) }) },
        el("option", { value: "go", selected: cue.follow === null }, "On Go"), el("option", { value: "time", selected: cue.follow !== null }, "After (s)"));
      return el("tr", { "data-cue": cue.id },
        el("td", {}, typed(String(cue.number), `${label}: number`, "narrow", (box) => { const value = asNumber(box, "A cue's number"); if (value !== null) change({ number: value }); }, { inputmode: "decimal" })),
        el("td", {}, typed(cue.name, `${label}: name`, "mid", (box) => quiet("name", box.value.trim()), { placeholder: cueName(cue, data.scenes) })),
        el("td", {}, el("select", { "aria-label": `${label}: scene`, onchange: (event) => change({ scene: event.target.value }) }, data.scenes.map((scene) => el("option", { value: scene.id, selected: scene.id === cue.scene }, scene.name)))),
        el("td", {}, el("span", { class: "badges nowrap" }, typed(String(cue.fade), `${label}: fade, seconds`, "narrow", (box) => { const value = asNumber(box, "A fade"); if (value !== null) quiet("fade", value); }, { inputmode: "decimal" }),
          el("button", { class: ownTimes(cue) ? "small on-mark" : "small", title: "Times of their own for intensity and position", "aria-label": `${label}: fade times of intensity and position`, onclick: () => timesDialog(cue) }, ownTimes(cue) || "Split…"))),
        el("td", {}, el("button", { class: cue.effect || cue.effects.length ? "small on-mark effect-name" : "small", title: effectName(cue) || "Circles, rainbows, chases and more, for as long as this cue is in", onclick: () => effectDialog(cue) }, effectName(cue) || "Add…")),
        el("td", {}, el("span", { class: "badges" }, follow, after)),
        el("td", {}, el("span", { class: "badges" }, el("button", { class: "small", title: "Brings this cue in now", onclick: press("start", cue.id) }, icon("play"), "Start"),
          el("button", { class: "small subtle danger icon-only", "aria-label": `Remove cue ${cue.number}`, onclick: () => send("/api/cue/remove", { id: cue.id }) }, icon("trash")))));
    };
    const loop = el("input", { type: "checkbox", checked: data.loop });
    loop.addEventListener("change", () => send("/api/cues/set", { changes: { loop: loop.checked } }));
    const keep = el("button", { disabled: !data.cues.length, title: "The cues from first to last as a recording, to play back or render to video. A cue that waits for Go is held five seconds.", onclick: busy(null, async () => {
      const made = await api("/api/cues/export", { json: { name, hold: 5 } });
      said.replaceChildren(notice(`Saved ${clock(made.seconds)} as ${made.name.replace(/\.dmxrec$/, "")}. It is under Recordings, where it can be rendered to video.`, "ok"));
    }, said) }, "Save as Recording");

    const sceneRow = (scene) => el("div", { class: "entry entry-head" },
      typed(scene.name, `${scene.name}: name`, "mid", (box) => send("/api/scene/set", { id: scene.id, changes: { name: box.value } })),
      el("span", { class: "muted small-text" }, `${scene.from} · ${plural(scene.universes, "universe")}`),
      scene.trouble ? el("span", { class: "badge bad" }, "Levels Missing") : null,
      el("span", { class: "grow" }),
      el("span", { class: "faint small-text" }, scene.used.length ? `Cue ${scene.used.join(", ")}` : "Not used"),
      el("button", { class: "small", disabled: !data.live, title: data.live ? "Replaces its levels with the look the console is sending now" : "Openviz is not receiving the console's DMX",
        onclick: () => send("/api/scene/set", { id: scene.id, changes: { kind: "live" } }, { done: `${scene.name} now holds the console's look.` }) }, "Update from Console"),
      el("button", { class: "small subtle danger icon-only", "aria-label": `Remove ${scene.name}`, onclick: () => send("/api/scene/remove", { id: scene.id }) }, icon("trash")));

    const DAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const eventRow = (event) => {
      const change = (changes, options) => send("/api/schedule/set", { id: event.id, changes }, options);
      const at = el("input", { type: "time", value: event.time, "aria-label": "Time of day" });
      at.addEventListener("change", () => { if (at.value) change({ time: at.value }, { quiet: true }); });
      const offset = el("input", { type: "number", class: "narrow", step: "5", min: "-720", max: "720", value: String(event.offset), "aria-label": `Minutes after ${event.sun}, negative for before` });
      offset.addEventListener("change", () => change({ offset: Math.round(Number(offset.value)) || 0 }));
      const day = (key, label) => { const box = el("input", { type: "date", value: event[key], "aria-label": label }); box.addEventListener("change", () => change({ [key]: box.value }, { quiet: true })); return el("label", { class: "beside" }, el("span", {}, label), box); };
      return el("div", { class: "entry" }, el("div", { class: "fields" },
        el("button", { class: "switch", role: "switch", "aria-checked": String(event.on), "aria-label": `${event.time} on`, onclick: () => change({ on: !event.on }) }),
        el("select", { "aria-label": "When", onchange: (pick) => change({ sun: pick.target.value }) }, [["", "At"], ["sunrise", "Sunrise"], ["sunset", "Sunset"]].map(([value, label]) => el("option", { value, selected: value === event.sun }, label))),
        event.sun ? el("label", { class: "beside" }, offset, el("span", {}, data.sun[event.sun] ? `min · ${data.sun[event.sun]} today` : "min")) : at,
        el("div", { class: "seg", role: "group", "aria-label": "Days" }, DAY.map((day, index) => el("button", { class: event.days.includes(index) ? "on" : "", "aria-pressed": String(event.days.includes(index)),
          onclick: () => change({ days: event.days.includes(index) ? event.days.filter((other) => other !== index) : [...event.days, index] }) }, day))),
        el("select", { "aria-label": "What happens", onchange: (pick) => change({ action: pick.target.value }) },
          el("option", { value: "start", selected: event.action === "start" }, "Start Cues"), el("option", { value: "play", selected: event.action === "play" }, "Play Timeline"), el("option", { value: "release", selected: event.action === "release" }, "Release Cues")),
        event.action !== "start" ? null : el("select", { "aria-label": "From which cue", onchange: (pick) => change({ cue: pick.target.value }) }, el("option", { value: "" }, "From the First Cue"),
          data.cues.map((cue) => el("option", { value: cue.id, selected: cue.id === event.cue }, `From Cue ${cue.number} ${cueName(cue, data.scenes)}`))),
        el("select", { "aria-label": "Every week or between dates", onchange: (pick) => {
          const later = (days) => { const date = new Date(Date.now() + days * 86400000); return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`; };
          change(pick.target.value ? { from: later(0), to: later(30) } : { from: "", to: "" });
        } }, el("option", { value: "" }, "Every Week"), el("option", { value: "dates", selected: !!(event.from || event.to) }, "Between Dates")),
        event.from || event.to ? el("span", { class: "badges" }, day("from", "From"), day("to", "Until")) : null,
        el("span", { class: "grow" }),
        el("button", { class: "small subtle danger icon-only", "aria-label": `Remove ${event.time}`, onclick: () => send("/api/schedule/remove", { id: event.id }) }, icon("trash"))));
    };
    const sunPlace = () => {
      const place = data.sun.place || ["", ""], told = el("div");
      const boxes = ["Latitude", "Longitude"].map((label, index) => el("input", { type: "text", class: "narrow", inputmode: "decimal", value: String(place[index]), "aria-label": label, placeholder: ["34.05", "-118.24"][index], autocomplete: "off" }));
      const keep = async () => {
        const values = boxes.map((box) => box.value.trim() ? Number(box.value.replace(",", ".")) : null);
        if (values.some((value) => Number.isNaN(value))) return put(told, notice("Enter degrees, such as 34.05 and -118.24.", "error"));
        try { await api("/api/settings", { json: { latitude: values[0], longitude: values[1] } }); if (values.every((value) => value !== null)) draw(await api(`/api/show/cues?name=${encodeURIComponent(name)}`)); } catch (error) { put(told, notice(error.message, "error")); }
      };
      boxes.forEach((box) => box.addEventListener("change", keep));
      return [el("div", { class: "fields" }, field2("Latitude", boxes[0]), field2("Longitude", boxes[1]), el("span", { class: "muted small-text" }, "Where the show is, in degrees; south and west are negative. Kept on this computer.")),
        !data.sun.place ? notice("Enter where the show is, or times that go by the sun do nothing.", "warn") : !data.sun.sunset ? notice("The sun does not rise or does not set there today.", "info") : null, told];
    };
    const last = data.scheduled && data.scheduled.show === name ? data.scheduled : null;

    put(panel,
      el("div", { class: "card" }, el("div", { class: "card-body" }, el("div", { class: "toolbar", "aria-live": "polite" }, status, back, go, release), grade.node)),
      said,
      el("div", { class: "card" },
        el("div", { class: "card-head" }, el("div", { class: "grow" }, el("h3", {}, "Cue List"), el("div", { class: "sub" }, "Each cue brings a scene in. Cues run in the order of their numbers.")),
          el("label", { class: "check small-text" }, loop, "Start Over after the Last Cue"), keep, addCue),
        data.cues.length ? el("div", { class: "card-body" }, el("div", { class: "tablewrap" }, el("table", { class: "select cues" },
          el("thead", {}, el("tr", {}, ["Cue", "Name", "Scene", "Fade (s)", "Effect", "Next Cue", ""].map((head) => el("th", {}, head)))), el("tbody", {}, data.cues.map(cueRow)))))
          : el("div", { class: "card-body" }, el("p", { class: "muted" }, data.live ? "No cues yet. Set a look on the console, then Add Cue, New Scene: Capture from Console; and again for each look." : "No cues yet. Add Cue makes one from the rig, a recording, or the console while it is sending."))),
      el("div", { class: "card" },
        el("div", { class: "card-head" }, el("div", { class: "grow" }, el("h3", {}, "Scenes"), el("div", { class: "sub" }, "Looks of the whole rig, kept with the show.")), menuButton([icon("plus"), "Add Scene"], sceneItems(addScene), { wide: true })),
        data.scenes.length ? data.scenes.map(sceneRow) : el("div", { class: "card-body" }, el("p", { class: "muted" }, "No scenes yet."))),
      tape.card,
      el("div", { class: "card" },
        el("div", { class: "card-head" }, el("div", { class: "grow" }, el("h3", {}, "Schedule"), el("div", { class: "sub" }, "Times at which the cues start or are released by themselves, while Openviz is open. The show is opened first if it is not being watched.")),
          el("button", { onclick: () => send("/api/schedule/add", { event: { time: "19:30" } }) }, icon("plus"), "Add Time")),
        last ? el("div", { class: "card-body" }, notice(`${last.time}: ${last.trouble || last.said.startsWith("timeline") ? last.said : `cues ${last.said}`}.`, last.trouble ? "error" : "ok")) : null,
        data.schedule.some((event) => event.sun) ? el("div", { class: "card-body" }, sunPlace()) : null,
        data.schedule.length ? data.schedule.map(eventRow) : el("div", { class: "card-body" }, el("p", { class: "muted" }, "Nothing scheduled."))),
      el("details", { class: "how" }, el("summary", {}, "How cues run"),
        el("p", {}, el("b", {}, "Fades. "), "Intensity, position, colour mixing, zoom and focus run from one scene to the next over the cue's fade; gobo and colour wheels, shutters and control channels jump as it begins, as on a console."),
        el("p", {}, el("b", {}, "Effects. "), "Ready-made ones move round the look of the cue's scene: circles, sweeps, a rainbow, chases, up to six at a time, for the whole rig, a group or a fixture type. Each fixture follows a little after the one before it, and the pixels of a bar after each other. Two looks make an effect as well: blue and red that run through each other, say. Effects go on until the next cue, and play on the timeline, in recordings and in rendered videos too."),
        el("p", {}, el("b", {}, "The console. "), "While cues run, the console's DMX is still shown under DMX Input but does not reach the visualizer. Release fades the dimmers out over two seconds and lets it through again."),
        el("p", {}, el("b", {}, "Where it goes. "), "Cues are sent to the visualizer on this computer, and to the real rig only while DMX Output is on. It is off whenever Openviz starts. ", el("button", { class: "link", onclick: () => go_("output") }, "DMX Output")),
        el("p", {}, el("b", {}, "Master and blackout. "), "Both work on every fixture's intensity, whatever cue is in, in the visualizer and on the rig alike. A fixture without a dimmer is dimmed by its colours."),
        el("p", {}, el("b", {}, "From a control surface. "), "OSC /openviz/cue/go, /openviz/cue/back and /openviz/cue/release, and /openviz/cue with a cue's number (Connections, Receive OSC). /openviz/timeline/play, /pause and /stop work the timeline."),
        el("p", {}, el("b", {}, "The timeline. "), "A mark brings its cue in over the cue's own fade; what a cue waits for in the list does not count there. Moved to any place, the timeline shows the look of that moment. The sound is heard on this computer.")));
    tape.draw();
    show(data.run);
  };
  gather(api(`/api/show/cues?name=${encodeURIComponent(name)}`)).then((answer) => { draw(answer); poll(true); }).catch((error) => put(panel, notice(error.message, "error")));
  return panel;
}

// ------------------------------------------------------------------------------------- control

// A show's control panel, its buttons, switches and faders, and its rules: what happens by itself when
// something else does. The panel works here, and on phones and tablets (Connections, Remote Panel).
let controlEditing = false;
function controlPanel(name) {
  const panel = el("div", { class: "stack control-page" }, el("p", { class: "muted" }, "Loading controls…"));
  const said = el("div");
  let data = null;
  let timer = null;
  let holding = null;    // the fader the mouse is on
  const pads = {};
  const redraw = (answer) => { draw(answer); if (!panel.isConnected) loadShows(); };
  const send = async (path, body, options = {}) => {
    try {
      const answer = await api(path, { json: Object.assign({ name }, body) });
      said.replaceChildren();
      if (options.quiet) data = answer; else redraw(answer);
      return answer;
    } catch (error) { said.replaceChildren(notice(error.message, "error")); return null; }
  };
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
  const typed = (value, label, kind, change, more = {}) => {
    const box = el("input", Object.assign({ type: "text", class: kind, value, "aria-label": label, autocomplete: "off" }, more));
    box.addEventListener("change", () => change(box));
    return box;
  };
  const asNumber = (box, what) => {
    const value = Number(box.value.trim().replace(",", ".").replace("%", ""));
    if (!box.value.trim() || !Number.isFinite(value)) { said.replaceChildren(notice(`${what} is a number.`, "error")); return null; }
    return value;
  };
  const pick = (label, options, value, change) => el("select", { "aria-label": label, onchange: (event) => change(event.target.value) },
    options.some(([key]) => key === value) ? null : el("option", { value, selected: true, disabled: true }, value === "" ? "Choose…" : "(no longer there)"),
    options.map(([key, text]) => el("option", { value: key, selected: key === value }, text)));
  const action = (key) => data.actions.find((entry) => entry.key === key);

  // The panel at work.
  const follow = (state) => {
    for (const [id, pad] of Object.entries(pads)) pad.follow(state.controls[id]);
  };
  const press = async (id, level) => {
    try { follow(await api("/api/control/press", { json: { name, id, level } })); said.replaceChildren(); }
    catch (error) { said.replaceChildren(notice(error.message, "error")); }
  };
  const poll = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (!panel.isConnected) return;
      try { const state = await api(`/api/control/state?name=${encodeURIComponent(name)}`); follow(state); showLog(state.log); } catch (error) { /* busy: look again */ }
      if (panel.isConnected) poll();
    }, 1000);
  };
  const log = el("div");
  const ruleName = (id) => { if (id === "timeline") return "Timeline"; const rule = data.rules.find((row) => row.id === id); return rule ? rule.name || summary(rule) : "A removed rule"; };
  const showLog = (rows) => put(log, !rows.length ? el("p", { class: "muted small-text" }, "No rule has done anything yet.") : el("table", {}, el("tbody", {}, rows.map((row) =>
    el("tr", {}, el("td", { class: "num" }, row.at), el("td", {}, ruleName(row.rule)), el("td", {}, row.action), el("td", { class: row.result === "done" ? "muted" : "bad" }, row.result === "done" ? "Done" : row.result[0].toUpperCase() + row.result.slice(1)))))));
  const pad = (row) => {
    const label = row.label || action(row.action).label;
    if (row.kind === "fader") {
      const output = el("output", {}, "");
      const slide = el("input", { type: "range", min: "0", max: "100", step: "1", "aria-label": label });
      let last = 0, waiting = null;
      const give = () => { last = Date.now(); waiting = null; press(row.id, Number(slide.value) / 100); };
      slide.addEventListener("input", () => { holding = row.id; output.textContent = `${slide.value}%`; if (!waiting) waiting = setTimeout(give, Math.max(0, 100 - (Date.now() - last))); });
      slide.addEventListener("change", () => { clearTimeout(waiting); give(); setTimeout(() => { holding = null; }, 400); });
      const node = el("div", { class: `pad fader ${row.colour}` }, el("div", { class: "pad-head" }, el("span", {}, label), output), slide);
      node.follow = (level) => { if (holding !== row.id) { slide.value = Math.round((level || 0) * 100); output.textContent = `${slide.value}%`; } };
      return node;
    }
    const node = el("button", { class: `pad ${row.colour}`, onclick: () => press(row.id) }, label);
    node.follow = (on) => { node.classList.toggle("on", on === true); node.setAttribute("aria-pressed", String(on === true)); };
    return node;
  };

  // What an action does, and to what: for a control or for one of a rule's.
  const actionFields = (row, label, kinds, change) => {
    const groups = [...new Set(data.actions.map((entry) => entry.group))];
    const what = el("select", { "aria-label": `${label}: what it does`, onchange: (event) => change({ action: event.target.value, value: "" }) }, groups.map((group) => {
      const mine = data.actions.filter((entry) => entry.group === group && kinds.includes(entry.kind));
      return !mine.length ? null : el("optgroup", { label: group }, mine.map((entry) => el("option", { value: entry.key, selected: entry.key === row.action }, entry.label)));
    }));
    const names = action(row.action).names;
    const out = [field("Action", what)];
    if (names === "view") {
      const stored = data.choices.view;
      out.push(field("View", pick(`${label}: view`, [["0", "Start View"], ...[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => [String(n), `${n}${stored.includes(n) ? "" : " (not stored)"}`]), ["top", "From Above"], ["front", "From the House"], ["side", "From Stage Left"]], row.value, (value) => change({ value }))));
    } else if (names === "size") {
      out.push(field("Size", pick(`${label}: size`, [["", "As on Screen"], ["3840x2160", "4K"], ["7680x4320", "8K"]], row.value, (value) => change({ value }))));
    } else if (names === "follow") {
      out.push(followFields(row.value, label, data.choices.follow, (value) => change({ value }), true));
    } else if (["cue", "group", "layer"].includes(names)) {
      out.push(field({ cue: "Cue", group: "Group", layer: "Layer" }[names], pick(`${label}: ${names}`, data.choices[names].map((entry) => [entry.value, entry.label || "(unnamed)"]), row.value, (value) => change({ value }))));
    } else if (names === "osc") {
      out.push(field("Send To", typed(row.value.to, `${label}: address and port`, "mid", (box) => change({ value: { ...row.value, to: box.value.trim() } }), { placeholder: "192.168.1.20:9000" })),
        field("OSC Address", typed(row.value.address, `${label}: OSC address`, "mid", (box) => change({ value: { ...row.value, address: box.value.trim() } }), { placeholder: "/stage/light" })));
    } else if (names === "screen") {
      const key = `${row.value.screen}\u0000${row.value.section === null ? "" : row.value.section}`;
      out.push(field("Screen", pick(`${label}: screen`, data.choices.screen.map((entry) => [`${entry.id}\u0000${entry.section === null ? "" : entry.section}`, entry.name]), row.value.screen ? key : "", (chosen) => {
        const [screen, section] = chosen.split("\u0000");
        change({ value: { ...row.value, screen, section: section === "" ? null : Number(section) } });
      })), field("Shows", pick(`${label}: what the screen shows`, [["pattern", "Test Pattern"], ["picture", "Picture"], ["film", "Video File"], ["ndi", "NDI Stream"], ["citp", "Media Server (CITP)"], ["view", "Camera on Stage"], ["off", "Off"]], row.value.source,
        (source) => change({ value: { ...row.value, source, value: "" } }))));
      if (["picture", "film"].includes(row.value.source)) {
        out.push(field("File", el("span", { class: "badges" }, typed(row.value.value, `${label}: file`, "mid", (box) => change({ value: { ...row.value, value: box.value.trim() } }), { placeholder: "Full path of the file" }),
          el("button", { onclick: busy(null, async () => { const chosen = await api("/api/screen/choose", { json: { kind: row.value.source } }); if (chosen.path) await change({ value: { ...row.value, value: chosen.path } }); }, said) }, "Browse…"))));
      } else if (row.value.source === "view") {
        out.push(cameraFields(row.value, label, null, (chosen) => change({ value: { ...row.value, ...chosen } }), data.choices.follow));
      } else if (isStream(row.value.source)) {
        out.push(field("Stream", typed(row.value.value, `${label}: stream`, "mid", (box) => change({ value: { ...row.value, value: box.value.trim() } }), { placeholder: STREAMS[row.value.source].placeholder })));
      }
    }
    return out;
  };
  const levelField = (row, label, change) => field("Level (%)", typed(String(Math.round(row.level * 100)), `${label}: level, percent`, "narrow", (box) => { const value = asNumber(box, "A level"); if (value !== null) change({ level: value / 100 }); }, { inputmode: "numeric" }));

  const COLOURS = { "": "None", red: "Red", amber: "Amber", green: "Green", blue: "Blue", violet: "Violet" };
  const KINDS = { button: ["press", "switch", "level"], switch: ["switch", "level"], fader: ["level"] };
  const controlRow = (row, index) => {
    const label = row.label || action(row.action).label;
    const change = (changes) => send("/api/control/set", { id: row.id, changes });
    const usual = { button: "view", switch: "projection", fader: "haze" };
    return el("div", { class: "entry" },
      el("div", { class: "entry-head" }, el("span", { class: "badge" }, row.kind[0].toUpperCase() + row.kind.slice(1)), el("span", { class: "grow" }),
        el("button", { class: "small", disabled: index === 0, onclick: () => send("/api/control/move", { id: row.id, by: -1 }) }, "Earlier"),
        el("button", { class: "small", disabled: index === data.controls.length - 1, onclick: () => send("/api/control/move", { id: row.id, by: 1 }) }, "Later"),
        el("button", { class: "small subtle danger", onclick: () => send("/api/control/remove", { id: row.id }) }, icon("trash"), "Remove")),
      el("div", { class: "fields" },
        field("Label", typed(row.label, `${label}: label`, "mid", (box) => change({ label: box.value.trim() }), { placeholder: action(row.action).label })),
        field("Type", pick(`${label}: type`, [["button", "Button"], ["switch", "Switch"], ["fader", "Fader"]], row.kind, (kind) => change(KINDS[kind].includes(action(row.action).kind) && !(kind === "switch" && action(row.action).kind === "level" && row.action !== "osc") ? { kind } : { kind, action: usual[kind], value: "" }))),
        actionFields(row, label, row.kind === "switch" ? ["switch"].concat(row.action === "osc" ? ["level"] : []) : KINDS[row.kind], change),
        row.kind === "button" && action(row.action).kind === "level" ? levelField(row, label, change) : null,
        field("Colour", pick(`${label}: colour`, Object.entries(COLOURS), row.colour, (colour) => change({ colour })))));
  };

  // Rules in words, for the log and for a rule without a name.
  const midiName = (when) => ({ note: "note", cc: "controller", program: "program", bend: "pitch bend" }[when.message]) + (when.message === "bend" ? "" : ` ${when.number}`) + (when.channel ? `, channel ${when.channel}` : "");
  const summary = (rule) => {
    const when = rule.when;
    const at = `${when.universe}.${String(when.slot).padStart(3, "0")}`;
    const cue = data.choices.cue.find((entry) => entry.value === when.cue);
    return { dmx: () => `DMX ${at} ${when.edge === "above" ? "reaches" : "falls below"} ${when.level}`, fader: () => `Follow DMX ${at}`, osc: () => `OSC ${when.address || "(no address)"}`, cue: () => `Cue ${cue ? cue.label : "(not chosen)"} starts`,
      midi: () => `MIDI ${midiName(when)} ${when.edge}`, midi_fader: () => `MIDI ${midiName(when)} fader`,
      opened: () => "Show opened", tracker: () => `Tracker ${when.tracker} ${when.edge} an area` }[when.kind]();
  };
  const ruleRow = (rule) => {
    const label = rule.name || summary(rule);
    const when = rule.when;
    const change = (changes) => send("/api/rule/set", { id: rule.id, changes });
    const setWhen = (changes) => change({ when: { ...when, ...changes } });
    const number = (key, text, more = {}) => field(text, typed(String(when[key]), `${label}: ${text}`, "narrow", (box) => { const value = asNumber(box, text); if (value !== null) setWhen({ [key]: value }); }, Object.assign({ inputmode: "decimal" }, more)));
    const learn = el("button", { title: "Move the fader or press the key on the console, and its address is filled in", disabled: !data.hears_dmx }, "Learn");
    learn.addEventListener("click", busy(learn, async () => {
      said.replaceChildren(notice("Move the fader or press the key on the console now…", "info"));
      const answer = await api("/api/rule/learn", { json: {} });
      if (answer.learned) await setWhen(answer.learned);
      else said.replaceChildren(notice("No level moved far enough within ten seconds.", "error"));
    }, said));
    const learnMidi = el("button", { title: "Press the button or move the fader on the controller, and it is filled in", disabled: !data.hears_midi }, "Learn");
    learnMidi.addEventListener("click", busy(learnMidi, async () => {
      said.replaceChildren(notice(when.kind === "midi" ? "Press the button on the controller now…" : "Move the fader on the controller now…", "info"));
      const answer = await api("/api/rule/learn", { json: { kind: when.kind } });
      if (answer.learned) await setWhen(answer.learned);
      else said.replaceChildren(notice("Nothing came in from a controller within ten seconds.", "error"));
    }, said));
    const midiFields = () => [
      field("Message", pick(`${label}: message`, when.kind === "midi" ? [["note", "Note"], ["cc", "Controller"], ["program", "Program Change"]] : [["cc", "Controller"], ["bend", "Pitch Bend"]], when.message, (message) => setWhen({ message }))),
      when.message === "bend" ? null : number("number", "Number"),
      field("Channel", pick(`${label}: channel`, [["0", "Any"], ...[...Array(16)].map((_, n) => [String(n + 1), String(n + 1)])], String(when.channel), (channel) => setWhen({ channel: Number(channel) }))), field("", learnMidi)];
    const waits = {
      midi: () => [...midiFields(), when.message === "program" ? null : field("Is", pick(`${label}: pressed or released`, [["pressed", "Pressed"], ["released", "Released"]], when.edge, (edge) => setWhen({ edge })))],
      midi_fader: () => midiFields(),
      dmx: () => [number("universe", "Universe"), number("slot", "Address"), field("", learn), field("Is", pick(`${label}: from which side`, [["above", "Reaches"], ["below", "Falls Below"]], when.edge, (edge) => setWhen({ edge }))), number("level", "Level (1–255)")],
      fader: () => [number("universe", "Universe"), number("slot", "Address"), field("", learn)],
      osc: () => [field("OSC Address", typed(when.address, `${label}: OSC address`, "mid", (box) => setWhen({ address: box.value.trim() }), { placeholder: "/stage/flash" }))],
      cue: () => [field("Cue", pick(`${label}: cue`, data.choices.cue.map((entry) => [entry.value, entry.label]), when.cue, (cue) => setWhen({ cue })))],
      opened: () => [],
      tracker: () => [number("tracker", "Tracker"), field("It", pick(`${label}: enters or leaves`, [["enters", "Enters"], ["leaves", "Leaves"]], when.edge, (edge) => setWhen({ edge }))), number("x0", "X from (m)"), number("x1", "X to (m)"), number("y0", "Y from (m)"), number("y1", "Y to (m)")],
    }[when.kind]();
    // What has to be so as well for the rule to go off.
    const conditions = rule.only.map((row, index) => {
      const name = `${label}, condition ${index + 1}`, setOnly = (changes) => change({ only: rule.only.map((other, at) => at === index ? { ...other, ...changes } : other) });
      const box = (key, text) => field(text, typed(String(row[key]), `${name}: ${text}`, "narrow", (input) => { const value = asNumber(input, text); if (value !== null) setOnly({ [key]: value }); }, { inputmode: "decimal" }));
      return el("div", { class: "fields deed" }, row.kind === "dmx"
        ? [box("universe", "Only While Universe"), box("slot", "Address"), field("Is", pick(`${name}: at least or below`, [["from", "At Least"], ["below", "Below"]], row.is, (is) => setOnly({ is }))), box("level", "Level (1–255)")]
        : [field("Only While", pick(`${name}: cue`, [["", "Any Cue"], ...data.choices.cue.map((entry) => [entry.value, entry.label])], row.cue, (cue) => setOnly({ cue }))), field("Is", pick(`${name}: in or not`, [["in", "Running"], ["out", "Not Running"]], row.is, (is) => setOnly({ is })))],
      el("button", { class: "small subtle danger icon-only", "aria-label": `Remove condition ${index + 1}`, onclick: () => change({ only: rule.only.filter((other, at) => at !== index) }) }, icon("trash")));
    });
    const addOnly = (row) => change({ only: [...rule.only, row] });
    const follows = when.kind === "fader" || when.kind === "midi_fader";
    const kinds = follows ? ["level"] : ["press", "switch", "level"];
    const deeds = rule.then.map((deed, index) => {
      const setDeed = (changes) => change({ then: rule.then.map((other, at) => at === index ? { ...other, ...changes } : other) });
      const kind = action(deed.action).kind;
      return el("div", { class: "fields deed" }, actionFields(deed, `${label}, action ${index + 1}`, kinds, setDeed),
        kind === "level" && !follows ? levelField(deed, `${label}, action ${index + 1}`, setDeed) : null,
        kind === "switch" ? field("Set To", pick(`${label}, action ${index + 1}: on or off`, [["on", "On"], ["off", "Off"]], deed.level >= 0.5 ? "on" : "off", (to) => setDeed({ level: to === "on" ? 1 : 0 }))) : null,
        follows ? null : field("After (s)", typed(String(deed.after), `${label}, action ${index + 1}: seconds after`, "narrow", (box) => { const value = asNumber(box, "A wait"); if (value !== null) setDeed({ after: value }); }, { inputmode: "decimal" })),
        el("button", { class: "small subtle danger icon-only", "aria-label": `Remove action ${index + 1}`, onclick: () => change({ then: rule.then.filter((other, at) => at !== index) }) }, icon("trash")));
    });
    return el("div", { class: "entry" },
      el("div", { class: "entry-head" },
        el("button", { class: "switch", role: "switch", "aria-checked": String(rule.on), "aria-label": `${label} on`, onclick: () => change({ on: !rule.on }) }),
        el("span", { class: "badge" }, { dmx: "DMX Level", fader: "DMX Fader", osc: "OSC Message", cue: "Cue Starts", opened: "Show Opened", tracker: "Tracker", midi: "MIDI Button", midi_fader: "MIDI Fader" }[when.kind]),
        typed(rule.name, `${label}: name`, "rule-name", (box) => change({ name: box.value.trim() }), { placeholder: summary(rule) }), el("span", { class: "grow" }),
        rule.only.length >= 4 ? null : menuButton([icon("plus"), "Add Condition"], [
          { label: "DMX Level", hint: "Only while an address on the console is up, or down", run: () => addOnly({ kind: "dmx" }) },
          { label: "Cue", hint: "Only while a cue is running, or not", run: () => addOnly({ kind: "cue" }) }], { class: "small", wide: true }),
        el("button", { class: "small", disabled: rule.then.length >= 8, onclick: () => change({ then: [...rule.then, follows ? { action: "haze" } : { action: "view", value: "1" }] }) }, icon("plus"), "Add Action"),
        el("button", { class: "small subtle danger", onclick: () => send("/api/rule/remove", { id: rule.id }) }, icon("trash"), "Remove")),
      waits.length ? el("div", { class: "fields" }, waits) : null, conditions,
      deeds.length ? deeds : el("p", { class: "muted small-text" }, "Does nothing yet: use Add Action."));
  };

  const draw = (answer) => {
    data = answer;
    for (const id of Object.keys(pads)) delete pads[id];
    for (const row of data.controls) pads[row.id] = pad(row);
    const add = (control) => { controlEditing = true; send("/api/control/add", { control }); };
    const addRule = (when, then) => send("/api/rule/add", { rule: { when, then } });
    const needs = (kind) => data.rules.some((rule) => rule.on && [rule.when, ...rule.only.filter((row) => row.kind === "dmx")].some((row) => kind.includes(row.kind)));
    const toConnections = (text) => el("button", { class: "link", onclick: () => go("connections") }, text);
    put(panel, said,
      el("div", { class: "card" },
        el("div", { class: "card-head" }, el("div", { class: "grow" }, el("h3", {}, "Control Panel"), el("div", { class: "sub" }, data.watching ? "Works on the open show, here and on phones and tablets." : "Views, pictures and recording work once the show is open with Watch Live.")),
          el("button", { onclick: () => go("connections") }, "Phones and Tablets…"),
          data.controls.length ? el("button", { "aria-pressed": String(controlEditing), onclick: () => { controlEditing = !controlEditing; draw(data); } }, controlEditing ? "Done" : "Edit") : null,
          menuButton([icon("plus"), "Add Control"], [
            { label: "Button", hint: "Shows a view, starts a cue, takes a picture…", run: () => add({ kind: "button", action: "view", value: "1" }) },
            { label: "Switch", hint: "Turns something on and off", run: () => add({ kind: "switch", action: "projection" }) },
            { label: "Fader", hint: "Sets a level: haze, exposure, work light, OSC", run: () => add({ kind: "fader", action: "haze" }) },
            data.choices.cue.length ? "-" : null,
            data.choices.cue.length ? { label: "Buttons for Go, Back and Release", hint: "The three a cue list needs", run: async () => {
              controlEditing = false;
              for (const [act, label, colour] of [["cue_go", "Go", "green"], ["cue_back", "Back", ""], ["cue_release", "Release", "red"]]) await send("/api/control/add", { control: { kind: "button", action: act, label, colour } });
            } } : null], { class: "primary", wide: true })),
        el("div", { class: "card-body" }, data.controls.length ? el("div", { class: "pads" }, data.controls.map((row) => pads[row.id])) : el("p", { class: "muted" }, "No controls yet. Add buttons and faders for what you reach for during this show.")),
        controlEditing ? data.controls.map(controlRow) : null),
      el("div", { class: "card" },
        el("div", { class: "card-head" }, el("div", { class: "grow" }, el("h3", {}, "Rules"), el("div", { class: "sub" }, "What happens by itself while the show is watched or its cues run.")),
          menuButton([icon("plus"), "Add Rule"], [
            { label: "DMX Level", hint: "A fader or key on the console reaches a level", run: () => addRule({ kind: "dmx", universe: 1, slot: 1 }, [{ action: "view", value: "1" }]) },
            { label: "DMX Fader", hint: "A fader on the console sets a level here", run: () => addRule({ kind: "fader", universe: 1, slot: 1 }, [{ action: "haze" }]) },
            { label: "MIDI Button", hint: "A note, button or program of a MIDI controller", run: () => addRule({ kind: "midi", number: 60 }, [{ action: "view", value: "1" }]) },
            { label: "MIDI Fader", hint: "A fader or knob of a MIDI controller sets a level here", run: () => addRule({ kind: "midi_fader", number: 7 }, [{ action: "haze" }]) },
            { label: "Cue Starts", hint: "One of this show's cues", disabled: !data.choices.cue.length, run: () => addRule({ kind: "cue", cue: data.choices.cue[0].value }, [{ action: "view", value: "1" }]) },
            { label: "Show Opened", hint: "The visualizer has the show on stage", run: () => addRule({ kind: "opened" }, [{ action: "view", value: "1" }]) },
            { label: "OSC Message", hint: "An address of your own", run: () => addRule({ kind: "osc", address: "" }, [{ action: "view", value: "1" }]) },
            { label: "Tracker in an Area", hint: "A performer steps into a place on stage (PosiStageNet)", run: () => addRule({ kind: "tracker", tracker: 1 }, [{ action: "view", value: "1" }]) }], { wide: true })),
        needs(["dmx", "fader"]) && !data.hears_dmx ? el("div", { class: "card-body" }, notice("Openviz is not receiving the console's DMX, so rules that wait for it do nothing. ", "info", el("button", { class: "link", onclick: () => go("dmx") }, "DMX Input"))) : null,
        needs(["midi", "midi_fader"]) && !data.hears_midi ? el("div", { class: "card-body" }, notice("Receive MIDI is off, so rules that wait for a MIDI controller do nothing. ", "info", toConnections("Connections"))) : null,
        needs(["osc"]) && !data.hears_osc ? el("div", { class: "card-body" }, notice("Receive OSC is off, so rules that wait for a message do nothing. ", "info", toConnections("Connections"))) : null,
        needs(["tracker"]) && !data.hears_trackers ? el("div", { class: "card-body" }, notice("PosiStageNet is off, so rules that wait for a tracker do nothing. ", "info", toConnections("Connections"))) : null,
        data.rules.length ? data.rules.map(ruleRow) : el("div", { class: "card-body" }, el("p", { class: "muted" }, "No rules yet. A rule can have a console fader set the haze, show a view when a cue starts, or start a cue when a performer steps into the light.")),
        data.rules.length ? el("div", { class: "card-body" }, el("details", { class: "how" }, el("summary", {}, "What rules did last"), log)) : null),
      el("details", { class: "how" }, el("summary", {}, "How controls and rules work"),
        el("p", {}, el("b", {}, "Controls. "), "A button does its action; one for something that is on or off turns it over, and one for a level sets it. A switch and a fader show how things stand and follow when they are changed elsewhere."),
        el("p", {}, el("b", {}, "Console faders and keys. "), "Patch a spare dimmer on the console at an address nothing else uses and give the rule that address, or use Learn and move it. A level that is up already when the show opens counts as nothing new; a fader is taken up where it stands."),
        el("p", {}, el("b", {}, "MIDI controllers. "), "Switch on Receive MIDI under Connections, then add the rule and use Learn. Buttons send notes or controllers; most faders send controllers, motor faders pitch bend."),
        el("p", {}, el("b", {}, "Conditions. "), "A rule with conditions goes off only if all of them hold at that moment. One that follows a fader stands still while they do not, and takes the fader up again when it next moves."),
        el("p", {}, el("b", {}, "Several actions. "), "Each can wait some seconds. A rule that sets itself off is stopped after forty actions a second."),
        el("p", {}, el("b", {}, "Areas on stage. "), "In metres: X runs toward stage left, Y upstage, 0, 0 the centre of the rig.")));
    follow(data.state);
    showLog(data.log);
  };
  gather(api(`/api/show/control?name=${encodeURIComponent(name)}`)).then((answer) => { draw(answer); poll(); }).catch((error) => put(panel, notice(error.message, "error")));
  return panel;
}

// ------------------------------------------------------------------------------------- layers

// The layers and classes of a show, each with a box for "visible". What is not visible is left
// out of the visualizer and the Unreal Editor alike, and a show that is open takes it up at once.
function layersPanel(row) {
  const hidden = { layers: new Set(row.hidden.layers), classes: new Set(row.hidden.classes) };
  const status = el("div");
  const send = async () => {
    try {
      await api("/api/show/hidden", { json: { name: row.name, layers: [...hidden.layers], classes: [...hidden.classes] } });
      row.hidden = { layers: [...hidden.layers], classes: [...hidden.classes] };
      status.replaceChildren(notice("Saved. A show that is open picks this up immediately.", "ok"));
    } catch (error) { status.replaceChildren(notice(error.message, "error")); }
  };
  const list = (title, key, entries) => !entries.length ? null : el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", {}, title), el("span", { class: "sub" }, `${entries.length - entries.filter((entry) => hidden[key].has(entry.name)).length} of ${entries.length} visible`)),
    entries.map((entry) => {
      const box = el("input", { type: "checkbox", checked: !hidden[key].has(entry.name), "aria-label": `${entry.name || "Unnamed"} visible` });
      box.addEventListener("change", () => { if (box.checked) hidden[key].delete(entry.name); else hidden[key].add(entry.name); send(); });
      const holds = [entry.fixtures ? plural(entry.fixtures, "fixture") : "", entry.pieces ? plural(entry.pieces, "set piece") : ""].filter(Boolean).join(", ");
      return el("label", { class: "entry entry-head check" }, box, el("span", { class: "name" }, entry.name || "(unnamed)"), el("span", { class: "grow" }), el("span", { class: "muted small-text" }, holds));
    }));
  // Groups made in the Patch tab: shown or hidden in the visualizer, renamed, selected, removed.
  const groupAct = async (path, body, text) => {
    try { await api(path, { json: Object.assign({ name: row.name }, body) }); status.replaceChildren(text ? notice(text, "ok") : ""); loadShows(); }
    catch (error) { status.replaceChildren(notice(error.message, "error")); }
  };
  const groups = row.groups || [];
  const groupCard = el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", {}, "Groups"), el("span", { class: "sub" }, groups.length ? `${groups.length - groups.filter((g) => g.hidden).length} of ${groups.length} visible` : "")),
    groups.length ? groups.map((group) => {
      const box = el("input", { type: "checkbox", checked: !group.hidden, "aria-label": `${group.name} visible` });
      box.addEventListener("change", () => groupAct("/api/group/set", { id: group.id, changes: { hidden: !box.checked } }, "Saved. A show that is open picks this up immediately."));
      const named = el("input", { type: "text", class: "mid", value: group.name, "aria-label": "Group name", autocomplete: "off" });
      named.addEventListener("change", () => groupAct("/api/group/set", { id: group.id, changes: { name: named.value } }));
      return el("div", { class: "entry entry-head" }, el("label", { class: "check" }, box), named, el("span", { class: "grow" }),
        el("span", { class: "muted small-text" }, plural(group.count, "fixture")),
        el("button", { class: "small", onclick: () => {
          (patchKept[row.name] = patchKept[row.name] || newPatchKept()).ticked = new Set(group.uuids);
          go("show", { show: row.name, tab: "patch" });
        } }, "Select in Patch"),
        el("button", { class: "small subtle danger", onclick: () => groupAct("/api/group/remove", { id: group.id }, `${group.name} removed; its fixtures stay in the show.`) }, icon("trash"), "Remove"));
    }) : el("p", { class: "muted entry" }, "No groups yet. In the Patch tab, select fixtures, then Select › Save Selection as Group…"));
  return el("div", {},
    el("p", { class: "muted" }, "Hide a layer, class or group to leave its contents out of the visualizer. Hidden fixtures stay patched; they are just not drawn or lit."),
    status,
    el("div", { class: "stack" }, groupCard, list("Layers", "layers", row.layer_list || []), list("Classes", "classes", row.class_list || [])));
}

// ---------------------------------------------------------------------------------- paperwork

// The light plot and paperwork of a show: saved as PDF, previewed here, and what goes on them
// (title block, sheets, lists, labels, names of types, notes about fixtures), kept with the show.
// Something to hand to a client: the show as a page for any web browser, and as a video.
function presentationCard(data) {
  const said = el("div"), card = el("div", { class: "card present-card" });
  const change = async (changes) => {
    try { data = await api("/api/presentation/set", { json: { name: data.name, changes } }); said.replaceChildren(); return true; }
    catch (error) { said.replaceChildren(notice(error.message, "error")); return false; }
  };
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
  const title = el("input", { type: "text", class: "wide", value: data.title, placeholder: bare(data.name), "aria-label": "Presentation title", autocomplete: "off", onchange: (event) => change({ title: event.target.value }) });
  const notes = el("textarea", { rows: "3", class: "wide", placeholder: "What the client should know: the idea, the venue, what is included…", "aria-label": "Presentation notes", onchange: (event) => change({ notes: event.target.value }) }, data.notes);
  const pick = (key, value, label, disabled) => {
    const box = el("input", { type: "checkbox", checked: data[key].includes(value), disabled });
    box.addEventListener("change", () => { const now = new Set(data[key]); if (box.checked) now.add(value); else now.delete(value); const order = key === "looks" ? [...data.scenes.map((scene) => scene.id), "full"] : data.taken; change({ [key]: order.filter((one) => now.has(one)) }); });
    return el("label", { class: "check" }, box, label);
  };
  const seconds = el("input", { type: "text", class: "narrow", value: String(data.seconds), inputmode: "decimal", "aria-label": "Seconds for each look", autocomplete: "off", onchange: (event) => change({ seconds: Number(event.target.value.replace(",", ".")) }) });
  const rate = el("select", { "aria-label": "Frame rate", onchange: (event) => change({ rate: Number(event.target.value) }) }, [24, 25, 30, 50, 60].map((fps) => el("option", { value: String(fps), selected: fps === data.rate }, `${fps} fps`)));
  const flies = el("select", { "aria-label": "Camera", title: "Views are stored in the visualizer (1 to 9) or on the Stage", onchange: (event) => change({ camera: event.target.value }) },
    [["rest", "Rests at Each View"], ["fly", "Flies Through the Views"]].map(([value, label]) => el("option", { value, selected: value === data.camera }, label)));
  const page = el("button", { class: "primary" }, icon("download"), "Export for Browser");
  page.addEventListener("click", busy(page, async () => {
    said.replaceChildren(el("p", { class: "muted" }, "Writing the presentation…"));
    const answer = await api("/api/presentation/export", { json: { name: data.name } });
    said.replaceChildren(notice(`Saved ${answer.file} (${size(answer.size)}). It opens in any web browser, on computers, tablets and phones, without Openviz. `, "ok",
      el("button", { class: "link", onclick: () => api("/api/export/open", { json: { file: answer.file } }).catch((error) => said.append(notice(error.message, "error"))) }, "Open"), " · ", revealButton("exports")));
  }, said));
  const video = el("button", {}, icon("play"), "Render Video");
  video.addEventListener("click", busy(video, async () => {
    renderRun(await api("/api/presentation/render", { json: { name: data.name } }));
    pollRun();
    said.replaceChildren(notice("Rendering. The visualizer closes when it is done; the MP4 is then under Recordings, Videos. ", "ok", revealButton("videos")));
  }, said));
  const taken = data.taken.slice(0, 24);
  put(card,
    el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "Client Presentation"), el("div", { class: "sub" }, "The rig in 3D, lit in its looks, as one page for any web browser; or as a video from the visualizer."))),
    el("div", { class: "card-body" },
      el("div", { class: "fields" }, el("div", { class: "grow" }, field("Title", title)), field("Seconds per Look", seconds), field("Video", rate), field("Camera", flies)),
      field("Notes", notes),
      el("h4", {}, "Looks"),
      el("div", { class: "fields tight" }, data.scenes.map((scene) => pick("looks", scene.id, scene.name + (scene.trouble ? " (levels missing)" : ""), !!scene.trouble)), pick("looks", "full", "Full Rig")),
      data.scenes.length ? null : el("p", { class: "help" }, "Looks come from the show's scenes (Cues tab): capture some from the console, or from a recording."),
      el("h4", {}, "Camera"),
      el("p", { class: "help" }, data.views.length ? `The page and the video use the stored views: ${data.views.join(", ")}.` : "No views are stored. The page then has three views of its own; for the video, store some first: hold a number key while watching the show."),
      taken.length ? [el("h4", {}, "Pictures in the Page"), el("div", { class: "fields tight" }, taken.map((file) => pick("pictures", file, file.slice(data.name.length - 3).replace(/\.\w+$/, "").replace(/(\d{2})(\d{2})(\d{2})$/, "$1:$2:$3"))))] : null,
      el("div", { class: "button-row" }, page, video), said,
      el("details", { class: "how" }, el("summary", {}, "What the client gets"),
        el("p", {}, el("b", {}, "The page "), "is one file to send or put on a USB stick. They look round the rig with the mouse or a finger, switch between looks and views, play them through, and see the pictures, the notes and the fixture list. It needs no internet connection. Beams are drawn as plain cones, without gobos or shadows, and a screen that shows a video or a stream has a stand-in."),
        el("p", {}, el("b", {}, "The video "), "is the visualizer's own picture, frame by frame, at the resolution set under Visualizer: every look in turn while the camera goes from view to view."))));
  return card;
}

function paperPanel(detail, settings) {
  const kept = paperKept[detail.name] || (paperKept[detail.name] = { filter: "" });
  const said = el("div");
  const change = async (changes) => {
    try { await api("/api/paper/set", { json: { name: detail.name, changes } }); said.replaceChildren(); return true; }
    catch (error) { said.replaceChildren(notice(error.message, "error")); return false; }
  };
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
  const paper = el("select", { "aria-label": "Paper size", onchange: (event) => save({ plot_paper: event.target.value }, () => {}) },
    state.plot.papers.map((row) => el("option", { value: row.key, selected: row.key === state.plot.paper }, row.label)));
  const measures = el("select", { "aria-label": "Units", onchange: (event) => save({ plot_units: event.target.value }, () => {}) },
    [["metric", "Metric (m)"], ["imperial", "Imperial (ft, in)"]].map(([key, label]) => el("option", { value: key, selected: key === state.plot.units }, label)));
  const made = el("div");
  const make = (what, label) => el("button", { onclick: busy(null, async () => {
    made.replaceChildren(el("p", { class: "muted" }, "Drawing…"));
    try {
      const answer = await api("/api/export/paper", { json: { name: detail.name, what, paper: paper.value, units: measures.value } });
      made.replaceChildren(notice(`Saved ${answer.file}. `, "ok",
        el("button", { class: "link", onclick: () => api("/api/export/open", { json: { file: answer.file } }).catch((error) => made.append(notice(error.message, "error"))) }, "Open"), " · ",
        revealButton("exports")));
    } catch (error) { made.replaceChildren(notice(error.message, "error")); }
  }) }, icon("download"), label);
  const preview = el("div");
  const show = (what) => busy(null, async () => {
    preview.replaceChildren(el("p", { class: "muted" }, "Drawing…"));
    try {
      const response = await fetch(`/api/export/preview?name=${encodeURIComponent(detail.name)}&what=${what}&paper=${paper.value}&units=${measures.value}`, { headers: { "X-Launcher-Token": token } });
      if (!response.ok) {
        let answer = {};
        try { answer = await response.json(); } catch (error) { /* not JSON */ }
        throw new Error(answer.error || `Something went wrong (${response.status}).`);
      }
      const url = URL.createObjectURL(await response.blob());
      put(preview, el("div", { class: "toolbar" }, el("span", { class: "muted grow" }, `${what === "plot" ? "Light plot" : "Paperwork"} preview, as it will be exported.`),
        el("button", { class: "small subtle", onclick: () => preview.replaceChildren() }, "Close Preview")),
        el("iframe", { class: "paper-preview", src: url, title: what === "plot" ? "Light plot preview" : "Paperwork preview" }));
    } catch (error) { preview.replaceChildren(notice(error.message, "error")); }
  });
  const totals = detail.totals;
  const rig = totals && (totals.weight || totals.power) ? `${plural(totals.fixtures, "fixture")} · ${weightText(totals.weight)} · ${totals.power >= 1000 ? `${(totals.power / 1000).toFixed(1)} kW` : `${Math.round(totals.power)} W`}` : "";
  const exportCard = el("div", { class: "card" },
    el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "Export"), el("div", { class: "sub" }, "Light plot: the sheets below, to scale. Paperwork: summary, fixture schedule and patch list."))),
    el("div", { class: "card-body" },
      el("div", { class: "fields" }, field("Paper", paper), field("Units", measures), make("plot", "Light Plot PDF"), make("paperwork", "Paperwork PDF"),
        el("button", { class: "subtle", onclick: show("plot") }, "Preview Plot"), el("button", { class: "subtle", onclick: show("paperwork") }, "Preview Paperwork")),
      rig ? el("p", { class: "help" }, `Rig: ${rig}, as stated in the fixture files.`) : null,
      made, preview));
  const holder = el("div", { class: "stack" });
  const fillIn = (answer) => {
    const e = answer.edits;
    const text = (key, label, hint, wide) => {
      const box = el("input", { type: "text", class: wide ? "wide" : "mid", value: e[key], placeholder: hint || "", "aria-label": label, autocomplete: "off" });
      box.addEventListener("change", () => change({ [key]: box.value }));
      return field(label, box);
    };
    const LABELS = { id_patch: "ID and address", id: "ID", patch: "Address", purpose: "Purpose (or ID)", none: "Nothing" };
    // A logo for the head of the title block and of every page of lists: a PNG or JPEG of the show's or the company's.
    const logoName = e.logo ? e.logo.split(/[\\/]/).pop() + (answer.logo_found ? "" : " (not found)") : "None";
    const chooseLogo = el("button", { class: "small" }, e.logo ? "Change…" : "Choose…");
    chooseLogo.addEventListener("click", busy(chooseLogo, async () => {
      const chosen = await api("/api/logo/choose", { json: {} });
      if (chosen.path && await change({ logo: chosen.path })) loadShows();
    }));
    const noLogo = !e.logo ? null : el("button", { class: "small subtle", onclick: busy(null, async () => { if (await change({ logo: "" })) loadShows(); }) }, "Remove");
    const logoLine = el("div", { class: "fields" }, el("span", { class: "small-text faint" }, "Logo"),
      el("span", { class: e.logo && !answer.logo_found ? "small-text bad" : "small-text" }, logoName), chooseLogo, noLogo,
      el("span", { class: "small-text faint" }, "PNG or JPEG, at the head of the title block and of the lists."));
    const dimensions = el("input", { type: "checkbox", checked: e.dimensions });
    dimensions.addEventListener("change", () => change({ dimensions: dimensions.checked }));
    const scenery = el("select", { "aria-label": "Scenery on the plot" }, answer.scenery.map((key) => el("option", { value: key, selected: key === e.scenery }, { lines: "Outlines, Hidden Lines Removed", boxes: "Boxes" }[key])));
    scenery.addEventListener("change", () => change({ scenery: scenery.value }));
    const symbolSize = el("select", { "aria-label": "Symbol size" }, answer.symbol_sizes.map((size) => el("option", { value: String(size), selected: size === e.symbol_size }, size === 1 ? "True Size" : `${Math.round(size * 100)}%`)));
    symbolSize.addEventListener("change", () => change({ symbol_size: Number(symbolSize.value) }));
    const spacing = el("input", { type: "checkbox", checked: e.spacing });
    spacing.addEventListener("change", () => change({ spacing: spacing.checked }));
    // What the rigging itself weighs, for the list of hanging positions: kept in kilograms, entered as the window's units have it.
    const heavy = (key, label, factor) => {
      const box = el("input", { type: "text", class: "narrow", inputmode: "decimal", value: e[key] ? String(Number((e[key] * factor).toFixed(2))) : "", placeholder: "None", "aria-label": label, autocomplete: "off" });
      box.addEventListener("change", async () => {
        const value = box.value.trim() === "" ? 0 : Number(box.value.trim().replace(",", "."));
        change({ [key]: Number.isFinite(value) ? value / factor : -1 });    // what is no number is refused with what to enter
      });
      return field(label, box);
    };
    const weights = Lengths.feet ? [heavy("truss_kg", "Truss (lb/ft)", 0.67196898), heavy("pipe_kg", "Pipe (lb/ft)", 0.67196898), heavy("fitting_kg", "Clamp and Cable, Each Fixture (lb)", 2.2046226)]
      : [heavy("truss_kg", "Truss (kg/m)", 1), heavy("pipe_kg", "Pipe (kg/m)", 1), heavy("fitting_kg", "Clamp and Cable, Each Fixture (kg)", 1)];
    const labels = el("select", { "aria-label": "Fixture labels" }, answer.labels.map((key) => el("option", { value: key, selected: key === e.labels }, LABELS[key])));
    labels.addEventListener("change", () => change({ labels: labels.value }));
    const notes = el("textarea", { rows: "3", class: "wide", "aria-label": "Notes", placeholder: "Notes on every sheet: trim heights, power, contacts…" }, e.notes);
    notes.addEventListener("change", () => change({ notes: notes.value }));
    const LISTS = { summary: "Summary", schedule: "Fixture Schedule", positions: "Hanging Positions and Weights", circuits: "Circuits", patch: "Patch List", wheels: "Colours and Gobos" };

    // Focus points: where lights are aimed. The MVR's own are as it gives them; the show's own are named, moved and removed here.
    const FOCUS = { marks: "Marked", lines: "Marked, with a Line from Each Fixture", none: "Hidden" };
    const focusPick = el("select", { "aria-label": "Focus points on the plot" }, answer.focus.map((key) => el("option", { value: key, selected: key === e.focus }, FOCUS[key])));
    focusPick.addEventListener("change", () => change({ focus: focusPick.value }));
    const focusSaid = el("div");
    const inMillimetres = (box, axis) => {
      return lengthIn(box, axis);
    };
    const focusRows = (detail.focus_points || []).map((point) => {
      if (!point.own) {
        return el("tr", {}, el("td", {}, point.name), ...point.place.map((value) => el("td", { class: "num" }, metres(value))), el("td", { class: "muted" }, "From the MVR"), el("td", {}));
      }
      const send = (changes) => api("/api/focus/set", { json: { name: detail.name, id: point.uuid, changes } })
        .then(() => focusSaid.replaceChildren()).catch((error) => focusSaid.replaceChildren(notice(error.message, "error")));
      const named = el("input", { type: "text", value: point.name, "aria-label": "Focus point name", autocomplete: "off" });
      named.addEventListener("change", () => send({ name: named.value }));
      const at = ["x", "y", "z"].map((axis, index) => {
        const box = el("input", { type: "text", class: "narrow", value: metres(point.place[index]), "aria-label": `${point.name}: ${axis.toUpperCase()}`, autocomplete: "off" });
        box.addEventListener("change", () => {
          try { send({ [axis]: inMillimetres(box, axis.toUpperCase()) }); } catch (error) { focusSaid.replaceChildren(notice(error.message, "error")); }
        });
        return el("td", { class: "num" }, box);
      });
      const remove = el("button", { class: "small subtle" }, "Remove");
      remove.addEventListener("click", busy(remove, async () => {
        await api("/api/focus/remove", { json: { name: detail.name, id: point.uuid } });
        loadShows();
      }, focusSaid));
      return el("tr", {}, el("td", {}, named), ...at, el("td", { class: "muted" }, "Added in Openviz"), el("td", {}, remove));
    });
    const newFocus = { name: el("input", { type: "text", placeholder: "Name: Lectern, Drum Riser…", "aria-label": "New focus point name", autocomplete: "off" }),
      at: ["X", "Y", "Z"].map((axis) => el("input", { type: "text", class: "narrow", placeholder: axis, "aria-label": `New focus point ${axis}`, autocomplete: "off" })) };
    const addFocus = el("button", { class: "small" }, "Add Focus Point");
    addFocus.addEventListener("click", busy(addFocus, async () => {
      const place = newFocus.at.map((box, index) => inMillimetres(box, "XYZ"[index]));
      await api("/api/focus/add", { json: { name: detail.name, point: newFocus.name.value, place } });
      loadShows();
    }, focusSaid));
    for (const box of [newFocus.name, ...newFocus.at]) box.addEventListener("keydown", (event) => { if (event.key === "Enter") addFocus.click(); });
    const focusCard = el("div", { class: "card" },
      el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "Focus Points"),
        el("div", { class: "sub" }, "Where lights are aimed: marked on the plot and listed in the paperwork with the fixtures focused on each."))),
      el("div", { class: "card-body" },
        el("div", { class: "tablewrap" }, el("table", {},
          el("thead", {}, el("tr", {}, el("th", {}, "Name"), el("th", { class: "num" }, inUnits("X (m)")), el("th", { class: "num" }, inUnits("Y (m)")), el("th", { class: "num" }, inUnits("Z (m)")), el("th", {}, "Source"), el("th", {}))),
          el("tbody", {}, focusRows,
            el("tr", {}, el("td", {}, newFocus.name), ...newFocus.at.map((box) => el("td", { class: "num" }, box)), el("td", {}), el("td", {}, addFocus))))),
        focusSaid,
        el("div", { class: "fields" }, field("Focus Points on the Plot", focusPick)),
        el("details", { class: "how" }, el("summary", {}, "How fixtures are matched to focus points"),
          el("p", { class: "help" }, "X is toward stage left, Y upstage and Z up, from the rig's origin. A fixture that does not pan or tilt counts as focused on a point when its beam points within 3° of it: " +
            "aim it there in the Patch tab (select it, Aim At, choose the focus point) or rotate it toward the point in the Unreal Editor. A fixture the MVR itself aims at a focus point is listed with that point. " +
            "Moving heads are aimed by the console and are not listed."))));

    // The types on stage, as the key and the lists name them.
    const counts = {}, symbolCells = new Map(), shownAs_ = new Map();
    for (const row of detail.fixtures) {
      if (row.notes.includes("notype") || row.notes.includes("removed")) continue;
      const typeLabel = (row.type || "").replace(/@/g, " ").trim() || "(no type)";
      counts[typeLabel] = (counts[typeLabel] || 0) + 1;
    }
    const typeRows = Object.keys(counts).sort((a, b) => a.localeCompare(b)).map((typeLabel) => {
      const entry = e.types[typeLabel] || { name: "", hidden: false };
      const shownAs = el("input", { type: "text", value: entry.name, placeholder: typeLabel, "aria-label": `${typeLabel}: name on paper`, autocomplete: "off" });
      shownAs.addEventListener("change", () => change({ types: { [typeLabel]: { name: shownAs.value } } }));
      const out = el("input", { type: "checkbox", checked: entry.hidden, "aria-label": `Leave ${typeLabel} off paper` });
      out.addEventListener("change", () => change({ types: { [typeLabel]: { hidden: out.checked } } }));
      const symbol = el("td", {});
      symbolCells.set(typeLabel, symbol);
      shownAs_.set(typeLabel, shownAs);
      return el("tr", {}, symbol, el("td", { class: "wrap" }, typeLabel), el("td", { class: "num" }, String(counts[typeLabel])), el("td", {}, shownAs), el("td", {}, out));
    });
    // The symbol of each, which a click changes: worked out from the whole rig, so it comes a moment later.
    const loadSymbols = async () => {
      try {
        const known = await api(`/api/paper/types?name=${encodeURIComponent(detail.name)}`);
        for (const entry of known.types) {
          const cell = symbolCells.get(entry.type);
          if (shownAs_.has(entry.type)) shownAs_.get(entry.type).placeholder = entry.called;
          if (cell) put(cell, el("button", { class: "symbol-button", title: "Change its symbol", "aria-label": `${entry.called}: change its symbol`, onclick: () => symbolDialog(entry, known.symbols, change, loadSymbols) }, symbolArt(artOf(known.symbols, entry.symbol), entry.fill, entry.letters, 34)));
        }
      } catch (error) { said.replaceChildren(notice(error.message, "error")); }
    };
    if (typeRows.length) loadSymbols();

    // What is written about each fixture: in the schedule, and as a label if asked for.
    const body = el("tbody");
    const filter = el("input", { type: "search", value: kept.filter, placeholder: "Filter by ID, name or type", "aria-label": "Filter fixtures" });
    const onStage = detail.fixtures.filter((row) => row.uuid && !row.notes.includes("notype") && !row.notes.includes("removed"));
    const drawRows = () => {
      kept.filter = filter.value;
      const terms = filter.value.toLowerCase().split(/\s+/).filter(Boolean);
      const rows = onStage.filter((row) => terms.every((term) => `${row.id} ${row.name} ${row.type}`.toLowerCase().includes(term)));
      body.replaceChildren(...rows.slice(0, 150).map((row) => {
        const written = e.fixtures[row.uuid] || {};
        const cells = answer.fields.map((key) => {
          const box = el("input", { type: "text", value: written[key] || "", "aria-label": `${row.name}: ${key}`, autocomplete: "off" });
          box.addEventListener("change", () => { (e.fixtures[row.uuid] = e.fixtures[row.uuid] || {})[key] = box.value; change({ fixtures: { [row.uuid]: { [key]: box.value } } }); });
          return el("td", {}, box);
        });
        return el("tr", {}, el("td", { class: "num" }, row.id), el("td", {}, row.name), el("td", { class: "wrap" }, typeName(row.type)), ...cells);
      }));
      if (rows.length > 150) body.append(el("tr", {}, el("td", { colspan: "7", class: "muted" }, `${rows.length - 150} more: filter to find them.`)));
    };
    filter.addEventListener("input", drawRows);
    // The same for every fixture the filter leaves, or counting up: a circuit for each dimmer, or for every six LED pars.
    const fillDialog = () => dialog("Fill In Fixture Notes", (close) => {
      const terms = filter.value.toLowerCase().split(/\s+/).filter(Boolean);
      const rows = onStage.filter((row) => terms.every((term) => `${row.id} ${row.name} ${row.type}`.toLowerCase().includes(term)));
      const told = el("div"), FIELDS = { purpose: "Purpose", colour: "Colour", note: "Note", circuit: "Circuit" };
      const what = el("select", { "aria-label": "Field", autofocus: true }, answer.fields.map((key) => el("option", { value: key, selected: key === "circuit" }, FIELDS[key])));
      const words = el("input", { type: "text", class: "mid", "aria-label": "Text", placeholder: "Empty to clear", autocomplete: "off" });
      const each = el("input", { type: "text", class: "narrow", "aria-label": "Fixtures on each number", inputmode: "numeric", placeholder: "All", autocomplete: "off" });
      const go = el("button", { class: "primary" }, `Fill In ${plural(rows.length, "Fixture")}`);
      go.disabled = !rows.length;
      go.addEventListener("click", busy(go, async () => {
        const start = words.value.trim(), per = each.value.trim() === "" ? 0 : Number(each.value.trim()), number = start.match(/^(.*?)(\d+)$/);
        if (per && (!Number.isInteger(per) || per < 1)) throw new Error("Fixtures on each number is a whole number, or empty for the same text on all.");
        if (per && !number) throw new Error("To count up, the text has to end in a number, such as 1 or L1-01.");
        const said = (index) => !per ? start : number[1] + String(Number(number[2]) + Math.floor(index / per)).padStart(number[2].length, "0");
        const fixtures = Object.fromEntries(rows.map((row, index) => [row.uuid, { [what.value]: said(index) }]));
        if (!await change({ fixtures })) return;
        for (const [uuid, entry] of Object.entries(fixtures)) Object.assign(e.fixtures[uuid] = e.fixtures[uuid] || {}, entry);
        drawRows();
        close();
      }, told));
      return [[el("p", { class: "help" }, filter.value.trim() ? `Every fixture that matches "${filter.value.trim()}", in the order of the list.` : "Every fixture of the show, in the order of the list. Filter the list first to fill in only some."),
        el("div", { class: "fields" }, field("Field", what), field("Text", words), field("Fixtures on Each Number", each)),
        el("p", { class: "help" }, "With a number of fixtures given, the number at the end of the text counts up: L1-01 with 6 puts the first six on L1-01, the next six on L1-02."), told], [el("button", { onclick: close }, "Cancel"), go]];
    });
    // The lists of the Paperwork PDF: which there are, in what order, which start a new page, and what the summary and the schedule hold.
    const listsCard = () => {
      const card = el("div", { class: "card" }), PARTS = { facts: "Show and Totals", types: "Fixtures by Type", layers: "By Layer", universes: "Universes", focus: "Focus Points", notes: "Notes" };
      const COLUMNS = { name: "Name", type: "Type", mode: "Mode", patch: "Patch", x: "X", y: "Y", z: "Z", weight: "Weight", power: "Power", focus: "Focus", purpose: "Purpose", colour: "Colour", note: "Note", remarks: "Remarks" };
      const GROUPS = { layer: "Layer", position: "Truss or Pipe", type: "Fixture Type", purpose: "Purpose", none: "Nothing" };
      const flip = (key, part, on) => { e[key] = on ? e[key].filter((one) => one !== part) : [...e[key], part]; return change({ [key]: e[key] }); };
      const box = (label, on, set, title) => { const tick_ = el("input", { type: "checkbox", checked: on, "aria-label": label }); tick_.addEventListener("change", () => set(tick_.checked)); return el("label", { class: "check", title: title || "" }, tick_, label); };
      const move = async (index, by) => { const next = e.list_order.slice(); [next[index], next[index + by]] = [next[index + by], next[index]]; if (await change({ list_order: next })) { e.list_order = next; draw(); } };
      const by = el("select", { "aria-label": "Schedule grouped by" }, answer.groupings.map((key) => el("option", { value: key, selected: key === e.schedule_by }, GROUPS[key])));
      by.addEventListener("change", () => { e.schedule_by = by.value; change({ schedule_by: by.value }); });
      const inside = { summary: () => el("div", { class: "fields tight" }, answer.summary_parts.map((part) => box(PARTS[part], !e.summary_hide.includes(part), (on) => flip("summary_hide", part, on)))),
        schedule: () => [el("div", { class: "fields tight" }, el("span", { class: "small-text muted" }, "Group by"), by), el("div", { class: "fields tight" }, answer.columns.map((part) => box(COLUMNS[part], !e.schedule_hide.includes(part), (on) => flip("schedule_hide", part, on))))] };
      const draw = () => put(card, el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "Lists"), el("div", { class: "sub" }, "What the Paperwork PDF holds, in this order. A list that does not start a new page goes on below the one before it."))),
        el("div", { class: "tablewrap" }, el("table", { class: "sheets" }, el("tbody", {}, e.list_order.map((key, index) => el("tr", {}, el("td", {}, box(LISTS[key], e.lists[key], async (on) => { e.lists[key] = on; await change({ lists: { [key]: on } }); draw(); }),
          inside[key] && e.lists[key] ? el("details", { class: "how" }, el("summary", {}, key === "summary" ? "Its Parts" : "Its Columns and Grouping"), inside[key]()) : null),
          el("td", { class: "actions" }, e.lists[key] ? box("New Page", !e.list_follow.includes(key), (on) => flip("list_follow", key, on)) : null,
            el("button", { class: "small subtle", "aria-label": `Move ${LISTS[key]} up`, disabled: index === 0, onclick: () => move(index, -1) }, "↑"), el("button", { class: "small subtle", "aria-label": `Move ${LISTS[key]} down`, disabled: index === e.list_order.length - 1, onclick: () => move(index, 1) }, "↓"))))))));
      draw();
      return card;
    };
    drawRows();
    put(holder, sheetsCard(detail, answer, change, () => {}),
      el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, "Title Block")),
        el("div", { class: "card-body" },
          el("div", { class: "grid4" }, text("title", "Title", bare(detail.name)), text("event", "Event"), text("venue", "Venue"), text("date", "Date", "Date of export"),
            text("designer", "Lighting Designer"), text("drawn_by", "Drawn By"), text("company", "Company"), text("contact", "Contact"),
            text("revision", "Revision", "A"), text("revision_note", "Revision Note")),
          field("Notes", notes),
          logoLine)),
      listsCard(),
      el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, "On the Plot")),
        el("div", { class: "card-body" },
          el("div", { class: "fields" }, field("Fixture Labels on the Plan", labels), field("Truss and Scenery", scenery), field("Symbol Size", symbolSize),
            el("label", { class: "check", title: "On the plot: how long each truss is, how high its underside hangs and how far upstage it is" }, dimensions, "Truss Dimensions"),
            el("label", { class: "check", title: "On the plan: along each truss, from its end to the first fixture and from each fixture to the next" }, spacing, "Fixture Spacing")),
          el("div", { class: "fields" }, weights),
          el("p", { class: "help" }, "Weights of the rigging, from its maker's data sheet, for the hanging positions list: it then says what truss, clamps and fixtures weigh together. It is no structural calculation."))),
      focusCard,
      el("div", { class: "card" }, el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "Symbols and Fixture Types"), el("div", { class: "sub" }, "The symbol each type is drawn with (click it to change), shorter names for the key and lists, and types to leave off all paper."))),
        el("div", { class: "card-body" }, el("div", { class: "tablewrap" }, el("table", {},
          el("thead", {}, el("tr", {}, el("th", {}, "Symbol"), el("th", {}, "Fixture Type"), el("th", { class: "num" }, "Count"), el("th", {}, "Name on Paper"), el("th", {}, "Hide"))), el("tbody", {}, typeRows))))),
      el("div", { class: "card" }, el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "Fixture Notes"), el("div", { class: "sub" }, "Purpose, colour and a note per fixture appear in the schedule; the purpose can label the plan. Circuits have a list of their own, with the load on each."))),
        el("div", { class: "card-body" }, el("div", { class: "toolbar" }, el("div", { class: "search" }, icon("search"), filter), el("button", { onclick: () => fillDialog() }, "Fill In…")),
          el("div", { class: "tablewrap" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", { class: "num" }, "ID"), el("th", {}, "Name"), el("th", {}, "Fixture Type"),
            el("th", {}, "Purpose"), el("th", {}, "Colour"), el("th", {}, "Note"), el("th", {}, "Circuit"))), body)))),
      el("p", { class: "help" }, "Kept with this show and used by every export. Fields save when you leave them; Undo in the show's header reverts a change."));
  };
  fillIn(settings);
  return el("div", { class: "stack" }, said, exportCard, holder);
}

// ----------------------------------------------------------------------------- fixture library

function renderShare() {
  const share = state.share;
  const status = $("share-status");
  if (!share.has_list) status.replaceChildren("Sign in once to download the fixture list");
  else {
    const days = Math.floor((Date.now() / 1000 - share.list_fetched) / 86400);
    const listed = `${share.revisions.toLocaleString()} files · list from ${days <= 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`} · `;
    if (share.logged_in || share.remembered) {
      put(status, listed, share.remembered ? `Signed in as ${share.user}` : "Signed in until Openviz quits", " · ",
        el("button", { class: "link", onclick: refreshList }, "Refresh List"), " · ",
        el("button", { class: "link", onclick: logout }, "Sign Out"));
    } else {
      put(status, listed, el("button", { class: "link", onclick: () => askLogin("Sign in to refresh the list or download fixtures.") }, "Sign In"));
    }
  }
  if (!share.has_list && !share.logged_in) askLogin("GDTF Share is the fixture library manufacturers publish to. Signing in downloads its fixture list, which is kept on this computer for searching.");
}

function askLogin(why) {
  $("login-why").textContent = why;
  $("remember-row").hidden = !state.share.can_remember;
  $("login").hidden = false;
  $("user").focus();
}

async function logout(event) {
  event.currentTarget.disabled = true;
  try { state.share = await api("/api/share/logout", { json: {} }); }
  catch (error) { failed(error); }
  renderShare();
}

async function refreshList(event) {
  event.currentTarget.disabled = true;
  try { state.share = await api("/api/share/refresh", { json: {} }); }
  catch (error) { failed(error); }
  renderShare();
  search();
}

function failed(error) {
  if (error.code === "login_required") {
    state.share.logged_in = false;
    state.share.remembered = false;    // a saved sign-in that stopped working has been forgotten
    renderShare();
    askLogin(error.message);
  } else {
    $("fixtures-notice").replaceChildren(notice(error.message, "error"));
  }
}

async function login(event) {
  event.preventDefault();
  const button = event.submitter || $("login").querySelector("button");
  button.disabled = true;
  $("fixtures-notice").replaceChildren();
  try {
    state.share = await api("/api/share/login", { json: { user: $("user").value, password: $("password").value, remember: $("remember").checked } });
    $("login").hidden = true;
    renderShare();
    if (state.share.remember_failed) {
      $("fixtures-notice").replaceChildren(notice(`You are signed in, but the password could not be stored in ${passwordStore()}, so Openviz will ask again next time.`, ""));
    }
    if (pendingDownload) { const again = pendingDownload; pendingDownload = null; await download(again.rid, again.button); }
    search();
  } catch (error) {
    $("fixtures-notice").replaceChildren(notice(error.message, "error"));
  }
  $("password").value = "";
  button.disabled = false;
}

function modesText(modes) {
  if (!modes.length) return "";
  const slots = modes.map((mode) => mode.footprint).filter(Boolean);
  const range = !slots.length ? "" : Math.min(...slots) === Math.max(...slots) ? `, ${slots[0]} ch` : `, ${Math.min(...slots)}–${Math.max(...slots)} ch`;
  return `${plural(modes.length, "mode")}${range}`;
}

async function download(rid, button) {
  button.disabled = true;
  button.textContent = "Downloading…";
  try {
    await api("/api/share/download", { json: { rid } });
    button.replaceWith(el("span", { class: "badge good" }, "In Library"));
    loadLibrary();
  } catch (error) {
    button.disabled = false;
    button.replaceChildren(icon("download"), "Download");
    if (error.code === "login_required") pendingDownload = { rid, button };
    failed(error);
  }
}

let searchTimer = 0;
let searchCount = 0;

async function search() {
  const query = $("q").value.trim();
  const results = $("results");
  if (!state.share.has_list) return results.replaceChildren();
  if (!query) return results.replaceChildren(el("p", { class: "help" }, "Type a fixture or manufacturer name to search."));
  const mine = ++searchCount;
  let answer;
  try { answer = await api(`/api/share/search?q=${encodeURIComponent(query)}&limit=40`); }
  catch (error) { return failed(error); }
  if (mine !== searchCount) return;    // a newer search has started
  const rows = answer.rows.map((row) => el("div", { class: "candidate" },
    el("div", { class: "name" }, el("span", {}, `${row.manufacturer} ${row.fixture} `, el("span", { class: `badge ${row.by_manufacturer ? "good" : ""}` }, row.by_manufacturer ? "Manufacturer" : "Community")),
      el("small", {}, [row.revision, modesText(row.modes), size(row.size), row.more ? `${plural(row.more, "other revision")}` : ""].filter(Boolean).join(" · "))),
    row.have ? el("span", { class: "badge good" }, "In Library") : el("button", { class: "small", onclick: (event) => download(row.rid, event.currentTarget) }, icon("download"), "Download")));
  const out = [];
  if (!rows.length) out.push(el("p", { class: "help" }, `Nothing on GDTF Share matches “${query}”.`));
  else out.push(el("div", { class: "candidates" }, rows));
  if (answer.total > answer.rows.length) out.push(el("p", { class: "help" }, `Showing ${answer.rows.length} of ${answer.total.toLocaleString()}. Add a word to narrow the search.`));
  put(results, out);
}

// A fixture type's own picture, fetched once (with the page's token, so as a blob) and kept for redraws.
const thumbnails = new Map();
function thumbnail(file) {
  const holder = el("div", { class: "thumb", "aria-hidden": "true" }, icon("box"));
  let wanted = thumbnails.get(file);
  if (!wanted) {
    wanted = fetch(`/api/fixtures/thumbnail?file=${encodeURIComponent(file)}`, { headers: { "X-Launcher-Token": token } })
      .then((response) => (response.ok ? response.blob() : null)).then((blob) => (blob ? URL.createObjectURL(blob) : null)).catch(() => null);
    thumbnails.set(file, wanted);
  }
  wanted.then((url) => { if (url) holder.replaceChildren(el("img", { src: url, alt: "" })); });
  return holder;
}

function fixtureItem(row) {
  const title = row.name ? `${row.manufacturer || ""} ${row.name}`.trim() : bare(row.file);
  let verdict;
  if (row.error) verdict = el("span", { class: "badge bad" }, "Unreadable");
  else if (row.unchecked) verdict = el("span", { class: "badge" }, "Not checked");
  else if (row.footprints_differ && row.footprints_differ.length) verdict = el("span", { class: "badge warn", title: `Channel counts differ from GDTF Share's in: ${row.footprints_differ.join(", ")}` }, "Channel count differs");
  else if (row.warnings) verdict = el("span", { class: "badge warn" }, plural(row.warnings, "warning"));
  else verdict = el("span", { class: "badge good", title: row.footprints_checked ? "Channel counts match GDTF Share's" : "" }, row.footprints_checked ? "Verified" : "OK");
  const blocked = ready() || (row.error ? "This file cannot be opened." : "");
  const mode = el("select", { class: "mode", "aria-label": `DMX mode for ${title}` },
    (row.modes || []).map((entry) => el("option", { value: entry.name }, `${entry.name} (${entry.footprint} ch)`)));
  // A newer upload of it on GDTF Share: fetched, and put in its place in the shows that use it.
  const update = !row.update ? null : el("button", { title: `Downloads ${row.update.revision || "the newer revision"} from GDTF Share and uses it in place of this one in your shows. This file is kept.` },
    icon("download"), "Update");
  if (update) update.addEventListener("click", busy(update, async () => {
    let answer;
    try { answer = await api("/api/fixtures/update", { json: { file: row.file } }); }
    catch (error) { if (error.code === "login_required") return failed(error); throw error; }
    const shows = [...new Set(answer.replaced.map((entry) => bare(entry.show)))];
    pageNotice().replaceChildren(notice(`${typeName(answer.file)} downloaded.${shows.length ? ` It now replaces the older revision in ${shows.join(", ")}.` : ""}`, "ok",
      answer.kept.map((entry) => el("div", {}, `${bare(entry.show)}, ${typeName(entry.type)}: kept the older revision. ${entry.why}`))));
    loadLibrary();
  }));
  return el("div", { class: "row-item" }, thumbnail(row.file),
    el("div", { class: "body" }, el("div", { class: "title" }, title, " ", verdict, row.update ? [" ", el("span", { class: "badge info", title: `${row.update.revision} is on GDTF Share` }, "Update Available")] : null),
      el("div", { class: "meta" }, row.error ? `Cannot be read: ${row.error}` : [row.revision, modesText(row.modes || []), size(row.size)].filter(Boolean).join(" · "))),
    el("div", { class: "actions" }, (row.modes || []).length > 1 ? mode : null, update,
      row.built ? el("button", { title: "Opens this fixture type in the Fixture Builder", onclick: () => builderDialog({ file: row.file, done: (answer) => {
        pageNotice().replaceChildren(notice(`${typeName(answer.file)} is saved. Shows that use it pick up the change the next time they are opened.`, "ok"));
        loadLibrary();
      } }) }, icon("edit"), "Edit") : null,
      el("button", { title: blocked || "Opens a row of this fixture type in the visualizer", disabled: !!blocked, onclick: (event) => launch("fixture", row.file, { mode: mode.value }, event.currentTarget) }, icon("play"), "Preview")));
}

async function loadLibrary() {
  let answer;
  if (!$("library").children.length) $("library").replaceChildren(el("p", { class: "muted" }, "Reading your fixture library…"));
  try { answer = await api("/api/fixtures"); } catch (error) { return $("library").replaceChildren(notice(error.message, "error")); }
  $("library").replaceChildren(...(answer.fixtures.length ? answer.fixtures.map(fixtureItem)
    : [el("div", { class: "empty" }, el("b", {}, "No fixture types yet"), "Search GDTF Share above, or drop GDTF files on this window.")]));
}

// ------------------------------------------------------------- settings: DMX, visualizer, system

async function save(changes, redraw) {
  try {
    await api("/api/settings", { json: changes });
    state = await api("/api/state");
    setUnits();
  } catch (error) {
    pageNotice().replaceChildren(notice(error.message, "error"));
    return;
  }
  redraw();
  markSetup();
}

function setting(title, help, control) {
  return el("div", { class: "setting" }, el("div", { class: "what" }, el("b", {}, title), help ? el("span", {}, help) : null),
    control ? el("div", { class: "control" }, control) : null);
}

const toggle = (key, label, redraw) => el("button", { class: "switch", role: "switch", "aria-checked": String(state.settings[key]), "aria-label": label,
  onclick: () => save({ [key]: !state.settings[key] }, redraw) });

const choice = (key, options, redraw) => el("div", { class: "seg", role: "group" }, options.map(([value, label]) =>
  el("button", { class: state.settings[key] === value ? "on" : "", "aria-pressed": String(state.settings[key] === value),
                 onclick: () => save({ [key]: value }, redraw) }, label)));

function slider(key, min, max, step, format, redraw) {
  const output = el("output", {}, format(state.settings[key]));
  return [el("input", { type: "range", min, max, step, value: state.settings[key], "aria-label": key,
    oninput: (event) => { output.textContent = format(Number(event.target.value)); },
    onchange: (event) => save({ [key]: Number(event.target.value) }, redraw) }), output];
}

let lastCheck = null;

async function checkDmx(event) {
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = "Listening…";
  try { lastCheck = { result: await api("/api/dmx/check", { json: {} }) }; }
  catch (error) { lastCheck = { error: error.message }; }
  renderDmx();
}

function checkResult() {
  if (!lastCheck) return null;
  if (lastCheck.error) return notice(lastCheck.error, "error");
  const result = lastCheck.result;
  const name = result.protocol === "artnet" ? "Art-Net" : "sACN";
  if (!result.universes.length) {
    return notice(`No ${name} arrived in ${result.seconds} seconds${result.other_packets ? `, though ${plural(result.other_packets, "other packet")} did` : ""}. Check that the console sends ${name} on the same network as this computer, and the Network Interface setting.`, "");
  }
  return el("div", {}, notice(`${name} is arriving on ${plural(result.universes.length, "universe")}.`, "ok"),
    el("div", { class: "tablewrap" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", { class: "num" }, "Universe"), el("th", { class: "num" }, "Packets/s"), el("th", { class: "num" }, "Active Slots"), el("th", {}, "Source"))),
      el("tbody", {}, result.universes.map((u) => el("tr", {}, el("td", { class: "num" }, String(u.universe)), el("td", { class: "num" }, String(u.rate)),
        el("td", { class: "num" }, String(u.slots_in_use)), el("td", {}, u.sources.join(", "))))))));
}

// What is arriving right now. Openviz receives the console's DMX itself and passes it to the
// visualizer, so it can show every universe on the way, with or without a show open.
let live = null;          // what /api/dmx/monitor last said
let liveTimer = null;
let watched = null;       // the universe whose levels are shown
let traced = [];          // slots of it (from 1) whose levels are drawn over the last 30 seconds
const TRACE_COLOURS = ["#f2a93b", "#5ab0f0", "#7bd88f", "#e86a8f", "#c49bf0", "#f0e05a", "#5ae0d0", "#f08a5a"];

// A drawing in SVG: `parts` are [tag, attributes]. Through the DOM, as the page's content policy wants.
function svgOf(width, height, parts, label) {
  const ns = "http://www.w3.org/2000/svg";
  const node = document.createElementNS(ns, "svg");
  node.setAttribute("viewBox", `0 0 ${width} ${height}`);
  node.setAttribute("preserveAspectRatio", "none");
  if (label) { node.setAttribute("role", "img"); node.setAttribute("aria-label", label); } else node.setAttribute("aria-hidden", "true");
  for (const [tag, attributes] of parts) {
    const part = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attributes)) part.setAttribute(key, String(value));
    node.append(part);
  }
  return node;
}

// A universe's packet rate, second by second over the last two minutes: a line, empty where it was not heard.
function sparkline(history) {
  const points = history || [];
  const top = Math.max(1, ...points);
  const step = 120 / Math.max(points.length - 1, 1);
  const line = points.map((rate, index) => `${(120 - (points.length - 1 - index) * step).toFixed(1)},${(23 - rate / top * 20).toFixed(1)}`).join(" ");
  const quiet = points.some((rate) => rate === 0);
  return el("span", { class: "spark", title: points.length ? `Packets a second over the last ${points.length} seconds: from ${Math.min(...points)} to ${Math.max(...points)}${quiet ? "; it went quiet in between" : ""}` : "" },
    svgOf(120, 24, points.length > 1 ? [["polyline", { points: line, fill: "none", stroke: "currentColor", "stroke-width": 1.4, "vector-effect": "non-scaling-stroke" }]] : []));
}
const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

async function loadLive() {
  clearTimeout(liveTimer);
  if ($("view-dmx").hidden) return;    // nobody is looking
  try { live = await api(`/api/dmx/monitor${watched ? `?universe=${watched}${traced.length ? `&slots=${traced.join(",")}` : ""}` : ""}`); } catch (error) { live = { error: error.message }; }
  if ($("live")) put($("live"), livePanel());
  liveTimer = setTimeout(loadLive, document.hidden ? 5000 : 1000);
}

function livePanel() {
  if (!live) return el("p", { class: "muted" }, "Listening…");
  if (live.error) return notice(live.error, "error");
  const relay = live.relay;
  const name = relay.protocol === "artnet" ? "Art-Net" : "sACN";
  if (!relay.enabled || !relay.possible) {
    // Art-Net sent to this computer's own address: Unreal has to take it itself.
    return [
      notice(relay.possible ? "Openviz was started without its DMX receiver, so the visualizer listens directly and nothing can be monitored here."
        : "Art-Net sent to 127.0.0.1 goes straight to the visualizer and cannot be monitored. Choose this computer's lighting-network address under Network Interface to route it through Openviz.", "info"),
      el("div", { class: "group" },
        setting("Check Input", `Listens for two seconds, as the visualizer does, and lists the universes with ${name} arriving. Close Unreal first.`,
          el("button", { onclick: checkDmx }, "Check Now"))),
      checkResult()];
  }
  if (relay.error) return notice(relay.error, "error");
  const seen = live.monitor;
  if (!seen) return el("p", { class: "muted" }, `Starting to listen for ${name} on ${relay.address}…`);
  if (!seen.universes.length) {
    return notice(`No DMX is arriving. Openviz is listening for ${name} on ${relay.address}${seen.other ? `; ${plural(seen.other, "packet")} of another kind did arrive` : ""}. Check that the console sends ${name} on the same network as this computer, and the Network Interface setting.`, "");
  }
  if (watched && !seen.universes.some((row) => row.universe === watched)) watched = null;
  const rows = seen.universes.map((row) => el("tr", { class: row.universe === watched ? "chosen" : "", tabindex: "0", role: "button",
    "aria-label": `Universe ${row.universe}: show its levels`,
    onclick: () => { watched = watched === row.universe ? null : row.universe; traced = []; loadLive(); },
    onkeydown: (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); watched = watched === row.universe ? null : row.universe; traced = []; loadLive(); } } },
    el("td", { class: "num" }, String(row.universe)), el("td", { class: "num" }, row.rate.toFixed(0)), el("td", {}, sparkline(row.history)), el("td", { class: "num" }, String(row.slots_in_use)),
    el("td", { class: "num" }, row.still_for < 2 ? "changing" : `${clock(row.still_for)}`),
    el("td", {}, row.sources.map((source) => `${source.name ? `${source.name} · ` : ""}${source.address}${source.priority == null ? "" : ` · priority ${source.priority}`}` +
      (source.per_address ? " per slot" : "")).join(", ") + (row.synchronised ? " · synchronised" : ""))));
  const parts = [
    el("p", { class: "muted" }, `${name} on ${relay.address}: ${plural(seen.universes.length, "universe")}, passed on to the visualizer. Click a universe to see its levels.`),
    el("div", { class: "tablewrap" }, el("table", { class: "live" },
      el("thead", {}, el("tr", {}, el("th", { class: "num" }, "Universe"), el("th", { class: "num" }, "Packets/s"), el("th", {}, "Last 2 Minutes"), el("th", { class: "num" }, "Active Slots"),
        el("th", { class: "num" }, "Unchanged For"), el("th", {}, "Source"))),
      el("tbody", {}, rows)))];
  if (watched && seen.watch && seen.watch.universe === watched) parts.push(levelGrid(seen.watch), traceGraph(seen.trace));
  return parts;
}

// One universe's 512 levels: a cell a slot, lit by how high it is, with the number on the lit ones.
function levelGrid(watch) {
  const grid = el("div", { class: "levels", "aria-label": `Levels of universe ${watch.universe}` });
  for (let slot = 0; slot < 512; slot++) {
    const level = watch.levels[slot] || 0;
    const at = traced.indexOf(slot + 1);
    const cell = el("button", { type: "button", class: at >= 0 ? "traced" : "", title: `Slot ${slot + 1}: ${level}. Click to ${at >= 0 ? "stop drawing it" : "draw it over time"}.`,
      "aria-pressed": String(at >= 0), "aria-label": `Slot ${slot + 1}, level ${level}` }, level ? String(level) : "");
    cell.style.backgroundColor = `rgba(242, 169, 59, ${(level / 255 * 0.9).toFixed(3)})`;    // through the style object: the page's content policy allows that
    if (at >= 0) cell.style.outlineColor = TRACE_COLOURS[at];
    cell.addEventListener("click", () => {
      if (at >= 0) traced.splice(at, 1);
      else if (traced.length < 8) traced.push(slot + 1);
      loadLive();
    });
    grid.append(cell);
  }
  return el("div", {}, el("h4", {}, `Universe ${watch.universe}`), grid,
    el("p", { class: "help" }, "Slots 1–512, 32 per row, as passed to the visualizer. Click slots (up to eight) to draw their levels over the last 30 seconds, as every packet set them."));
}

// The traced slots' levels over the last 30 seconds: a step line each, as levels hold until the next packet.
function traceGraph(trace) {
  if (!traced.length) return null;
  const points = trace && trace.points && trace.slots.join(",") === [...traced].sort((a, b) => a - b).join(",") ? trace.points : [];
  const width = 600, height = 140;
  const x = (seconds) => (width * (1 + seconds / 30)).toFixed(1);
  const y = (level) => (height - 4 - level / 255 * (height - 8)).toFixed(1);
  const grid = [0, 64, 128, 191, 255].map((level) => ["line", { x1: 0, x2: width, y1: y(level), y2: y(level), stroke: "currentColor", "stroke-opacity": 0.12, "vector-effect": "non-scaling-stroke" }]);
  const lines = trace ? trace.slots.map((slot) => {
    const column = trace.slots.indexOf(slot) + 1;
    let path = "";
    points.forEach((point, index) => {
      const level = point[column];
      path += index === 0 ? `M${x(point[0])},${y(level)}` : `H${x(point[0])}V${y(level)}`;
    });
    if (points.length) path += `H${width}`;
    return ["path", { d: path, fill: "none", stroke: TRACE_COLOURS[traced.indexOf(slot)] || "currentColor", "stroke-width": 1.6, "vector-effect": "non-scaling-stroke" }];
  }) : [];
  const now = (slot) => { const last = points[points.length - 1]; return last ? last[trace.slots.indexOf(slot) + 1] : null; };
  return el("div", { class: "trace" },
    el("div", { class: "trace-key" }, traced.map((slot, index) => {
      const swatch = el("span", { class: "swatch" });
      swatch.style.backgroundColor = TRACE_COLOURS[index];
      const level = now(slot);
      return el("span", {}, swatch, `Slot ${slot}${level == null ? "" : `: ${level}`}`);
    }), el("button", { class: "link", onclick: () => { traced = []; loadLive(); } }, "Clear")),
    svgOf(width, height, [...grid, ...lines], `Levels of slots ${traced.join(", ")} over the last 30 seconds`),
    el("div", { class: "trace-axis" }, el("span", {}, "30 s ago"), el("span", {}, "now")),
    !points.length ? el("p", { class: "help" }, "Waiting for levels…") : null);
}

function renderDmx() {
  const s = state.settings;
  const addresses = state.addresses.includes(s.dmx_address) ? state.addresses : [...state.addresses, s.dmx_address];
  put($("dmx"),
    pageHead("DMX Input", "Openviz receives your console's DMX, monitors it and passes it to the visualizer."),
    el("div", { class: "page-notice" }),
    el("div", { class: "group" },
      setting("Protocol", "What your console transmits.", choice("protocol", [["artnet", "Art-Net"], ["sacn", "sACN"]], renderDmx)),
      setting("Network Interface", "The address of this computer on the lighting network. 127.0.0.1 only receives from programs on this computer.",
        el("select", { "aria-label": "Network interface", onchange: (event) => save({ dmx_address: event.target.value }, renderDmx) },
          addresses.map((address) => el("option", { value: address, selected: address === s.dmx_address },
            address === "127.0.0.1" ? "127.0.0.1 (this computer)" : address)))),
      setting("Light Fixtures Without DMX", "Shows every fixture at its default with the dimmer up until DMX arrives, so a rig is visible without a console.",
        toggle("idle_look", "Light fixtures without DMX", renderDmx))),
    el("h2", {}, "Monitor"),
    el("div", { id: "live" }, livePanel()));
  loadLive();
}

// ------------------------------------------------------------------------------- DMX output

// A show's cues and timeline on the real rig as well as in the visualizer. Off whenever Openviz starts.
let runDismissed = null;    // the run whose "Closed" line has been dismissed
let outputTimer = null;
const go_ = (view) => go(view);    // where "go" is a button's name

const rangesOfNumbers = (numbers) => {
  const out = [];
  for (const number of numbers) {
    const last = out[out.length - 1];
    if (last && number === last[1] + 1) last[1] = number; else out.push([number, number]);
  }
  return out.map(([first, last]) => first === last ? String(first) : `${first}\u2013${last}`).join(", ");
};

function showOutputOn(output) {
  const mark = $("output-on");
  if (mark && output) mark.hidden = !output.on;
}

const outputSays = (output) => output.trouble || (output.sending.length ? `Sending ${output.sending.length === 1 ? "universe" : "universes"} ${rangesOfNumbers(output.sending)} to the rig${output.blackout ? ", blacked out" : output.master < 1 ? `, master at ${Math.round(output.master * 100)}%` : ""}.`
  : "Nothing is sent until a show's cues or its timeline run.");

const refreshRun = async () => { try { renderRun(await api("/api/run")); pollRun(); } catch (error) { /* closing */ } };

function blackoutButton(now, took) {
  return el("button", { class: now.blackout ? "small live" : "small", "aria-pressed": String(now.blackout), title: "Every fixture dark, whatever cue is in, until pressed again", onclick: async (event) => {
    event.currentTarget.disabled = true;
    try { const state = await api("/api/cues/grade", { json: { changes: { blackout: !now.blackout } } }); if (took) took(state); else refreshRun(); } catch (error) { refreshRun(); }
  } }, "Blackout");
}

const outputButtons = (output) => [output.sending.length || output.blackout ? blackoutButton(output) : null, el("button", { class: "small", onclick: () => go("output") }, "DMX Output"),
  el("button", { class: "small", onclick: async () => { await api("/api/output", { json: { on: false } }).catch(() => null); refreshRun(); if (!$("view-output").hidden) loadOutput(); } }, icon("stop"), "Switch Off")];

// The master fader and the blackout over the cues, and where the cues go.
function gradeControls(took) {
  const level = el("input", { type: "range", min: 0, max: 100, step: 1, value: 100, "aria-label": "Master", "aria-valuetext": "100%" }), said = el("output", {}, "100%"), dark = el("span"), where = el("span", { class: "muted small-text" });
  let sending = false, wanted = null, touched = 0;
  const tell = async () => {    // one request at a time; what the fader does meanwhile goes in the next
    if (sending) return;
    sending = true;
    while (wanted !== null) {
      const value = wanted;
      wanted = null;
      try { const state = await api("/api/cues/grade", { json: { changes: { master: value / 100 } } }); if (wanted === null) took(state); } catch (error) { break; }
    }
    sending = false;
  };
  level.addEventListener("input", () => { touched = Date.now(); said.textContent = `${level.value}%`; wanted = Number(level.value); tell(); });
  return {
    node: el("div", { class: "grade" }, el("label", { class: "beside" }, el("span", {}, "Master"), level, said), dark, el("span", { class: "grow" }), where),
    show(state) {
      if (Date.now() - touched > 600) { level.value = Math.round(state.master * 100); said.textContent = `${level.value}%`; }
      level.setAttribute("aria-valuetext", said.textContent);
      if (dark.dataset.on !== String(state.blackout)) { dark.dataset.on = String(state.blackout); put(dark, blackoutButton(state, took)); }
      const text = state.output ? "In the visualizer and on the rig." : "In the visualizer only.";
      if (where.dataset.said !== text) { where.dataset.said = text; put(where, `${text} `, el("button", { class: "link", onclick: () => go_("output") }, "DMX Output")); }
    } };
}

async function loadOutput() {
  clearTimeout(outputTimer);
  if ($("view-output").hidden) return;
  try { state.output = await api("/api/output"); } catch (error) { outputTimer = setTimeout(loadOutput, 3000); return; }
  if ($("output-live")) put($("output-live"), outputPanel());
  outputTimer = setTimeout(loadOutput, document.hidden ? 5000 : 1000);
}

function outputPanel() {
  const output = state.output, s = state.settings;
  const name = s.output_protocol === "sacn" ? "sACN" : "Art-Net";
  const universes = s.output_universes.trim() ? `universes ${s.output_universes}` : "every universe of the show";
  const where = s.output_to ? `to ${s.output_to}` : s.output_protocol === "sacn" ? `by multicast on ${s.output_address}, priority ${s.output_priority}` : `by broadcast on ${s.output_address}`;
  const change = async (on, told) => {
    try { state.output = await api("/api/output", { json: { on } }); refreshRun(); } catch (error) { if (told) throw error; pageNotice().replaceChildren(notice(error.message, "error")); }
    renderOutput();
  };
  const ask = () => dialog("Switch DMX Output On", (close) => {
    const told = el("div"), on = el("button", { class: "danger" }, "Switch On");
    on.addEventListener("click", busy(on, async () => { await change(true, told); close(); }, told));
    return [[el("p", {}, el("b", {}, "Real fixtures will light up and move when cues run.")),
      el("p", {}, `Openviz will send ${universes} as ${name}, ${where}, while a show's cues or its timeline run: also when they are started by a rule, the schedule, OSC, or a phone.`),
      el("p", {}, "Make sure nobody is working on the rig or in the way of it."),
      output.show ? notice(`The cues of ${bare(output.show)} are running now: they go to the rig at once.`, "") : null, told], [el("button", { onclick: close, autofocus: true }, "Cancel"), on]];
  });
  const clashes = (say, words) => {
    const rows = output.others.filter((row) => row.say === say);
    if (!rows.length) return null;
    const names = [...new Set(rows.flatMap((row) => row.sources))].join(", "), top = Math.max(...rows.map((row) => row.priority || 0));
    return notice(words(`${rows.length === 1 ? "universe" : "universes"} ${rangesOfNumbers(rows.map((row) => row.universe))}`, names, top), say === "openviz" ? "info" : "");
  };
  return [
    el("div", { class: output.on ? "card output-card on" : "card output-card" }, el("div", { class: "card-body toolbar", "aria-live": "polite" },
      el("div", { class: "grow" }, el("div", { class: "cue-now" }, output.on ? "On" : "Off"), el("div", { class: "muted small-text" }, output.on ? outputSays(output) : "Cues play in the visualizer only.")),
      output.on ? [output.sending.length || output.blackout ? blackoutButton(output, () => loadOutput()) : null, el("button", { class: "primary", onclick: () => change(false) }, icon("stop"), "Switch Off")]
        : el("button", { class: "primary", disabled: !s.output_address, onclick: ask }, "Switch On…"))),
    !output.on && output.trouble ? notice(output.trouble, "error") : null,
    !output.networks.length ? notice("This computer is not on any network, so there is nowhere to send DMX.", "") : !s.output_address ? notice("Choose the network the rig is on first.", "info") : null,
    clashes("both", (which, who) => s.output_protocol === "sacn" ? `${who} also sends ${which}, at the same priority. Receivers then merge the two, the higher level of each slot winning. Give Openviz a higher priority to have the say, or a lower one to leave it to the console.`
      : `${who} also sends ${which}. Art-Net has no priorities: receivers merge the two or switch between them. Stop the console's output on these universes, or use sACN.`),
    clashes("console", (which, who, top) => `${who} also sends ${which}, at priority ${top}. The rig follows that and not Openviz until it stops.`),
    clashes("openviz", (which, who, top) => `${who} also sends ${which}, at priority ${top}. While cues run, the rig follows Openviz, and ${who} again once they are released.`)];
}

function renderOutput() {
  if (!state.output) return put($("output"), pageHead("DMX Output"), notice("Quit Openviz and open it again: it has been updated since this window opened.", "info"));
  const s = state.settings, networks = state.output.networks;
  const addresses = !s.output_address || networks.includes(s.output_address) ? networks : [...networks, s.output_address];
  const box = (key, label, kind, more = {}) => {
    const input = el("input", Object.assign({ type: "text", class: kind, value: String(s[key]), "aria-label": label, autocomplete: "off", spellcheck: "false" }, more));
    input.addEventListener("change", () => {
      const value = key === "output_priority" ? Number(input.value.trim()) : input.value;
      if (key === "output_priority" && !Number.isInteger(value)) { pageNotice().replaceChildren(notice("An sACN priority is a number from 1 to 200.", "error")); return; }
      pageNotice().replaceChildren();
      save({ [key]: value }, renderOutput);
    });
    return input;
  };
  put($("output"),
    pageHead("DMX Output", "Sends a show's own cues and timeline to the real rig, as a console would."),
    el("div", { class: "page-notice" }),
    el("div", { id: "output-live", class: "stack" }, outputPanel()),
    el("h2", {}, "Where It Goes"),
    el("div", { class: "group" },
      setting("Protocol", "What the rig's receivers take.", choice("output_protocol", [["sacn", "sACN"], ["artnet", "Art-Net"]], renderOutput)),
      setting("Network Interface", "The address of this computer on the lighting network.",
        el("select", { "aria-label": "Network interface for output", onchange: (event) => save({ output_address: event.target.value }, renderOutput) },
          s.output_address ? null : el("option", { value: "", selected: true }, "Choose…"), addresses.map((address) => el("option", { value: address, selected: address === s.output_address }, networks.includes(address) ? address : `${address} (not connected)`)))),
      setting("Universes", "Such as 1-4, 7. Leave it empty to send every universe the cues hold.", box("output_universes", "Universes to send", "mid", { placeholder: "All" })),
      s.output_protocol === "sacn" ? setting("Priority", "From 1 to 200; consoles usually send at 100. The highest has the say, equal ones are merged.", box("output_priority", "sACN priority", "narrow", { inputmode: "numeric" })) : null,
      setting("Receivers", `The addresses of single receivers, such as 10.0.0.5, 10.0.0.6. Leave it empty to reach all of them by ${s.output_protocol === "sacn" ? "multicast" : "broadcast"}.`, box("output_to", "Receivers", "mid", { placeholder: "All" }))),
    el("details", { class: "how" }, el("summary", {}, "How output works"),
      el("p", {}, el("b", {}, "What is sent. "), "What the visualizer is shown while cues or the timeline run, and nothing else: no recordings, and not what the console sends. Universes keep their numbers."),
      el("p", {}, el("b", {}, "Taking over. "), "The first cue comes in from what the console is sending at that moment, so lights do not go dark in between. When the cues are released, their dimmers fade out; then the output ends and the console's DMX counts again."),
      el("p", {}, el("b", {}, "Safety. "), "Output is off whenever Openviz starts, and is only switched on here. If Openviz or this computer stops, receivers do what they are set to do when DMX is lost.")));
  loadOutput();
}

// --------------------------------------------------------------------------------- recordings

// Recording what arrives, playing a recording back to the visualizer, and videos.
let takes = null;        // what /api/recordings last said
let takesTimer = null;
let takesNotice = null;

async function loadTakes() {
  clearTimeout(takesTimer);
  try { takes = await api("/api/recordings"); } catch (error) { takes = { recordings: [], state: {}, error: error.message }; }
  if ($("takes")) put($("takes"), takesPanel());
  // While something is running the figures move: look again in a second.
  if (!$("view-recordings").hidden && (takes.state.recording || takes.state.playing)) takesTimer = setTimeout(loadTakes, 1000);
}

async function takeAction(path, body, said) {
  takesNotice = null;
  try {
    const answer = await api(path, { json: body || {} });
    if (said) takesNotice = notice(said(answer), "ok");
  } catch (error) { takesNotice = notice(error.message, "error"); }
  loadTakes();
}

// Custom Crop: a frame of a screen's NDI stream, or its still picture, with the part the screen shows
// drawn on it (owner, 2026-10-27: "see a preview of the ndi feed and essentially draw out what part of
// it you want on the screen. also allow you to input the size by pixel. similar to what you can do in
// resolume"; then "needs a rotation option" and "an undo button for if you mess up the crop"). Drag to
// draw a part, drag inside it to move it, drag its edges and corners to size it and its round handle to
// rotate it, or type it in the source's own pixels. An upright part is kept as shares of the picture
// (`part`), a rotated one as a map (its corner and its steps across and down, as a media server's map is).
function partDialog(name, screen, target, label, extent, send, others = []) {
  const section = screen.sections.indexOf(target);
  const query = `name=${encodeURIComponent(name)}&id=${encodeURIComponent(screen.id)}${section >= 0 ? `&section=${section}` : ""}`;
  const live = isStream(target.source);
  dialog(`Custom Crop · ${label}`, (close) => {
    let W = 0, H = 0;               // the source's size in pixels, once known
    let rect = null;                // the part before rotation, in the source's pixels: x, y, w, h
    let turn = 0;                   // its rotation about its middle, degrees clockwise
    // A map that is no rotated rectangle (slanted or mirrored) is shown dashed, as it is, until a part replaces it.
    let mapped = false;
    let start = null;               // as it was when the window opened: Apply sends nothing if it still is
    const history = [], future = [];    // Undo and Redo
    const outline = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    outline.setAttribute("class", "part-map");
    outline.setAttribute("viewBox", "0 0 100 100");
    outline.setAttribute("preserveAspectRatio", "none");
    if (target.map) {
      const [cx, cy, ax, ay, dx, dy] = target.map;
      const polygon = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
      polygon.setAttribute("points", [[cx, cy], [cx + ax, cy + ay], [cx + ax + dx, cy + ay + dy], [cx + dx, cy + dy]].map(([x, y]) => `${x * 100},${y * 100}`).join(" "));
      polygon.setAttribute("vector-effect", "non-scaling-stroke");
      outline.append(polygon);
    }
    // The other screens that show this picture or stream, each where its part lies: to line this one up with them.
    const corners = (one) => {
      if (one.map) {
        const [cx, cy, ax, ay, dx, dy] = one.map;
        return [[cx, cy], [cx + ax, cy + ay], [cx + ax + dx, cy + ay + dy], [cx + dx, cy + dy]];
      }
      const [l, t, r, b] = one.part;
      return [[l, t], [r, t], [r, b], [l, b]];
    };
    const ghosts = el("div", { class: "part-ghosts" });
    const ghostLines = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    ghostLines.setAttribute("viewBox", "0 0 100 100");
    ghostLines.setAttribute("preserveAspectRatio", "none");
    ghosts.append(ghostLines);
    for (const one of others) {
      const points = corners(one);
      const polygon = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
      polygon.setAttribute("points", points.map(([x, y]) => `${x * 100},${y * 100}`).join(" "));
      polygon.setAttribute("vector-effect", "non-scaling-stroke");
      ghostLines.append(polygon);
      const tag = el("span", { class: "part-ghost-name" }, one.label);
      tag.style.left = `${points.reduce((sum, [x]) => sum + x, 0) / 4 * 100}%`;
      tag.style.top = `${points.reduce((sum, [, y]) => sum + y, 0) / 4 * 100}%`;
      ghosts.append(tag);
    }
    const guideLines = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    guideLines.setAttribute("class", "part-guides");
    guideLines.setAttribute("preserveAspectRatio", "none");
    const showOthers = el("input", { type: "checkbox", checked: true, "aria-label": "Show other screens on this source",
      onchange: () => { ghosts.hidden = !showOthers.checked; } });
    const snapping = el("input", { type: "checkbox", checked: true, "aria-label": "Snap to edges" });
    const pointer = el("span", { class: "muted small-text num part-pointer" });
    const shape = extent[1] / extent[0];    // the screen's height over its width: an undistorted part has the same
    const clamp = (value, low, high) => Math.min(Math.max(value, low), high);
    const said = el("div");
    const stage = el("div", { class: "part-stage", tabindex: "0", "aria-label": "The picture, with the part on it" });
    const box = el("div", { class: "part-box" }, ["n", "s", "e", "w", "ne", "nw", "se", "sw", "rot"].map((edge) =>
      el("span", { class: `handle ${edge}`, "data-edge": edge, title: edge === "rot" ? "Drag to rotate (Shift: in steps of 15°)" : "" })));
    const number = (key, title, step) => el("input", { type: "number", class: "narrow", step, "aria-label": title, onchange: () => typed(key) });
    const inputs = { x: number("x", "X, pixels", "1"), y: number("y", "Y, pixels", "1"), w: number("w", "Width, pixels", "1"), h: number("h", "Height, pixels", "1"),
                     turn: number("turn", "Rotation, degrees", "any") };
    const lock = el("input", { type: "checkbox", "aria-label": "Keep the screen's shape" });
    const facts = el("p", { class: "muted small-text" });
    const undoButton = el("button", { class: "small", disabled: true, title: "Undo (⌘Z)", onclick: () => step(history, future) }, "Undo");
    const redoButton = el("button", { class: "small", disabled: true, title: "Redo (⇧⌘Z)", onclick: () => step(future, history) }, "Redo");
    const sizeOf = { w: el("input", { type: "number", class: "narrow", min: "1", step: "1", "aria-label": "Source width, pixels" }),
                     h: el("input", { type: "number", class: "narrow", min: "1", step: "1", "aria-label": "Source height, pixels" }) };
    const byHand = el("div", { class: "fields tight", hidden: true },
      el("label", { class: "field" }, el("span", {}, "Source Width (px)"), sizeOf.w), el("label", { class: "field" }, el("span", {}, "Source Height (px)"), sizeOf.h),
      el("button", { class: "small", onclick: () => { if (Number(sizeOf.w.value) > 0 && Number(sizeOf.h.value) > 0) known(Math.round(Number(sizeOf.w.value)), Math.round(Number(sizeOf.h.value)), null); } }, "Use This Size"));

    // Geometry: the part's middle, and its own across and down directions at its rotation.
    const middle = (r) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2 });
    const axes = (degrees) => {
      const a = degrees * Math.PI / 180;
      return { u: { x: Math.cos(a), y: Math.sin(a) }, v: { x: -Math.sin(a), y: Math.cos(a) } };
    };
    const upright = () => Math.abs(turn) < 1e-9;
    const tidyTurn = (degrees) => { const t = ((degrees % 360) + 540) % 360 - 180; return Math.abs(t) < 1e-9 ? 0 : +t.toFixed(2); };
    function fit(r) {
      if (upright()) {    // inside the picture, at least a pixel
        const w = clamp(r.w, 1, W), h = clamp(r.h, 1, H);
        return { x: clamp(r.x, 0, W - w), y: clamp(r.y, 0, H - h), w, h };
      }
      // Rotated, it may reach past the picture's edges (what lies there is black); its middle stays on it.
      const most = Math.hypot(W, H), w = clamp(r.w, 1, most), h = clamp(r.h, 1, most), c = middle(r);
      return { x: clamp(c.x, 0, W) - w / 2, y: clamp(c.y, 0, H) - h / 2, w, h };
    }
    const whole = (r) => ({ x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.w), h: Math.round(r.h) });
    // A map read as a rotated rectangle, if it is one: its across and down at right angles and not mirrored.
    function fromMap(map) {
      const a = { x: map[2] * W, y: map[3] * H }, d = { x: map[4] * W, y: map[5] * H };
      const w = Math.hypot(a.x, a.y), h = Math.hypot(d.x, d.y);
      if (w < 1e-6 || h < 1e-6 || Math.abs((a.x * d.x + a.y * d.y) / (w * h)) > 0.01 || a.x * d.y - a.y * d.x <= 0) return null;
      const c = { x: map[0] * W + (a.x + d.x) / 2, y: map[1] * H + (a.y + d.y) / 2 };
      return { rect: { x: c.x - w / 2, y: c.y - h / 2, w, h }, turn: tidyTurn(Math.atan2(a.y, a.x) * 180 / Math.PI) };
    }
    function toMap() {
      const c = middle(rect), { u, v } = axes(turn);
      const a = { x: u.x * rect.w, y: u.y * rect.w }, d = { x: v.x * rect.h, y: v.y * rect.h };
      const share = (value) => +value.toFixed(7);
      return [share((c.x - (a.x + d.x) / 2) / W), share((c.y - (a.y + d.y) / 2) / H), share(a.x / W), share(a.y / H), share(d.x / W), share(d.y / H)];
    }

    // Undo and Redo: every change keeps what was before it.
    const snapshot = () => JSON.stringify({ rect, turn, mapped });
    const restore = (state) => { ({ rect, turn, mapped } = JSON.parse(state)); render(); };
    function changing(work) {
      const before = snapshot();
      work();
      if (snapshot() !== before) { history.push(before); future.length = 0; }
      render();
    }
    function step(from, to) {
      if (!from.length) return;
      to.push(snapshot());
      restore(from.pop());
    }
    let nudged = 0;    // when an arrow key last moved the part: a run of them is one step to undo
    function onKey(event) {
      if (!stage.isConnected) { document.removeEventListener("keydown", onKey); return; }
      if (event.target.tagName === "INPUT" || event.target.tagName === "SELECT") return;
      const arrow = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
      if (arrow && rect && !mapped && !event.metaKey && !event.ctrlKey) {
        event.preventDefault();
        const by = event.shiftKey ? 10 : 1, before = snapshot();
        rect = fit({ ...rect, x: rect.x + arrow[0] * by, y: rect.y + arrow[1] * by });
        if (snapshot() !== before && Date.now() - nudged > 1000) { history.push(before); future.length = 0; }
        nudged = Date.now();
        render();
        return;
      }
      if (event.key.toLowerCase() !== "z" || !(event.metaKey || event.ctrlKey)) return;
      event.preventDefault();
      if (event.shiftKey) step(future, history); else step(history, future);
    }
    document.addEventListener("keydown", onKey);

    function render() {
      undoButton.disabled = !history.length;
      redoButton.disabled = !future.length;
      const long = Math.hypot(W, H);
      guideLines.replaceChildren(...guides.map(({ at, along }) => {
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
        for (const [key, value] of Object.entries({ x1: at.x - along.x * long, y1: at.y - along.y * long, x2: at.x + along.x * long, y2: at.y + along.y * long })) line.setAttribute(key, value);
        line.setAttribute("vector-effect", "non-scaling-stroke");
        return line;
      }));
      if (!rect) return;
      box.hidden = mapped;
      outline.style.display = mapped ? "" : "none";
      if (mapped) {
        for (const key of Object.keys(inputs)) inputs[key].value = "";
        facts.replaceChildren("Now: a part from a media server's map that is slanted or mirrored (dashed). Drawing or typing a part replaces it.");
        return;
      }
      Object.assign(box.style, { left: `${rect.x / W * 100}%`, top: `${rect.y / H * 100}%`, width: `${rect.w / W * 100}%`, height: `${rect.h / H * 100}%`,
        transform: upright() ? "" : `rotate(${turn}deg)` });
      for (const key of ["x", "y", "w", "h"]) if (document.activeElement !== inputs[key]) inputs[key].value = String(Math.round(rect[key]));
      if (document.activeElement !== inputs.turn) inputs.turn.value = String(turn);
      const off = (rect.h / rect.w) / shape - 1;
      facts.replaceChildren(`Part ${Math.round(rect.w)} × ${Math.round(rect.h)} of ${W} × ${H} pixels${upright() ? "" : `, rotated ${turn}°`}. The screen is ${Lengths.say(extent[0] / 1000)} × ${Lengths.say(extent[1] / 1000)}`,
        Math.abs(off) > 0.02 ? `: the picture is stretched ${off > 0 ? "across" : "up and down"} by ${Math.round(Math.abs(off) * 100)}% to fit it.` : ", the same shape: nothing is stretched.");
    }
    // A typed number; with the screen's shape kept, a width typed sets the height and a height the width.
    function typed(key) {
      if (!W) return;
      changing(() => {
        mapped = false;
        if (key === "turn") {
          const value = Number(inputs.turn.value);
          if (Number.isFinite(value)) turn = tidyTurn(value);
          rect = fit(rect);
          return;
        }
        // A field left empty (as they all are while a slanted map is shown) keeps what the part has.
        const read = (field, otherwise) => (inputs[field].value.trim() !== "" && Number.isFinite(Number(inputs[field].value)) ? Number(inputs[field].value) : otherwise);
        const r = { x: read("x", rect.x), y: read("y", rect.y), w: read("w", rect.w), h: read("h", rect.h) };
        if (lock.checked && key === "w") r.h = r.w * shape;
        if (lock.checked && key === "h") r.w = r.h / shape;
        if (lock.checked && upright() && (r.w > W || r.h > H)) {    // too large for the picture: the largest of its shape
          const scale = Math.min(W / r.w, H / r.h);
          r.w *= scale;
          r.h *= scale;
        }
        rect = whole(fit(r));
      });
    }
    // The screen's shape, about the part's middle, as large as the picture allows.
    function screenShape(r) {
      let w = r.w, h = w * shape;
      if (h > H) { h = H; w = h / shape; }
      if (w > W) { w = W; h = w * shape; }
      return fit({ x: r.x + (r.w - w) / 2, y: r.y + (r.h - h) / 2, w, h });
    }
    function known(width, height, picture) {
      const was = rect && W ? { x: rect.x / W, y: rect.y / H, w: rect.w / W, h: rect.h / H } : null;
      W = width;
      H = height;
      const blank = picture ? null : el("div", { class: "part-blank" });
      if (blank) blank.style.aspectRatio = `${W} / ${H}`;    // set as a property: the page's policy refuses style attributes
      guideLines.setAttribute("viewBox", `0 0 ${W} ${H}`);
      stage.replaceChildren(picture || blank, ghosts, outline, box, guideLines);
      byHand.hidden = true;
      if (was) {    // a new frame: the part as it was, at the frame's size
        rect = { x: was.x * W, y: was.y * H, w: was.w * W, h: was.h * H };
      } else {
        const read = target.map ? fromMap(target.map) : null;
        mapped = !!target.map && !read;
        if (read) ({ rect, turn } = read);
        else {
          const part = target.map ? [0, 0, 1, 1] : target.part;
          rect = whole(fit({ x: part[0] * W, y: part[1] * H, w: (part[2] - part[0]) * W, h: (part[3] - part[1]) * H }));
        }
        start = snapshot();
      }
      render();
    }
    async function frame() {
      if (target.source === "film") {    // nothing to look at: the part is typed, against the film's size
        said.replaceChildren(notice("A video file has no preview here. Give its size in pixels, then the part.", "info"));
        sizeOf.w.value = sizeOf.w.value || "1920";
        sizeOf.h.value = sizeOf.h.value || "1080";
        byHand.hidden = false;
        return;
      }
      said.replaceChildren(notice(live ? `Getting a frame from ${target.value}…` : "Opening the picture…", "info"));
      try {
        const response = await fetch(`/api/screen/preview?${query}`, { headers: { "X-Launcher-Token": token } });
        if (!response.ok) {
          let answer = {};
          try { answer = await response.json(); } catch (error) { /* not JSON */ }
          throw new Error(answer.error || `Something went wrong (${response.status}).`);
        }
        const url = URL.createObjectURL(await response.blob());
        const picture = el("img", { alt: "", draggable: "false" });
        picture.addEventListener("load", () => { known(picture.naturalWidth, picture.naturalHeight, picture); said.replaceChildren(); }, { once: true });
        picture.src = url;
      } catch (error) {
        said.replaceChildren(notice(`${error.message} The part can still be given in pixels: say the source's size.`, "error"));
        if (!W) byHand.hidden = false;
      }
    }

    // Dragging: on the part moves it, on a handle sizes or rotates it, anywhere else draws a new one. All of
    // it is worked out along the part's own across and down, so it holds at any rotation.
    let drag = null;
    const at = (event) => {
      const area = stage.getBoundingClientRect();
      return { x: clamp((event.clientX - area.left) / area.width * W, 0, W), y: clamp((event.clientY - area.top) / area.height * H, 0, H) };
    };
    // Snapping. The places snapped to: the picture's corners, the middles of its edges and its middle, and the
    // same of every other screen's part on this source (2026-10-27: upright only at first, so the owner's
    // diamond strips, all rotated, never snapped). The part's edges and middle snap along its own across and
    // down onto lines through those places parallel to its edges: upright, onto the picture's edges and the
    // upright parts'; rotated, onto the edges of parts at its rotation. Each snap is drawn as a guide line.
    const places = () => {
      const found = [[0, 0], [W / 2, 0], [W, 0], [0, H / 2], [W / 2, H / 2], [W, H / 2], [0, H], [W / 2, H], [W, H]];
      if (showOthers.checked) {
        for (const one of others) {
          const p = corners(one).map(([x, y]) => [x * W, y * H]);
          p.forEach((q, i) => { const n = p[(i + 1) % 4]; found.push(q, [(q[0] + n[0]) / 2, (q[1] + n[1]) / 2]); });
          found.push([(p[0][0] + p[2][0]) / 2, (p[0][1] + p[2][1]) / 2]);
        }
      }
      return found.map(([x, y]) => ({ x, y }));
    };
    const reach = () => 8 * W / stage.getBoundingClientRect().width;    // 8 pixels of the window, in the source's
    const snaps = (event) => snapping.checked && !event.altKey;          // Option (Alt) held: free
    let guides = [];    // the snaps made: lines through a place, along a direction
    // How far to go along `axis` so that one of `values` (places along it, measured from `origin`) meets the
    // line through a place square to the axis: { by, at }, or null if none is near enough.
    function nearest(values, axis, origin) {
      let best = null, gap = reach();
      for (const place of places()) {
        const t = (place.x - origin.x) * axis.x + (place.y - origin.y) * axis.y;
        for (const value of values) if (Math.abs(t - value) < gap) { gap = Math.abs(t - value); best = { by: t - value, at: place }; }
      }
      return best;
    }
    // A point snapped along the part's across and down.
    function snapPoint(p) {
      const { u, v } = axes(turn);
      let q = { ...p };
      for (const [axis, other] of [[u, v], [v, u]]) {
        const found = nearest([0], axis, q);
        if (found) { q = { x: q.x + axis.x * found.by, y: q.y + axis.y * found.by }; guides.push({ at: found.at, along: other }); }
      }
      return q;
    }
    // Rotation snaps to every 45° and to the other parts' rotations (and square to them).
    function snapTurn(degrees) {
      const angles = [-180, -135, -90, -45, 0, 45, 90, 135, 180];
      if (showOthers.checked) {
        for (const one of others) {
          const [[x0, y0], [x1, y1]] = corners(one);
          const a = Math.atan2((y1 - y0) * H, (x1 - x0) * W) * 180 / Math.PI;
          angles.push(a, a + 90, a - 90, a + 180, a - 180);
        }
      }
      let best = degrees, gap = 2.5;
      for (const a of angles) if (Math.abs(a - degrees) < gap) { gap = Math.abs(a - degrees); best = a; }
      return best;
    }
    stage.addEventListener("pointerdown", (event) => {
      if (!W) return;
      const point = at(event);
      guides = [];
      const from = snaps(event) && !event.target.dataset.edge ? snapPoint(point) : point;
      guides = [];
      const mode = event.target.dataset.edge || (box.contains(event.target) && !mapped ? "move" : "draw");
      drag = { mode, from, was: { ...rect }, before: snapshot(), down: { x: event.clientX, y: event.clientY }, moved: false };
      stage.setPointerCapture(event.pointerId);
      stage.focus();    // keys (arrows, ⌘Z) go to the part, and Enter or Space no longer reach the window's buttons
      event.preventDefault();
    });
    stage.addEventListener("pointermove", (event) => {
      const point = at(event);
      if (W) pointer.textContent = `${Math.round(point.x)}, ${Math.round(point.y)} px`;
      if (!drag) return;
      // A click is no drag: nothing changes until the pointer has moved a few pixels.
      if (!drag.moved && Math.hypot(event.clientX - drag.down.x, event.clientY - drag.down.y) < 4) return;
      drag.moved = true;
      mapped = false;
      guides = [];
      const snap = snaps(event);
      // A part being drawn: its far corner onto a line near it.
      const now = snap && drag.mode === "draw" ? snapPoint(point) : point;
      const was = drag.was, c = middle(was), { u, v } = axes(turn);
      const along = (p, axis) => (p.x - c.x) * axis.x + (p.y - c.y) * axis.y;
      let r;
      if (drag.mode === "rot") {
        const degrees = Math.atan2(now.y - c.y, now.x - c.x) * 180 / Math.PI + 90;
        turn = tidyTurn(event.shiftKey ? Math.round(degrees / 15) * 15 : snap ? snapTurn(degrees) : Math.round(degrees * 10) / 10);
        r = was;
      } else if (drag.mode === "move") {
        r = { ...was, x: was.x + now.x - drag.from.x, y: was.y + now.y - drag.from.y };
        if (snap) {    // its edges or its middle, along its own across and down, onto a line through a place
          for (const [axis, other, half] of [[u, v, r.w / 2], [v, u, r.h / 2]]) {
            const found = nearest([-half, 0, half], axis, middle(r));
            if (found) { r.x += axis.x * found.by; r.y += axis.y * found.by; guides.push({ at: found.at, along: other }); }
          }
        }
      } else if (drag.mode === "draw") {
        const d = { x: now.x - drag.from.x, y: now.y - drag.from.y };
        const du = d.x * u.x + d.y * u.y, dv = d.x * v.x + d.y * v.y;
        const w = Math.abs(du), h = lock.checked ? w * shape : Math.abs(dv);
        const mid = { x: drag.from.x + (Math.sign(du) * u.x * w + (Math.sign(dv) || 1) * v.x * h) / 2,
                      y: drag.from.y + (Math.sign(du) * u.y * w + (Math.sign(dv) || 1) * v.y * h) / 2 };
        r = { x: mid.x - w / 2, y: mid.y - h / 2, w, h };
      } else {
        // An edge or a corner, in the part's own terms: the opposite edge stays where it is.
        let left = -was.w / 2, right = was.w / 2, top = -was.h / 2, bottom = was.h / 2;
        const lu = along(now, u), lv = along(now, v);
        if (drag.mode.includes("w")) left = Math.min(lu, right - 1);
        if (drag.mode.includes("e")) right = Math.max(lu, left + 1);
        if (drag.mode.includes("n")) top = Math.min(lv, bottom - 1);
        if (drag.mode.includes("s")) bottom = Math.max(lv, top + 1);
        if (snap) {    // the edges being dragged onto a line through a place, parallel to them
          const edge = (value, axis, other) => {
            const found = nearest([value], axis, c);
            if (!found) return value;
            guides.push({ at: found.at, along: other });
            return value + found.by;
          };
          if (drag.mode.includes("w")) left = Math.min(edge(left, u, v), right - 1);
          if (drag.mode.includes("e")) right = Math.max(edge(right, u, v), left + 1);
          if (drag.mode.includes("n")) top = Math.min(edge(top, v, u), bottom - 1);
          if (drag.mode.includes("s")) bottom = Math.max(edge(bottom, v, u), top + 1);
        }
        if (upright()) {    // not past the picture's edges
          left = Math.max(left, -c.x); right = Math.min(right, W - c.x);
          top = Math.max(top, -c.y); bottom = Math.min(bottom, H - c.y);
        }
        if (lock.checked) {
          // The edge being dragged sets the size, the screen's shape the other side.
          if (drag.mode === "n" || drag.mode === "s") right = left + (bottom - top) / shape;
          else if (drag.mode.includes("n")) top = bottom - (right - left) * shape;
          else bottom = top + (right - left) * shape;
        }
        const w = right - left, h = bottom - top, mu = (left + right) / 2, mv = (top + bottom) / 2;
        const mid = { x: c.x + u.x * mu + v.x * mv, y: c.y + u.y * mu + v.y * mv };
        r = { x: mid.x - w / 2, y: mid.y - h / 2, w, h };
      }
      rect = fit(r);
      render();
    });
    const done = () => {
      if (!drag) return;
      guides = [];
      const before = drag.before;
      if (!drag.moved) { drag = null; return; }
      drag = null;
      if (upright()) rect = whole(rect);
      if (snapshot() !== before) { history.push(before); future.length = 0; }
      render();
    };
    stage.addEventListener("pointerleave", () => { if (!drag) pointer.textContent = ""; });
    stage.addEventListener("pointerup", done);
    stage.addEventListener("pointercancel", done);
    lock.addEventListener("change", () => { if (lock.checked && rect && !mapped) changing(() => { rect = screenShape(rect); if (upright()) rect = whole(rect); }); });

    const apply = el("button", { class: "primary", onclick: busy(null, async () => {
      if (!rect || mapped || snapshot() === start) return close();    // nothing changed: the part, or the map, as it was
      if (upright()) {
        const share = (value) => +value.toFixed(6);
        await send({ part: [share(rect.x / W), share(rect.y / H), share((rect.x + rect.w) / W), share((rect.y + rect.h) / H)] });
      } else {
        await send({ map: toMap() });
      }
      close();
    }, said) }, "Apply");
    const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
    frame();
    return [[
      stage, said, byHand,
      el("div", { class: "fields tight" }, field("X (px)", inputs.x), field("Y (px)", inputs.y), field("Width (px)", inputs.w), field("Height (px)", inputs.h),
        field("Rotation (°)", inputs.turn), el("label", { class: "check" }, lock, el("span", {}, "Keep the screen's shape"))),
      el("div", { class: "button-row" },
        undoButton, redoButton,
        el("button", { class: "small", onclick: () => { if (W) changing(() => { mapped = false; turn = 0; rect = { x: 0, y: 0, w: W, h: H }; }); } }, "Whole Picture"),
        el("button", { class: "small", onclick: () => { if (W && !mapped) changing(() => { rect = screenShape(rect); if (upright()) rect = whole(rect); }); } }, "Screen's Shape"),
        el("button", { class: "small", onclick: () => { if (W && !mapped) changing(() => { turn = tidyTurn(turn + 90); rect = fit(rect); }); } }, "Rotate 90°"),
        el("button", { class: "small", title: "The part's middle on the picture's middle", onclick: () => { if (W && !mapped) changing(() => { rect = fit({ ...rect, x: (W - rect.w) / 2, y: (H - rect.h) / 2 }); if (upright()) rect = whole(rect); }); } }, "Centre"),
        el("button", { class: "small", title: "As it was when this window opened", onclick: () => { if (start && snapshot() !== start) changing(() => { ({ rect, turn, mapped } = JSON.parse(start)); }); } }, "Revert"),
        live ? el("button", { class: "small", onclick: frame }, "New Frame") : null),
      el("div", { class: "button-row" },
        el("label", { class: "check" }, snapping, el("span", {}, "Snap to Edges")),
        others.length ? el("label", { class: "check" }, showOthers, el("span", {}, `Show Other Screens on This ${live ? "Stream" : "Source"} (${others.length})`)) : null,
        pointer),
      facts,
      el("p", { class: "help" }, `Drag on the picture to draw the part, inside it to move it, on its edges or corners to size it, and on the round handle to rotate it about its middle (with Shift, in steps of 15°). Edges snap to the picture's edges and middle and to the other screens' parts; hold Option (Alt) to place freely. Arrow keys move the part a pixel at a time, ten with Shift; ⌘Z undoes. X and Y are its top left corner before rotation. Pixels are the ${live ? "stream's" : "picture's"} own; the screen keeps the part as a share of the picture, so it holds if the size changes.`),
    ], [el("button", { onclick: close }, "Cancel"), apply]];
  }, { wide: true });
}

// Keeping a part of a recording as a recording of its own, to render that part alone.
function trimDialog(take) {
  dialog("Trim Recording", (close) => {
    const said = el("div");
    const box = (label, value) => el("input", { type: "number", min: "0", step: "0.1", value: String(value), "aria-label": label, class: "wide" });
    const start = box("Start, seconds", 0);
    const end = box("End, seconds", take.seconds);
    const keep = el("button", { class: "primary" }, "Keep This Part");
    keep.addEventListener("click", busy(keep, async () => {
      const answer = await api("/api/recording/trim", { json: { name: take.name, start: Number(start.value), end: Number(end.value) } });
      close();
      takesNotice = notice(`Kept ${clock(answer.seconds)} as ${answer.name.replace(/\.dmxrec$/, "")}.`, "ok");
      loadTakes();
    }, said));
    const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
    return [[el("p", { class: "muted" }, `${take.name.replace(/\.dmxrec$/, "")} is ${clock(take.seconds)} long. The part is kept as a new recording that starts with the look as it stood at its start; this one stays as it is.`),
      el("div", { class: "grid2" }, field("Start (s)", start), field("End (s)", end)), said],
      [el("button", { onclick: close }, "Cancel"), keep]];
  });
}

// Two recordings played together as one: a console's and a media server's pixels, say, recorded apart.
function combineDialog(take) {
  const others = takes.recordings.filter((other) => other.name !== take.name && !other.error && other.frames);
  dialog("Combine Recordings", (close) => {
    const said = el("div");
    const pick = el("select", { "aria-label": "Recording to play with it", class: "wide" },
      others.map((other) => el("option", { value: other.name }, `${other.name.replace(/\.dmxrec$/, "")} (${clock(other.seconds)})`)));
    const offset = el("input", { type: "number", step: "0.1", value: "0", "aria-label": "Offset, seconds", class: "wide" });
    const join = el("button", { class: "primary", disabled: !others.length }, "Combine");
    join.addEventListener("click", busy(join, async () => {
      const answer = await api("/api/recording/combine", { json: { name: take.name, with: pick.value, offset: Number(offset.value) } });
      close();
      takesNotice = notice(`Combined as ${answer.name.replace(/\.dmxrec$/, "")}, ${clock(answer.seconds)} on ${plural(answer.universes, "universe")}.`, "ok");
      loadTakes();
    }, said));
    const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
    return [[el("p", { class: "muted" }, `${take.name.replace(/\.dmxrec$/, "")} and another recording, played together as a new recording: ` +
        "where both drive a slot the higher level wins, as two consoles merged would. Both stay as they are."),
      others.length ? el("div", { class: "grid2" }, field("Play With", pick), field("Starting After (s)", offset))
        : el("p", {}, "There is no other recording to combine it with."),
      others.length ? el("p", { class: "help" }, "Seconds after the start of this one that the other starts; a negative number starts it earlier.") : null,
      said], [el("button", { onclick: close }, "Cancel"), join]];
  });
}

function takesPanel() {
  if (!takes) return el("p", { class: "muted" }, "Loading recordings…");
  const now = takes.state;
  // Through Openviz's own receiver a recording can be made at any time; without it, Art-Net only while Unreal is closed.
  const artnet = state.settings.protocol === "artnet" && !(live && live.relay && live.relay.running);
  const record = now.recording
    ? [el("span", { class: "muted small-text num" }, `${clock(now.seconds)} · ${plural(now.universes, "universe")}`),
       el("button", { class: "primary", onclick: () => takeAction("/api/record/stop", {}, (a) => a.saved ? `Saved ${clock(a.seconds)} of DMX on ${plural(a.universes, "universe")}.` : "Recording stopped.") }, icon("stop"), "Stop Recording")]
    : [el("button", { class: "primary", onclick: () => takeAction("/api/record/start") }, icon("record"), "Record")];
  const rows = takes.recordings.map((take) => {
    const playing = now.playing === take.name;
    const facts = take.error ? take.error : `${clock(take.seconds)} · ${plural(take.universes, "universe")} · ${size(take.size)}`;
    return el("div", { class: "row-item" },
      el("div", { class: "body" }, el("div", { class: "title" }, take.name.replace(/\.dmxrec$/, "")),
        el("div", { class: "meta" }, playing ? `${facts} · playing ${clock(now.position)} of ${clock(now.length)}` : facts)),
      el("div", { class: "actions" },
        el("button", { class: "subtle", disabled: !!take.error || !take.frames, onclick: () => trimDialog(take) }, "Trim…"),
        el("button", { class: "subtle", disabled: !!take.error || !take.frames || takes.recordings.length < 2, onclick: () => combineDialog(take) }, "Combine…"),
        playing
          ? el("button", { class: "primary", onclick: () => takeAction("/api/play/stop") }, icon("stop"), "Stop")
          : el("button", { disabled: !!take.error || !take.frames, onclick: () => takeAction("/api/play/start", { name: take.name, loop: true }) }, icon("play"), "Play")));
  });
  const videos = (takes.videos || []).map((video) => el("div", { class: "row-item" },
    el("div", { class: "body" }, el("div", { class: "title" }, video.name),
      el("div", { class: "meta" }, `${size(video.size)} · ${new Date(video.made * 1000).toLocaleString()}${video.converting ? " · converting to MP4" : ""}`))));
  return [
    el("div", { class: "group" },
      setting("Record DMX", `Captures what the console sends, to play back later without it. ${artnet ? "Close Unreal while recording Art-Net." : "The visualizer can stay open."} Recordings stop automatically after four hours.`, record)),
    takesNotice,
    el("h2", {}, "Recordings"),
    rows.length ? el("div", { class: "list" }, rows) : el("div", { class: "empty" }, "No recordings yet."),
    rows.length ? el("p", { class: "help" }, "Play loops a recording to the visualizer as Art-Net, as the console would. Open a show to watch it. ", revealButton("recordings")) : null,
    rows.length ? renderForm() : null,
    el("h2", {}, "Videos"),
    videos.length ? el("div", { class: "list" }, videos) : el("div", { class: "empty" }, "No videos yet. Record one while watching a show (Record in the status bar), or render a recording above."),
    videos.length ? el("p", { class: "help" }, revealButton("videos")) : null,
  ];
}

// Rendering a recording to video: a show, a recording, a frame rate and a view. The visualizer
// opens, draws every frame in full at a steady clock and closes when the recording ends.
let renderNotice = null;
const renderSound = { path: "", start: "0" };    // the sound a render's video carries, kept while the page is drawn again
function renderForm() {
  const shows = takes.shows || [];
  if (!shows.length) return null;
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
  const show = el("select", { "aria-label": "Show" }, shows.map((name) => el("option", { value: name }, bare(name))));
  const take = el("select", { "aria-label": "Recording" }, takes.recordings.filter((row) => !row.error && row.frames).map((row) => el("option", { value: row.name }, row.name.replace(/\.dmxrec$/, ""))));
  const rate = el("select", { "aria-label": "Frame rate" }, [24, 25, 30, 50, 60].map((n) => el("option", { value: String(n), selected: n === 30 }, `${n} fps`)));
  const view = el("select", { "aria-label": "Starting view" }, el("option", { value: "0" }, "Default view"),
    [1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => el("option", { value: String(n) }, `View ${n}`)));
  const then = el("input", { type: "text", class: "mid", "aria-label": "Camera moves", placeholder: "e.g. 3@8 5@15", autocomplete: "off" });
  let follow = "";    // whom the camera follows from where it stands, for a show that has somebody to follow
  const following = el("div", { class: "fields tight" });
  const drawFollow = () => { const there = (takes.performers || {})[show.value] || []; if (!there.some((one) => one.id === follow.split(":")[0])) follow = ""; put(following, there.length ? followFields(follow, "the video's camera", there, (value) => { follow = value; drawFollow(); }) : null); };
  show.addEventListener("change", drawFollow);
  drawFollow();
  // The song the recording was made to: chosen in the system's file window, and where in it the recording starts.
  const soundName = el("span", { class: "small-text" }, renderSound.path ? renderSound.path.split(/[\\/]/).pop() : "None");
  const chooseSound = el("button", { class: "small" }, renderSound.path ? "Change…" : "Choose…");
  chooseSound.addEventListener("click", busy(chooseSound, async () => {
    const answer = await api("/api/sound/choose", { json: {} });
    if (answer.path) { renderSound.path = answer.path; if ($("takes")) put($("takes"), takesPanel()); }
  }));
  const noSound = !renderSound.path ? null : el("button", { class: "small subtle", onclick: () => { renderSound.path = ""; if ($("takes")) put($("takes"), takesPanel()); } }, "Remove");
  const soundStart = el("input", { type: "number", class: "narrow", step: "0.01", value: renderSound.start, "aria-label": "Sound starts at, seconds",
    oninput: (event) => { renderSound.start = event.target.value; } });
  const go = el("button", { class: "primary", onclick: async () => {
    go.disabled = true;
    renderNotice = null;
    try {
      const start = Number(String(renderSound.start).replace(",", "."));
      if (renderSound.path && !Number.isFinite(start)) throw new Error("Where the sound starts is a number of seconds.");
      renderRun(await api("/api/render", { json: { name: show.value, recording: take.value, rate: Number(rate.value), view: Number(view.value), path: then.value.trim() ? `${view.value} ${then.value}` : "",
        sound: renderSound.path, sound_start: renderSound.path ? start : 0, follow } }));
      pollRun();
      renderNotice = notice("Rendering. The visualizer window shows the progress and closes by itself when done.", "ok");
    } catch (error) { renderNotice = notice(error.message, "error"); }
    if ($("takes")) put($("takes"), takesPanel());
  } }, "Render");
  return el("div", { class: "card" }, el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "Render to Video"), el("div", { class: "sub" }, "Plays a recording through a show at a steady clock and writes every frame to a movie."))),
    el("div", { class: "card-body" },
      el("div", { class: "fields" }, field("Show", show), field("Recording", take), field("Frame Rate", rate), field("Start From", view), field("Camera Moves", then), go), following,
      el("div", { class: "fields tight" }, el("span", { class: "small-text faint" }, "Sound:"), soundName, chooseSound, noSound,
        renderSound.path ? [el("span", { class: "small-text faint" }, "starting"), soundStart, el("span", { class: "small-text faint" }, "seconds in")] : null),
      renderNotice,
      el("p", { class: "help" }, `The movie is the visualizer window's size (${(state.settings.resolution || "").replace("x", " × ")}, under Visualizer). Every frame is rendered in full, so a heavy look takes longer, not less smooth. ` +
        "Only the recording drives the fixtures. Camera moves glide between stored views: “3@8 5@15” reaches view 3 at 8 seconds and view 5 at 15; naming a view twice holds it, and a view named once is flown through without a stop. " +
        "With a sound file (the song the recording was made to), the video carries it: “starting 12.5 seconds in” if the recording began 12.5 seconds into the song, a negative number if it began before. The movie appears under Videos and is converted to MP4.")));
}

function renderRecordings() {
  put($("recordings"),
    pageHead("Recordings", "Record DMX from the console, play it back without it, and render it to video."),
    el("div", { class: "page-notice" }),
    el("div", { id: "takes" }, takesPanel()));
  loadTakes();
}

// ------------------------------------------------------------------- connections: MVR-xchange, OSC

// MVR-xchange: consoles and CAD programs on the same network offer their rigs, and take ours,
// without a file changing hands. Looked at again every few seconds while it is on.
let xchange = null;
let xchangeTimer = null;
let xchangeSaid = null;
let xchangeShown = "";

async function loadXchange() {
  let now;
  try { now = await api("/api/xchange"); } catch (error) { return; }
  const was = xchange;
  xchange = now;
  const holder = $("xchange");
  const active = document.activeElement;
  if (holder && active && holder.contains(active) && active.tagName === "INPUT") return;    // somebody is typing: leave it be
  if (holder && JSON.stringify(now) !== xchangeShown) renderXchange();
  // The shows page lists offered rigs, and a show's menu offers "Send to MVR-xchange Group": both come and go with it.
  if (was ? was.running !== now.running || was.group !== now.group || JSON.stringify(was.offers) !== JSON.stringify(now.offers) : now.running) loadShows();
  if (!xchangeTimer && now.on) xchangeTimer = setInterval(() => { if (!document.hidden) loadXchange(); }, 4000);
}

function renderXchange() {
  const x = xchange;
  const holder = $("xchange");
  if (!x || !holder) return;
  const say = (text, kind) => { xchangeSaid = text ? notice(text, kind) : null; renderXchange(); };
  const set = async (changes) => {
    try { xchange = await api("/api/xchange/set", { json: changes }); say("", ""); }
    catch (error) { say(error.message, "error"); }
    loadShows();
  };
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
  const listId = "xchange-groups";
  const group = el("input", { type: "text", class: "mid", value: x.group, list: listId, placeholder: "Group name", "aria-label": "Group" });
  const name = el("input", { type: "text", class: "mid", value: x.name, placeholder: x.default_name, "aria-label": "Station name" });
  const groups = el("datalist", { id: listId }, Object.keys(x.groups).map((entry) => el("option", { value: entry })));
  const others = Object.entries(x.groups).filter(([entry]) => entry.toLowerCase() !== x.group.toLowerCase());
  const stations = x.stations.length
    ? `Connected with ${x.stations.map((station) => station.provider && station.provider !== station.name ? `${station.name} (${station.provider})` : station.name).join(", ")}.`
    : x.running ? "No other stations in this group yet." : "";
  const find = el("button", { class: "subtle", onclick: busy(null, async () => {
    const looked = await api("/api/xchange/groups");
    const found = looked.groups;
    const names = Object.keys(found);
    const how = "In grandMA3: Menu › In & Out › MVR, with Enable switched on.";
    if (!names.length) {
      return say(looked.mine ? `No other MVR-xchange stations are on the network. Openviz is in group ${looked.mine} and will list stations as they join. ${how}`
        : `No MVR-xchange stations are on the network. ${how} You can join a group now and wait.`, "info");
    }
    xchangeSaid = notice("Groups on the network: ", "ok", names.flatMap((entry, index) => [index ? ", " : "",
      entry === looked.mine ? `${entry} (Openviz's group, ${plural(found[entry], "other station")})`
        : [el("button", { class: "link", onclick: () => set({ on: true, group: entry, name: name.value.trim() }) }, `join ${entry}`), ` (${plural(found[entry], "station")})`]].flat()), ".");
    renderXchange();
  }) }, icon("search"), "Find Groups");
  put(holder, el("div", { class: "card" },
    el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "MVR-xchange"), el("div", { class: "sub" }, "Exchange rigs with consoles and CAD programs on the same network.")),
      x.running ? el("span", { class: "badge good" }, `In group ${x.group}`) : el("span", { class: "badge" }, "Off")),
    el("div", { class: "card-body" },
      el("div", { class: "fields" }, field("Group", el("span", {}, group, groups)), field("Station Name", name),
        el("button", { onclick: () => set({ group: group.value.trim(), name: name.value.trim() }) }, "Save"),
        el("button", { class: x.on ? "" : "primary", onclick: () => set({ on: !x.on, group: group.value.trim(), name: name.value.trim() }) }, x.on ? "Leave Group" : "Join Group"),
        find),
      x.trouble ? notice(x.trouble, "error") : null,
      x.running ? el("p", { class: "muted" }, stations, others.length ? ` Other groups: ${others.map(([entry]) => entry).join(", ")}.` : "") : null,
      xchangeSaid,
      el("p", { class: "help" }, "Rigs offered by other stations appear on the Shows page, and are imported only when you choose. With a group joined, each show's menu can send it to the group."))));
  xchangeShown = JSON.stringify(x);
}

// Remote control by OSC: a console, TouchOSC or any program that sends OSC can switch views,
// take pictures and change the picture. The list of messages is redrawn on its own, so that the
// port field is not taken from under the cursor.
let oscState = null;
let oscTimer = null;
let oscNotice = null;
let oscTyped = null;      // a feedback address refused, kept in its field with the reason

async function loadOsc(changes) {
  clearTimeout(oscTimer);
  oscNotice = null;
  oscTyped = changes && "osc_feedback" in changes ? changes.osc_feedback : null;
  try { oscState = await api("/api/osc", changes ? { json: changes } : {}); oscTyped = null; } catch (error) {
    if (!oscState) oscState = { addresses: [], heard: [], local: [] };
    oscNotice = notice(error.message, "error");
  }
  if ($("osc")) put($("osc"), oscPanel());
  if (!$("view-connections").hidden && oscState.running) oscTimer = setTimeout(loadHeard, 1500);
}

async function loadHeard() {
  clearTimeout(oscTimer);
  if ($("view-connections").hidden || !$("osc-heard")) return;    // nobody is looking
  try { oscState = await api("/api/osc"); } catch (error) { return; }
  put($("osc-heard"), heardPanel());
  if (oscState.running) oscTimer = setTimeout(loadHeard, 1500);
}

function heardPanel() {
  const heard = (oscState.heard || []).slice().reverse();
  if (!oscState.running) return [];
  if (!heard.length) return el("p", { class: "help" }, "No messages received yet.");
  return el("div", { class: "tablewrap" }, el("table", {},
    el("thead", {}, el("tr", {}, el("th", {}, "Time"), el("th", {}, "From"), el("th", {}, "Address"), el("th", {}, "Values"), el("th", {}, "Result"))),
    el("tbody", {}, heard.map((m) => el("tr", {}, el("td", { class: "num" }, m.at), el("td", {}, m.from), el("td", {}, el("code", {}, m.address)),
      el("td", {}, m.arguments), el("td", { class: m.result.startsWith("not") || m.result.startsWith("an address") ? "muted" : "" }, m.result))))));
}

let midiState = null, midiNotice = null, midiTimer = 0;
async function loadMidi(changes) {
  clearTimeout(midiTimer);
  try { midiState = await api("/api/midi", changes ? { json: changes } : {}); midiNotice = null; } catch (error) { midiNotice = notice(error.message, "error"); if (!midiState) midiState = { inputs: [], heard: [], listening: [], timecode: {} }; }
  const holder = $("midi"), open = document.activeElement;
  if (holder && !(open && holder.contains(open) && open.tagName === "SELECT")) put(holder, midiPanel());
  if (!$("view-connections").hidden) midiTimer = setTimeout(loadMidi, midiState.on ? 700 : 3000);
}
const timecodeSays = (t) => t && t.running ? `${t.text} · ${t.rate} · ${t.source}` : t && t.text ? `Stopped at ${t.text} · ${t.source}` : "None is arriving";
function midiPanel() {
  if (!midiState) return el("p", { class: "muted" }, "Loading…");
  const m = midiState, inputs = [...new Set([...m.inputs, ...(m.input ? [m.input] : [])])];
  return [
    el("div", { class: "group" },
      setting("Receive MIDI", "Buttons and faders of a MIDI controller can work the rules on a show's Control tab, and MIDI timecode can run its timeline. Openviz sends no MIDI.",
        el("button", { class: "switch", role: "switch", "aria-checked": String(!!m.on), "aria-label": "Receive MIDI", onclick: () => loadMidi({ midi: !m.on }) })),
      m.on ? setting("Input", "Every input of this computer, or one of them.",
        el("select", { "aria-label": "MIDI input", onchange: (event) => { const value = event.target.value; event.target.blur(); loadMidi({ midi_input: value }); } }, el("option", { value: "" }, "All Inputs"),
          inputs.map((name) => el("option", { value: name, selected: name === m.input }, m.inputs.includes(name) ? name : `${name} (not connected)`)))) : null,
      setting("Timecode", "MIDI timecode, or Art-Net timecode where the console's DMX comes as Art-Net. A timeline follows it with Follow Timecode, on a show's Cues tab.", el("span", { class: "num" }, timecodeSays(m.timecode)))),
    midiNotice, m.trouble ? notice(m.trouble, "error") : m.on && m.running && !m.inputs.length ? notice("No MIDI input is connected to this computer.", "info") : null,
    m.on && m.heard.length ? el("details", { class: "how", open: midiPanel.open, ontoggle: (event) => { midiPanel.open = event.target.open; } }, el("summary", {}, "Last received"),
      el("div", { class: "tablewrap" }, el("table", {}, el("tbody", {}, m.heard.map((line) => el("tr", {}, el("td", { class: "num" }, line.at), el("td", {}, line.input), el("td", {}, line.text))))))) : null];
}
midiPanel.open = true;

function oscPanel() {
  if (!oscState) return el("p", { class: "muted" }, "Loading…");
  const o = oscState;
  const port = el("input", { type: "number", class: "narrow", min: "1024", max: "65535", step: "1", value: String(o.port || 8000), "aria-label": "OSC port",
    onchange: (event) => loadOsc({ osc_port: Number(event.target.value) }) });
  const where = o.local && o.local.length ? o.local.join(" or ") : "this computer's address";
  const status = !o.on ? null
    : o.running ? notice(`Listening on port ${o.port}. Send to ${where}, port ${o.port}.`, "ok")
    : o.trouble ? notice(o.trouble, "error") : notice("Not listening yet. Quit and reopen Openviz.", "");
  const sample = `SendOSC 1 "/openviz/view,i,3"`;
  return [
    el("div", { class: "group" },
      setting("Receive OSC", "Lets a console, TouchOSC or any OSC sender switch views, save pictures and adjust the picture while a show is open. Received on every network address of this computer.",
        el("button", { class: "switch", role: "switch", "aria-checked": String(!!o.on), "aria-label": "Receive OSC", onclick: () => loadOsc({ osc: !o.on }) })),
      setting("Port", "The UDP port senders send to. 8000 unless another program uses it.", port),
      setting("Send Feedback To", "A control surface's address and port, such as 192.168.1.20:9000, to tell it what Openviz is set to, so that its faders and buttons follow. Empty: nothing is sent.",
        el("input", { type: "text", class: "mid", value: oscTyped != null ? oscTyped : (o.feedback || ""), placeholder: "address:port", "aria-label": "OSC feedback address and port", autocomplete: "off",
          onchange: (event) => loadOsc({ osc_feedback: event.target.value.trim() }) }))),
    oscNotice, status,
    o.feedback_trouble ? notice(o.feedback_trouble, "error") : o.feedback_running ? notice(`Telling ${o.feedback} what Openviz is set to: ${plural(o.feedback_sent, "message")} sent so far.`, "ok") : null,
    el("details", { class: "how" }, el("summary", {}, "OSC addresses"),
      el("div", { class: "tablewrap" }, el("table", {},
        el("thead", {}, el("tr", {}, el("th", {}, "Address"), el("th", {}, "Arguments"))),
        el("tbody", {}, (o.addresses || []).map((a) => el("tr", {}, el("td", {}, el("code", {}, a.address)), el("td", {}, a.takes)))))),
      el("p", {}, "Views, stored views and pictures need a show open in the visualizer. Picture settings change Openviz's own settings, which an open show picks up. Any prefix before /openviz/ is ignored."),
      el("p", {}, "Feedback, sent when something changes and all of it every ten seconds:"),
      el("div", { class: "tablewrap" }, el("table", {},
        el("thead", {}, el("tr", {}, el("th", {}, "Address"), el("th", {}, "Value"))),
        el("tbody", {}, (o.feedback_addresses || []).map((a) => el("tr", {}, el("td", {}, el("code", {}, a.address)), el("td", {}, a.says))))))),
    el("details", { class: "how" }, el("summary", {}, "Sending from grandMA3"),
      el("p", {}, "Menu › In & Out › OSC: switch on Enable Output and add a line with this computer's address as Destination IP, ",
        el("code", {}, String(o.port || 8000)), " as Port, Mode UDP and Send on. A macro or cue command can then send, for the first line:"),
      el("p", {}, el("code", {}, sample), " ", el("button", { class: "link", onclick: () => navigator.clipboard && navigator.clipboard.writeText(sample) }, "Copy")),
      el("p", {}, "This recalls stored view 3. “/openviz/view/top,i,1” shows the plan view; “/openviz/picture,i,4” saves a 4K picture; “/openviz/haze,f,0.5” sets haze to half.")),
    o.running ? el("h4", {}, "Recent Messages") : null,
    el("div", { id: "osc-heard" }, heardPanel()),
  ];
}

// PosiStageNet: a tracking system says where performers and moving scenery are; set pieces given
// a tracker follow it. Openviz's DMX receiver hears it and passes it on to the visualizer.
let psnState = null;
let psnTimer = null;
let psnNotice = null;

async function loadPsn(changes) {
  clearTimeout(psnTimer);
  psnNotice = null;
  try { psnState = await api("/api/psn", changes ? { json: changes } : {}); } catch (error) {
    if (!psnState) psnState = { trackers: [], systems: [], relay: {} };
    psnNotice = notice(error.message, "error");
  }
  const holder = $("psn");
  const active = document.activeElement;
  if (holder && !(active && holder.contains(active) && active.tagName === "INPUT")) put(holder, psnPanel());
  else if ($("psn-trackers")) put($("psn-trackers"), psnTrackers());
  if (!$("view-connections").hidden && psnState.on) psnTimer = setTimeout(loadPsn, 1000);
}

function psnTrackers() {
  const p = psnState;
  if (!p.running) return [];
  if (!p.trackers.length) return el("p", { class: "help" }, "No trackers heard yet.");
  const metre = (value) => value.toFixed(2);
  return [
    p.systems.length ? el("p", { class: "muted" }, `From ${p.systems.map((system) => `${system.name || "a tracking system"} (${system.address})`).join(", ")}.`) : null,
    el("div", { class: "tablewrap" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", {}, "Tracker"), el("th", {}, "Name"), el("th", { class: "num" }, "X (m)"), el("th", { class: "num" }, "Y (m)"),
        el("th", { class: "num" }, "Z (m)"), el("th", { class: "num" }, "Rate"), el("th", {}, "From"))),
      // Shown as the stage has it: X toward stage left, Y upstage, Z up (PSN's own order is right, up, depth).
      el("tbody", {}, p.trackers.map((t) => el("tr", {}, el("td", { class: "num" }, String(t.id)), el("td", {}, t.name || "—"),
        el("td", { class: "num" }, metre(t.position[0])), el("td", { class: "num" }, metre(t.position[2])), el("td", { class: "num" }, metre(t.position[1])),
        el("td", { class: "num" }, `${t.rate}/s`), el("td", {}, t.source))))))];
}

function psnPanel() {
  if (!psnState) return el("p", { class: "muted" }, "Loading…");
  const p = psnState;
  const group = el("input", { type: "text", class: "mid", value: p.group, placeholder: "This computer only", "aria-label": "PosiStageNet multicast group",
    onchange: (event) => loadPsn({ psn_group: event.target.value.trim() }) });
  const port = el("input", { type: "number", class: "narrow", min: "1024", max: "65535", step: "1", value: String(p.port || 56565), "aria-label": "PosiStageNet port",
    onchange: (event) => loadPsn({ psn_port: Number(event.target.value) }) });
  const relay = p.relay || {};
  const status = !p.on ? null
    : p.running ? notice(`Listening on ${p.group ? `${p.group}, ` : ""}port ${p.port}, on the DMX network (${relay.address}).`, "ok")
    : !relay.enabled ? notice("PosiStageNet comes through Openviz's DMX receiver, which is off in this copy of Openviz.", "")
    : !relay.possible ? notice("PosiStageNet comes through Openviz's DMX receiver, which does not run while Art-Net is received on 127.0.0.1. Choose the lighting network's address under DMX Input.", "")
    : relay.error ? notice(relay.error, "error") : notice("Starting…", "");
  return [
    el("div", { class: "group" },
      setting("Receive PosiStageNet", "Set pieces given a tracker number (a show's Set Pieces tab) follow where a tracking system says that tracker is, while a show is watched. Heard on the network chosen under DMX Input.",
        el("button", { class: "switch", role: "switch", "aria-checked": String(!!p.on), "aria-label": "Receive PosiStageNet", onclick: () => loadPsn({ psn: !p.on }) })),
      setting("Multicast Group", "236.10.10.10 unless the tracking system is set otherwise. Empty: only what is sent to this computer's own address.", group),
      setting("Port", "56565 unless the tracking system is set otherwise.", port)),
    psnNotice, status,
    el("div", { id: "psn-trackers" }, psnTrackers()),
  ];
}

// CITP: Openviz as a visualizer among consoles and media servers. Those that announce themselves are listed;
// a console that connects tells its patch and its selection, which a show's Patch tab then offers.
let citpState = null;
let citpTimer = null;
let citpNotice = null;

async function loadCitp(changes) {
  clearTimeout(citpTimer);
  citpNotice = null;
  try { citpState = await api("/api/citp", changes ? { json: changes } : {}); } catch (error) {
    if (!citpState) citpState = { peers: [], connected: [], selection: [] };
    citpNotice = notice(error.message, "error");
  }
  const holder = $("citp");
  const active = document.activeElement;
  if (holder && !(active && holder.contains(active) && active.tagName === "INPUT")) put(holder, citpPanel());
  else if ($("citp-peers")) put($("citp-peers"), citpPeers());
  if (!$("view-connections").hidden && citpState.on) citpTimer = setTimeout(loadCitp, 2000);
}

// The open show's control panel on phones and tablets.
let remoteState = null, remoteNotice = null, remoteTimer = null;
async function loadRemote(changes) {
  clearTimeout(remoteTimer);
  try { remoteState = await api("/api/remote", changes ? { json: changes } : {}); remoteNotice = null; } catch (error) { remoteNotice = notice(error.message, "error"); if (!remoteState) remoteState = { addresses: [], devices: [] }; }
  const holder = $("remote");
  const active = document.activeElement;
  if (holder && !(active && holder.contains(active) && active.tagName === "INPUT")) put(holder, remotePanel());
  if (!$("view-connections").hidden && remoteState.on) remoteTimer = setTimeout(loadRemote, 3000);
}

function remotePanel() {
  if (!remoteState) return el("p", { class: "muted" }, "Loading…");
  const r = remoteState;
  const port = el("input", { type: "text", class: "narrow", value: String(r.port || 8480), "aria-label": "Port of the remote panel", inputmode: "numeric", autocomplete: "off", onchange: (event) => loadRemote({ remote_port: Math.round(Number(event.target.value)) || 0 }) });
  return [
    el("div", { class: "group" },
      setting("Serve the Control Panel", "Phones and tablets on this network open the control panel of the show that is open (a show's Control tab) and nothing else. Each enters the passcode once. For networks you trust: the connection is not encrypted.",
        el("button", { class: "switch", role: "switch", "aria-checked": String(!!r.on), "aria-label": "Serve the control panel", onclick: () => loadRemote({ remote: !r.on }) })),
      !r.on ? null : setting("Address", "Open it in the phone's browser; Add to Home Screen makes it a full-screen app.", el("div", { class: "stack-tight" }, r.addresses.length ? r.addresses.map((address) => el("div", { class: "num address" }, address)) : el("span", { class: "muted" }, "This computer is on no network."))),
      !r.on ? null : setting("Passcode", "A new passcode signs every device out.", el("span", { class: "badges" }, el("b", { class: "num passcode" }, `${r.code.slice(0, 3)} ${r.code.slice(3)}`), el("button", { class: "small", onclick: () => loadRemote({ new_code: true }) }, "New Passcode"))),
      setting("Port", "Change it only if another program uses this one.", port)),
    remoteNotice, r.trouble ? notice(r.trouble, "error") : null,
    r.devices.length ? notice(`Connected: ${r.devices.map((device) => `${device.what} (${device.address})`).join(", ")}.`, "ok") : null];
}

function citpPeers() {
  const c = citpState;
  if (!c.running) return [];
  const KINDS = { console: "Console", "media server": "Media Server", visualizer: "Visualizer" };
  const linked = c.connected.map((link) => link.name || link.address);
  return [
    c.connected.length ? notice(`${linked.join(", ")} ${c.connected.length === 1 ? "is" : "are"} connected: ${plural(c.fixtures, "fixture")} patched, ${c.selection.length} selected. ` +
      "A show's Patch tab compares that patch with its own and can select what is selected on the console.", "ok") : null,
    c.peers.length ? el("div", { class: "tablewrap" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", {}, "Name"), el("th", {}, "Kind"), el("th", {}, "State"), el("th", {}, "Address"))),
      el("tbody", {}, c.peers.map((peer) => el("tr", {}, el("td", {}, peer.name || "—"), el("td", {}, KINDS[peer.kind] || peer.kind), el("td", {}, peer.state || "—"),
        el("td", {}, peer.port ? `${peer.address}:${peer.port}` : peer.address))))))
      : el("p", { class: "help" }, "No other CITP peer is announcing itself on this computer's networks yet."),
    // What the media servers offer: each can be a screen's or a projector's source.
    ...(c.servers || []).filter((server) => server.trouble).map((server) => notice(`${server.name || server.address} offers no pictures: ${server.trouble}. Openviz keeps trying.`, "info")),
    (c.streams || []).length ? el("div", { class: "tablewrap" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", {}, "Media Server Stream"), el("th", {}, "Size"), el("th", {}, "Received"))),
      el("tbody", {}, c.streams.map((stream) => el("tr", {}, el("td", {}, stream.name), el("td", {}, stream.width && stream.height ? `${stream.width} × ${stream.height}` : "—"),
        el("td", {}, stream.picture ? `${stream.picture[0]} × ${stream.picture[1]}, ${stream.fps} fps` : stream.wanted ? "Asked for; nothing has come yet" : "Not in use")))))) : null];
}

function citpPanel() {
  if (!citpState) return el("p", { class: "muted" }, "Loading…");
  const c = citpState;
  const name = el("input", { type: "text", class: "mid", value: c.name || "", placeholder: c.default_name || "Openviz", "aria-label": "CITP name", autocomplete: "off",
    onchange: (event) => loadCitp({ citp_name: event.target.value }) });
  const status = !c.on ? null : c.trouble ? notice(c.trouble, "error")
    : c.running ? notice(`Announcing ${c.name || c.default_name} as a visualizer; consoles connect on port ${c.port}.`, "ok")
    : notice("CITP is off in this copy of Openviz.", "");
  return [
    el("div", { class: "group" },
      setting("Join CITP", "Announces Openviz as a visualizer to consoles and media servers that speak CITP, and lists them. A console that connects tells its patch and its selection " +
        "(grandMA2, Hog, ChamSys and Avolites consoles do; grandMA3 does not send them). A media server's outputs can be shown on a show's screens.",
        el("button", { class: "switch", role: "switch", "aria-checked": String(!!c.on), "aria-label": "Join CITP", onclick: () => loadCitp({ citp: !c.on }) })),
      setting("Name", "What consoles show for this visualizer.", name)),
    citpNotice, status,
    el("div", { id: "citp-peers" }, citpPeers()),
  ];
}

function renderConnections() {
  put($("connections"),
    pageHead("Connections", "Exchange rigs with your console, control the visualizer remotely, and follow a tracking system."),
    el("div", { class: "page-notice" }),
    el("div", { id: "xchange" }, el("p", { class: "muted" }, "Loading…")),
    el("h2", {}, "OSC Remote Control"),
    el("div", { id: "osc" }, oscPanel()),
    el("h2", {}, "MIDI and Timecode"),
    el("div", { id: "midi" }, midiPanel()),
    el("h2", {}, "Remote Panel"),
    el("div", { id: "remote" }, remotePanel()),
    el("h2", {}, "PosiStageNet Tracking"),
    el("div", { id: "psn" }, psnPanel()),
    el("h2", {}, "CITP"),
    el("div", { id: "citp" }, citpPanel()));
  xchangeShown = "";
  if (xchange) renderXchange();
  loadXchange();
  loadOsc();
  loadMidi();
  loadRemote();
  loadPsn();
  loadCitp();
}

// --------------------------------------------------------------------------------- visualizer

// What each quality preset sets. A preset shows as chosen when all of its settings are as it has them.
const PRESETS = {
  Performance: { beams: "cone", beam_detail: 50, beam_shadows: false, shadows: false, megalights: true },
  Balanced: { beams: "cone", beam_detail: 75, beam_shadows: true, shadows: true, megalights: true },
  Quality: { beams: "cone", beam_detail: 100, beam_shadows: true, shadows: true, megalights: true },
};

function renderVisualizer() {
  const s = state.settings;
  const resolutions = ["1280x720", "1600x900", "1920x1080", "2560x1440", "3840x2160"];
  if (!resolutions.includes(s.resolution)) resolutions.push(s.resolution);
  put($("visualizer"),
    pageHead("Visualizer", "How the visualizer looks. An open show picks up changes immediately; the window and resolution apply the next time it opens."),
    el("div", { class: "page-notice" }),
    el("h2", {}, "Display"),
    el("div", { class: "group" },
      setting("Window Mode", onMac() ? "Full screen is the only mode in which macOS allows frame rates above the display's." : "Full screen gives the visualizer the whole display.", choice("window", [["windowed", "Window"], ["fullscreen", "Full Screen"]], renderVisualizer)),
      setting("Resolution", "", el("select", { "aria-label": "Resolution", onchange: (event) => save({ resolution: event.target.value }, renderVisualizer) },
        resolutions.map((value) => el("option", { value, selected: value === s.resolution }, value.replace("x", " × ")))))),
    el("h2", {}, "Stage and Atmosphere"),
    el("div", { class: "group" },
      setting("Exposure", "Fixtures are as bright as their files state, so the camera is stopped down. Lower is darker.",
        slider("exposure", -12, 0, 0.5, (value) => `${value > 0 ? "+" : ""}${value} EV`, renderVisualizer)),
      setting("Haze", "How strongly the air reveals beams.", slider("haze", 0, 0.2, 0.01, (value) => `${Math.round(value * 500)}%`, renderVisualizer)),
      setting("Haze Texture", "Real haze drifts unevenly through the room. Even is a hazer left running; Heavy is freshly released smoke.",
        choice("haze_drift", [[0, "Even"], [0.4, "Light"], [0.7, "Medium"], [1, "Heavy"]], renderVisualizer)),
      setting("Hazers in the Rig", "Fog and haze machines patched in the rig add to the haze as the console drives them, building over about 15 seconds and clearing over a minute.",
        toggle("rig_haze", "Hazers in the rig", renderVisualizer)),
      setting("Work Light", "An even light on the stage and fixtures, so the rig is visible when nothing is lit. Does not light the haze.",
        slider("house_lights", 0, 1, 0.05, (value) => value ? `${Math.round(value * 100)}%` : "Off", renderVisualizer)),
      setting("Floor Finish", "A gloss floor shows the lit stage, the fixtures' lenses and their beams in it, as a polished stage does.",
        choice("floor", [[0.8, "Matte"], [0.45, "Satin"], [0.15, "Gloss"]], renderVisualizer)),
      setting("Floor Colour", "Most stage floors are black or dark grey; a lighter floor gives back more light.", choice("floor_shade", [[0.02, "Black"], [0.14, "Dark Grey"], [0.35, "Grey"], [0.7, "White"]], renderVisualizer)),
      setting("Wet Stage", "Water on the floor, the decks and the fixtures, as at an open-air show in the rain: a dark sheen, puddles that mirror the stage, or all of it under water.",
        choice("wet", [[0, "Dry"], [0.35, "Damp"], [0.65, "Puddles"], [1, "Flooded"]], renderVisualizer)),
      s.floor < 0.36 || s.wet > 0.36 ? setting("Beams in the Floor", "Beams in haze show in a gloss or wet floor. With many beams lit this is the dearest part of such a floor.", toggle("floor_beams", "Beams in the floor", renderVisualizer)) : null,
      s.wet > 0.35 ? setting("Raindrops", "Rings where drops fall into the puddles. The falling rain itself is not drawn.", toggle("rain", "Raindrops", renderVisualizer)) : null),
    el("h2", {}, "Lens"),
    el("div", { class: "group" },
      setting("Glow", "How far bright lenses and hot spots glow into the picture around them, as they do on a camera.",
        choice("bloom", [[0, "Off"], [0.3, "Low"], [0.675, "Normal"], [1.5, "High"]], renderVisualizer)),
      setting("Motion Blur", "Fast movement, of the camera or of beams, is blurred along its path, as on video. Off gives sharper single frames.",
        toggle("motion_blur", "Motion blur", renderVisualizer))),
    el("h2", {}, "Camera and Controls"),
    el("div", { class: "group" },
      setting("Mouse Look", "Hold Right Button keeps the pointer free and turns the view only while the right button is held, as in the Unreal Editor. Always hides the pointer, as in games. Tab switches while watching.",
        choice("mouse_look", [["hold", "Hold Right Button"], ["always", "Always"]], renderVisualizer)),
      setting("Look Sensitivity", "How far the view turns for a given mouse movement.",
        slider("look_speed", 0.2, 3, 0.1, (value) => `${value.toFixed(1)}×`, renderVisualizer)),
      setting("Movement Speed", "How fast W A S D, Q and E move the camera. Hold Shift for four times as fast.",
        slider("move_speed", 1, 30, 1, (value) => `${value} m/s`, renderVisualizer)),
      setting("Invert Vertical Look", "Moving the mouse up looks down.", toggle("invert_y", "Invert vertical look", renderVisualizer)),
      setting("Views and Pictures", "While watching, hold a number key 1–9 (or press it with Shift) to store the current view; tap it to recall. 0 returns to the start. P saves a picture.",
        el("button", { onclick: () => reveal("pictures") }, icon("folder"), "Pictures"))),
    el("h2", {}, "Quality"),
    el("div", { class: "group" },
      setting("Preset", "Sets the beam and shadow options below. Performance suits large rigs or slower computers; Quality adds surface shadows, which cost the most.",
        el("div", { class: "seg", role: "group" }, Object.entries(PRESETS).map(([name, values]) => {
          const on = Object.entries(values).every(([key, value]) => s[key] === value);
          return el("button", { class: on ? "on" : "", "aria-pressed": String(on), onclick: () => save(values, renderVisualizer) }, name);
        }))),
      setting("Beam Rendering", "Volumetric draws each beam as a defined shaft from lens to floor. Fog only lights the haze, which blends beams together and costs slightly less.",
        choice("beams", [["cone", "Volumetric"], ["fog", "Fog"]], renderVisualizer)),
      setting("Beam Resolution", "Beams in haze are soft, so they can render below full resolution. Half is hard to tell from Full and much faster with many gobos and prisms. Light on surfaces is unaffected.",
        choice("beam_detail", [[100, "Full"], [75, "75%"], [50, "Half"]], renderVisualizer)),
      setting("Adaptive Beam Resolution", "Lowers beam resolution when a look drops the frame rate below 30 fps, and restores it when it recovers. Off, a heavy look slows the frame rate instead.",
        toggle("adapt_beams", "Adaptive beam resolution", renderVisualizer)),
      setting("Beam Shadows", "Truss, set pieces and screens cut the beams passing through them. Costs frame rate only for beams with something in them.",
        toggle("beam_shadows", "Beam shadows", renderVisualizer)),
      setting("Surface Shadows", "What stands in a beam casts its shadow on the floor and the set. Needs MegaLights; without it, shadows cost a great deal.", toggle("shadows", "Surface shadows", renderVisualizer)),
      setting("MegaLights", `Unreal's renderer for many lights at once; much faster with large rigs. ${onMac() ? "Experimental on macOS." : "Experimental in Unreal."}`, toggle("megalights", "MegaLights", renderVisualizer)),
      setting("Preview Fixture Count", "How many fixtures a fixture preview hangs in a row.",
        slider("preview_count", 1, 24, 1, (value) => String(value), renderVisualizer))));
}

// ------------------------------------------------------------------------------------- system

let setupTimer = 0;

// The Unreal Engines there are to choose from, on the System page; drawn again by themselves when a build begins or ends.
function engineSettings() {
  const building = state.run && state.run.building && state.run.building.running ? state.run.building : null;
  return (state.engines || []).map((engine) => {
    const now = building && building.engine === engine.version;
    return setting(`Unreal Engine ${engine.version}`, el("span", {},
      el("span", {}, engine.default ? "The default: opens every show that has no other version chosen beside Watch Live." : "Opens the shows it is chosen for, beside Watch Live."),
      el("span", {}, now ? "Being built now" : engineState(engine), " · ", el("code", {}, engine.folder))),
      [now ? el("span", { class: "badge info" }, "Building…") : engine.ready ? null : el("button", { disabled: !!building, title: building ? "Another build is under way" : "", onclick: async (event) => {
        event.currentTarget.disabled = true;
        try { renderRun(Object.assign({}, state.run, { building: await api("/api/build", { json: { engine: engine.version } }) })); pageNotice().replaceChildren(); pollRun(); }
        catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
        drawEngines();
      } }, "Build Now"),
      engine.default ? el("span", { class: "badge good" }, icon("check"), "Default") : el("button", { onclick: async () => {
        try { await api("/api/engines/default", { json: { version: engine.version } }); state = await api("/api/state"); renderSystem(); }
        catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
      } }, "Make Default")]);
  });
}
const drawEngines = () => { if ($("engines")) put($("engines"), engineSettings()); };

// A build has ended: which engines are ready is asked afresh, and said wherever it shows.
async function buildEnded(build) {
  try { const fresh = await api("/api/state"); state = Object.assign(fresh, { run: state.run }); } catch (error) { return; }
  drawEngines();
  if (route.view !== "system") return;
  loadSetup(true);
  if (build && build.ok && !build.then) pageNotice().replaceChildren(notice(`The visualizer is built${build.engine ? ` for Unreal Engine ${build.engine}` : ""} and ready to use.`, "ok"));
}

function renderSystem() {
  const s = state.settings, s_engines = state.engines || [];
  put($("system"),
    pageHead("System", "What Openviz needs on this computer, the engine it uses and where it keeps its files."),
    el("div", { class: "page-notice" }),
    el("h2", { id: "setup-head" }, "Setup"),
    el("div", { id: "setup" }, el("div", { class: "group" }, el("div", { class: "setting" }, el("div", { class: "what" }, el("span", {}, "Looking at this computer…"))))),
    el("h2", {}, "Updates"),
    el("div", { id: "updates" }),
    el("h2", {}, "Units"),
    el("div", { class: "group" },
      setting("Lengths", "Positions and sizes on every tab of a show. Whichever is chosen, a length can be typed either way: 3.8 m, 350 cm, 12' 6\". Paperwork has its own choice.",
        el("select", { "aria-label": "Units of length", onchange: async (event) => {
          const units = event.target.value;
          try { await api("/api/settings", { json: { units } }); state = await api("/api/state"); setUnits(); renderSystem(); } catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); }
        } }, [["auto", "As This Computer's Region"], ["metric", "Metres"], ["imperial", "Feet and Inches"]].map(([value, label]) => el("option", { value, selected: value === s.units }, label))))),
    el("h2", {}, "Engine and Files"),
    el("div", { class: "group" },
      s_engines.length > 1 ? el("div", { id: "engines" }, engineSettings()) : null,
      setting("Unreal Engine Folder", s_engines.length > 1 ? "The default engine's folder. Openviz finds the ones the Epic Games Launcher has installed by itself." : "Where Unreal Engine is installed. Openviz finds it by itself wherever the Epic Games Launcher has put it.",
        el("input", { type: "text", value: s.engine, spellcheck: "false", "aria-label": "Unreal Engine folder",
                      onchange: (event) => save({ engine: event.target.value }, renderSystem) })),
      setting("Files", el("span", {}, "Shows, fixtures and settings are kept in ", el("code", {}, state.library), "."),
        [el("button", { onclick: () => reveal("shows") }, icon("folder"), "Shows"), el("button", { onclick: () => reveal("logs") }, "Logs")])),
    el("p", { class: "help" }, "To build the visualizer from a terminal instead: ", el("code", {}, state.build_command)),
    el("h2", {}, "Error Reports"),
    el("div", { id: "reports" }));
  loadSetup();
  loadUpdates();
  loadReports();
}

// What Unreal said went wrong while Openviz had it open (launcher/error_reports.py): kept here, not sent to Epic.
async function loadReports() {
  let answer;
  try { answer = await api("/api/reports"); } catch (error) { return; }
  renderReports(answer.reports);
}

function renderReports(rows) {
  const holder = $("reports");
  if (!holder) return;
  const act = (path, json) => async () => {
    try { const answer = await api(path, { json }); if (answer.reports) renderReports(answer.reports); }
    catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); loadReports(); }
  };
  const deleteAll = () => dialog("Delete all error reports?", (close) => [
    el("p", { class: "muted" }, `${plural(rows.length, "report")} will be deleted from this computer. This cannot be undone.`),
    [el("button", { onclick: close }, "Cancel"), el("button", { class: "danger", onclick: () => { close(); act("/api/reports/delete", { ids: "all" })(); } }, icon("trash"), "Delete All")]]);
  put(holder,
    el("p", { class: "help" }, "When Unreal runs into an error while Openviz has it open, the log and what went wrong are kept here. Openviz turns off the reports Unreal would send to Epic."),
    rows.length ? el("div", { class: "list" }, rows.map((row) => el("div", { class: "row-item" },
      el("div", { class: "body" },
        el("div", { class: "title" }, row.show ? bare(row.show) : "Visualizer", " ", row.errors.some((entry) => entry.kind === "crash") ? el("span", { class: "badge bad" }, "Crash") : el("span", { class: "badge warn" }, "Error")),
        row.errors.slice(0, 3).map((entry) => el("div", { class: "meta said" }, `${entry.message}${entry.count > 1 ? ` (${entry.count} times)` : ""}`)),
        row.errors.length > 3 ? el("div", { class: "meta" }, `and ${row.errors.length - 3} more in the report`) : null,
        el("div", { class: "meta" }, [new Date(row.when * 1000).toLocaleString(), row.editor ? "Unreal Editor" : "", row.engine ? `Unreal Engine ${row.engine}` : ""].filter(Boolean).join(" · "))),
      el("div", { class: "actions" }, el("button", { onclick: act("/api/reports/reveal", { id: row.id }) }, `Show in ${fileManager()}`),
        el("button", { class: "subtle danger", onclick: act("/api/reports/delete", { ids: [row.id] }) }, icon("trash"), "Delete")))))
      : el("div", { class: "group" }, el("div", { class: "setting" }, el("div", { class: "what" }, el("span", {}, "No errors so far.")))),
    rows.length > 1 ? el("button", { class: "subtle danger", onclick: deleteAll }, icon("trash"), "Delete All…") : null);
}

// Updates (launcher/updater.py): a newer release on GitHub, installed only when it is signed by the
// same developer team as this app and Apple has notarized it.
async function loadUpdates(fresh) {
  let answer;
  try { answer = await api(`/api/update${fresh ? "?fresh=1" : ""}`); } catch (error) { return; }
  markUpdate(answer);
  renderUpdates(answer);
  if (answer.state === "installing") setTimeout(loadUpdates, 2000);
}

function renderUpdates(u) {
  const holder = $("updates");
  if (!holder) return;
  const named = (version) => version.replace(/-/g, " ");
  const act = (path, label) => el("button", { class: "primary", onclick: async (event) => {
    event.currentTarget.disabled = true;
    try { const answer = await api(path, { json: {} }); if (answer.restarting) return; renderUpdates(answer); setTimeout(loadUpdates, 2000); }
    catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); event.target.disabled = false; }
  } }, label);
  let status;
  const actions = [el("button", { onclick: () => loadUpdates(true) }, "Check Now")];
  if (u.state === "installing") status = "Downloading and checking the update…";
  else if (u.state === "installed") { status = u.message; actions.push(act("/api/update/restart", "Restart Openviz")); }
  else if (u.available) {
    status = `Openviz ${named(u.latest)} is available.`;
    actions.push(u.can_install ? act("/api/update/install", "Update Now") : el("a", { class: "button primary", href: u.page, target: "_blank", rel: "noopener" }, "Open Download Page"));
  } else status = u.latest ? "This is the newest release." : u.checked ? "No release was found on GitHub." : "Not checked yet.";
  put(holder, el("div", { class: "group" },
    setting(`Openviz ${named(u.current)}`, el("span", {}, status,
      u.state === "failed" ? el("span", { class: "bad" }, u.message) : u.message && u.state !== "installed" ? el("span", {}, u.message) : null,
      u.available && u.why_not && u.state !== "installed" ? el("span", {}, u.why_not) : null), actions),
    setting("Check for Updates", "Each time Openviz opens it looks on GitHub for a newer release. Nothing is installed until you choose Update Now.",
      toggle("update_check", "Check for updates", renderSystem))));
}

// Beside the version in the sidebar while a newer release is out.
function markUpdate(u) {
  const label = $("version");
  if (!label) return;
  label.replaceChildren(state.version || "0.1 beta");
  label.classList.toggle("update", !!u.available);
  label.title = u.available ? `Openviz ${u.latest.replace(/-/g, " ")} is available: see System` : "";
  label.onclick = u.available ? () => go("system") : null;
}

// The setup list: what this computer needs, in the order it is to be done, each step ticked off
// once it is there. It looks again every few seconds while the page is open, so an install
// finished elsewhere (the App Store, the Epic Games Launcher) shows up by itself.
async function loadSetup(fresh) {
  clearTimeout(setupTimer);
  let answer;
  try { answer = await api(`/api/setup${fresh ? "?fresh=1" : ""}`); } catch (error) { return; }
  renderSetup(answer);
  if (route.view === "system" && answer.done < answer.total) setupTimer = setTimeout(loadSetup, 4000);
}

function renderSetup(answer) {
  state.setup = { done: answer.done, total: answer.total, left: answer.left, kind: answer.kind };
  markSetup();
  const holder = $("setup");
  if (!holder) return;
  const named = (key) => answer.items.find((entry) => entry.key === key);
  const head = $("setup-head");
  head.replaceChildren("Setup", el("span", { class: `badge ${answer.done === answer.total ? "good" : "warn"}` },
    answer.done === answer.total ? "Complete" : `${answer.done} of ${answer.total} done`),
    el("button", { class: "small", onclick: () => loadSetup(true) }, "Check Again"));
  put(holder, el("div", { class: "group setup" }, answer.items.map((item, index) => {
    const waiting = item.after.filter((key) => named(key) && !named(key).ok).map((key) => named(key).name);
    let control;
    if (item.ok) control = el("span", { class: "badge good" }, icon("check"), "Done");
    else if (item.working) control = el("span", { class: "badge info" }, item.action && item.action.kind === "build" ? "Building…" : "Working…");
    else if (item.action) {
      control = el("button", { class: waiting.length ? "" : "primary", disabled: waiting.length > 0, title: waiting.length ? `First: ${waiting.join(", ")}` : "",
        onclick: async (event) => {
          const button = event.currentTarget;
          button.disabled = true;
          try { renderSetup(await api("/api/setup/act", { json: { key: item.key } })); clearTimeout(setupTimer); setupTimer = setTimeout(loadSetup, 2000); if (item.key === "visualizer") await refreshRun(), drawEngines(); }
          catch (error) { pageNotice().replaceChildren(notice(error.message, "error")); button.disabled = false; }
        } }, item.action.label);
    } else control = el("span", { class: "badge warn" }, "Missing");
    return el("div", { class: `setting step${item.ok ? " done" : ""}` },
      el("span", { class: `mark${item.ok ? " ok" : ""}` }, item.ok ? icon("check") : String(index + 1)),
      el("div", { class: "what" }, el("b", {}, item.name, item.optional ? el("span", { class: "faint" }, " · optional") : null),
        el("span", {}, item.why), item.detail && !item.ok ? el("span", { class: "detail" }, item.detail) : null,
        waiting.length && !item.ok ? el("span", { class: "detail" }, `After: ${waiting.join(", ")}.`) : null),
      el("div", { class: "control" }, control));
  })));
}

// The sidebar's mark beside System: red while the setup has steps left.
function markSetup() {
  const dot = $("engine-dot");
  if (!dot) return;
  const left = state.setup ? state.setup.left : [];
  dot.classList.toggle("off", left.length > 0 || !!ready());
  dot.title = left.length ? `Setup: ${left.join(", ")} still to do` : "";
}

// ------------------------------------------------------------------------------------- parity

const STATES = { done: "Done", wip: "In progress", stock: "In Unreal, not wired up", todo: "Not started" };
const HAS = { D: "Depence", C: "Capture", "D C": "Both" };

async function loadParity() {
  const holder = $("parity");
  let answer;
  try { answer = await api("/api/parity"); } catch (error) { return put(holder, pageHead("Parity"), notice(error.message, "error")); }
  const all = Object.values(answer.totals).reduce((sum, count) => sum + count, 0);
  const bar = (counts, total) => el("span", { class: "progress" }, ["done", "wip", "stock"].map((key) => fill(key, total ? counts[key] / total * 100 : 0)));
  put(holder,
    pageHead("Parity", `Feature by feature, where Openviz stands against Depence and Capture: ${answer.totals.done} of ${all} done.`),
    el("div", { class: "totals" }, Object.entries(STATES).map(([key, label]) => el("div", { class: "total" }, el("b", {}, String(answer.totals[key])), el("span", { class: `state ${key}` }, label)))),
    el("h2", {}, "By Area"),
    answer.sections.map((section) => {
      const counts = { done: 0, wip: 0, stock: 0, todo: 0 };
      for (const row of section.rows) counts[row.state] += 1;
      return el("details", { class: "area" },
        el("summary", { title: "Show the features of this area" }, el("span", { class: "chevron", "aria-hidden": "true" }), el("span", { class: "name" }, section.name), bar(counts, section.rows.length),
          el("span", { class: "count" }, `${counts.done} done · ${counts.wip} in progress · ${section.rows.length} total`)),
        el("div", { class: "tablewrap" }, el("table", {},
          el("thead", {}, el("tr", {}, el("th", {}, "Feature"), el("th", {}, "In"), el("th", { class: "num" }, "Phase"), el("th", {}, "Openviz"), el("th", {}, "Notes"))),
          el("tbody", {}, section.rows.map((row) => el("tr", {}, el("td", { class: "wrap" }, row.feature), el("td", {}, HAS[row.has] || row.has),
            el("td", { class: "num" }, row.phase), el("td", {}, el("span", { class: `state ${row.state}` }, STATES[row.state])), el("td", { class: "wrap" }, row.note)))))));
    }),
    el("p", { class: "help" }, "Read from docs/parity-tracker.md in the Openviz folder."));
}

// --------------------------------------------------------------------------------- status bar

let runTimer = 0;

// Panels that show something of the visualizer's state hear it whenever it is read (renderRun), for
// as long as they are on the page: one question to Openviz serves them all. (The Screens tab used
// to ask by itself every two seconds, also with no show open and the window out of sight.)
const runWatchers = new Set();
function watchRun(panel, hear) {
  const watcher = { panel, hear, seen: false, since: Date.now() };
  runWatchers.add(watcher);
  tellRunWatchers(state.run);
}
function tellRunWatchers(run) {
  for (const watcher of [...runWatchers]) {
    if (watcher.panel.isConnected) { watcher.seen = true; watcher.hear(run); }
    else if (watcher.seen || Date.now() - watcher.since > 30000) runWatchers.delete(watcher);    // left the page, or never reached it
    else watcher.hear(run);    // built off the window, not on the page yet
  }
}

function renderRun(run) {
  state.run = run;
  tellRunWatchers(run);
  const bar = $("runbar");
  if (run && run.building && (run.building.running || run.building.error) && !run.running) {
    // The visualizer's code changed since it was built: it is built first, and then starts by itself.
    const b = run.building;
    bar.hidden = false;
    bar.className = b.running ? "running" : "trouble";
    const title = b.running ? `Building the visualizer${b.engine && (state.engines || []).length > 1 ? ` for Unreal Engine ${b.engine}` : ""}${b.then ? ` before opening ${bare(b.then)}` : ""}` : "The visualizer could not be built";
    const lines = b.running
      ? [el("div", {}, [b.reason === "asked" ? "" : (b.reason || "").endsWith(".") ? b.reason : `Its code changed since the last build (${b.reason || "an update"}).`,
           b.then ? "This takes a few minutes; it opens automatically when done." : "This takes a few minutes."].filter(Boolean).join(" ")),
         b.step ? el("div", { class: "faint" }, b.step) : null]
      : [el("div", { class: "note" }, b.error)];
    put(bar, el("span", { class: "dot" }), el("div", { class: "body" }, el("div", { class: "title" }, title), el("div", { class: "lines" }, lines)),
      el("button", { class: "small", onclick: () => { bar.hidden = true; } }, "Dismiss"));
    return;
  }
  showOutputOn(run && run.output);
  if (!run || (!run.running && (run.exit_code === undefined || run.started === runDismissed))) {
    // Nothing is open. DMX going out to a real rig is still said, wherever in Openviz one is.
    bar.hidden = !(run && run.output && run.output.on);
    if (bar.hidden) return;
    bar.className = run.output.trouble ? "trouble" : "live";
    put(bar, el("span", { class: "dot" }), el("div", { class: "body" }, el("div", { class: "title" }, "DMX Output is on"), el("div", { class: "lines" }, el("div", { class: run.output.trouble ? "note" : "" }, outputSays(run.output)))), outputButtons(run.output));
    return;
  }
  bar.hidden = false;
  const crashed = !run.running && run.exit_code && !run.stopped;
  bar.className = run.running ? "running" : crashed ? "trouble" : "";
  const name = bare(run.name);
  let title;
  const inEngine = (state.engines || []).length > 1 && run.engine ? ` · Unreal ${run.engine}` : "";
  if (run.running) title = run.editor ? `Unreal Editor · ${name}` : run.rendering ? `Rendering ${run.rendering.replace(/\.dmxrec$/, "")} · ${name}` : `Watching · ${name}`;
  if (run.running) title += inEngine;
  else title = run.exit_code === 0 || run.stopped ? `Closed · ${name}` : run.crash ? `${name} crashed` : `${name} stopped unexpectedly (exit code ${run.exit_code})`;
  const lines = run.lines.length ? run.lines.map((line) => el("div", { class: line.note ? "note" : "" }, line.text))
    : [run.running ? (run.editor ? "Starting the Unreal Editor. This takes about a minute." : "Starting the visualizer. This takes about half a minute.") : ""];
  if (crashed) {
    // A crash: what the log says, and a file to send to whoever looks into it.
    const said = el("span", { class: "faint" });
    if (run.crash && run.crash.message) lines.push(el("div", { class: "note" }, run.crash.message));
    if (run.crash && run.crash.where.length) lines.push(el("div", { class: "note" }, `In Openviz's code: ${run.crash.where.join("  ←  ")}`));
    lines.push(el("div", {}, "Kept under System, Error Reports. To send it to someone, save it as one file. ",
      el("button", { class: "small", onclick: async (event) => {
        event.currentTarget.disabled = true;
        try {
          const answer = await api("/api/report", { json: {} });
          said.textContent = ` Saved ${answer.file}.`;
          reveal("exports");
        } catch (error) { said.textContent = ` ${error.message}`; }
      } }, "Save Crash Report"), said));
  }
  if (run.rendering && run.running) lines.push(el("div", {}, run.progress
    ? `Frame ${run.progress[0].toLocaleString()} of ${run.progress[1].toLocaleString()} (${Math.round(100 * run.progress[0] / Math.max(run.progress[1], 1))}%). The window closes by itself at the end.`
    : "The first look is held for two seconds while the fixtures settle, then the movie begins."));
  for (const video of run.videos || []) {
    const working = video.state === "converting" || video.state === "adding sound";
    lines.push(el("div", { class: video.error ? "note" : "" }, video.state === "adding sound" ? `Adding the sound to ${video.file}…` : working ? `Converting ${video.file} to MP4…` : `Video saved: ${video.file}. ${video.error || ""}`,
      working ? null : [" ", revealButton("videos", "Show Videos")]));
  }
  for (const round of run.panoramas || []) {
    lines.push(el("div", { class: round.error ? "note" : "" }, round.state === "stitching" ? "Making the 360° picture…" : round.error || `360° picture saved: ${round.file}.`,
      round.state === "stitching" ? null : [" ", revealButton("pictures", "Show Pictures")]));
  }
  if (run.running && !run.editor && !run.rendering && run.lines.length) lines.push(el("div", { class: "faint" }, "W A S D move · Q/E down/up · Shift faster · 1–9 recall a view, hold to store · 0 start · P picture · O orthographic or perspective · T, F, L plan, front and side views."));
  if (run.running && run.editor && run.lines.length) lines.push(el("div", { class: "faint" }, "Select a fixture and press W to move or E to rotate it. Universe, address and mode are in the Details panel under Openviz. Edits save automatically."));
  // While watching: the views and pictures the keys give, from here as well.
  let steer = null;
  if (run.running && !run.editor && !run.rendering && run.kind === "show" && run.lines.length) {
    const said = el("span", { class: "faint small-text" });
    const ask = (command, value, label) => el("button", { class: "small", onclick: async () => {
      try { await api("/api/visualizer", { json: { command, value } }); said.textContent = ""; }
      catch (error) { said.textContent = ` ${error.message}`; }
    } }, label);
    const stored = new Set(run.views || []);
    const keep = el("select", { "aria-label": "Store the current view as", onchange: async (event) => {
      if (!event.target.value) return;
      try { await api("/api/visualizer", { json: { command: "store", value: event.target.value } }); said.textContent = ` Stored as view ${event.target.value}.`; }
      catch (error) { said.textContent = ` ${error.message}`; }
      event.target.value = "";
    } }, el("option", { value: "" }, "Store view as…"), [1, 2, 3, 4, 5, 6, 7, 8, 9].map((number) => el("option", { value: String(number) }, `View ${number}${stored.has(number) ? " (replace)" : ""}`)));
    steer = el("div", { class: "steer" },
      el("span", { class: "label" }, "Views"), ask("view", "0", "Start"),
      [1, 2, 3, 4, 5, 6, 7, 8, 9].filter((number) => stored.has(number)).map((number) => ask("view", String(number), String(number))), keep,
      el("span", { class: "label" }, "Camera"), el("button", { class: run.orthographic ? "small primary" : "small", "aria-pressed": String(!!run.orthographic),
        title: "An orthographic camera shows everything to scale, as a drawing does: nothing gets smaller further away. The right mouse button turns the view about its middle, the wheel zooms, W A S D slide. The O key does the same.",
        onclick: async () => {
          try { await api("/api/visualizer", { json: { command: "projection", value: run.orthographic ? "perspective" : "orthographic" } }); said.textContent = ""; }
          catch (error) { said.textContent = ` ${error.message}`; }
        } }, "Orthographic"),
      ask("view", "top", "Plan"), ask("view", "front", "Front"), ask("view", "side", "Side"),
      run.performers && run.performers.length ? followBar(run, said) : null,
      el("span", { class: "label" }, "Picture"), ask("picture", "", "Screen Size"), ask("picture", "3840x2160", "4K"), ask("picture", "7680x4320", "8K"),
      el("span", { title: "A 360-degree picture from where the camera stands, to look round in a photo viewer or a headset" }, ask("panorama", "8192", "360°")),
      el("button", { class: "small subtle", onclick: () => reveal("pictures") }, icon("folder")),
      el("span", { class: "label" }, "Light"), el("button", { class: run.metering ? "small primary" : "small",
        title: "Light levels in lux on the floor and what stands on it, from the beams as they are now, in false colour; the reading under the pointer is shown in the visualizer. The M key does the same.",
        onclick: async () => {
          try { await api("/api/visualizer", { json: { command: "meter", value: run.metering ? "off" : "on" } }); said.textContent = ""; }
          catch (error) { said.textContent = ` ${error.message}`; }
        } }, run.metering ? "Hide Lux" : "Lux Levels"),
      el("span", { class: "label" }, "Video"), run.filming
        ? el("button", { class: "small primary", onclick: async () => { await api("/api/visualizer", { json: { command: "record", value: "stop" } }).catch(() => null); } }, icon("stop"), "Stop")
        : ask("record", "start", [icon("record"), "Record"]),
      run.cues ? cueButtons(run, said) : null,
      run.output && run.output.on ? [el("span", { class: "label" }, "Rig"), el("button", { class: "small live", title: outputSays(run.output), onclick: () => go("output") }, "DMX Output On"), run.output.blackout || (run.cues && run.cues.running) ? blackoutButton(run.output) : null] : null,
      said);
  }
  put(bar, el("span", { class: "dot" }), el("div", { class: "body" }, el("div", { class: "title" }, title), el("div", { class: "lines" }, lines), steer),
    run.running && run.kind === "show" && !run.editor && !run.rendering ? el("button", { class: "small", title: "Opens the show's Stage in 3D: what is changed there is seen in the visualizer at once", onclick: () => editStage(run.name) }, icon("edit"), "Edit in 3D") : null,
    run.running ? el("button", { class: "small", onclick: async (event) => { event.currentTarget.disabled = true; renderRun(await api("/api/stop", { json: {} })); } }, icon("stop"), "Stop")
      : el("button", { class: "small", onclick: () => { runDismissed = run.started; renderRun(run); } }, "Dismiss"));
}

function pollRun() {
  clearTimeout(runTimer);
  runTimer = setTimeout(async () => {
    const busyNow = () => state.run && (state.run.running || (state.run.building && state.run.building.running)), was = busyNow();
    const built = state.run && state.run.building && state.run.building.running;
    try { renderRun(await api("/api/run")); } catch (error) { return; }
    if (built && !(state.run.building && state.run.building.running)) await buildEnded(state.run.building);
    else if (!built && state.run.building && state.run.building.running) drawEngines();
    if (busyNow() || (state.run.output && state.run.output.on)) pollRun();
    if (was && !busyNow()) loadShows();    // Unreal has closed: show what it changed
  }, document.hidden ? 5000 : 1500);    // behind other windows there is nobody to show it to: less often
}

// -------------------------------------------------------------------------------------- start

async function start() {
  try {
    state = await api("/api/state");
    setUnits();
  } catch (error) {
    put(document.querySelector("main"), el("div", { class: "page" }, notice(error.code === "forbidden"
      ? "This page must be opened by Openviz itself. Close it and start Openviz again."
      : error.message, "error")));
    return;
  }
  if ($("boot")) $("boot").remove();
  buildNav();
  $("version").textContent = state.version || "0.1 beta";
  $("remember-words").textContent = `Stay signed in on ${thisComputer()}`;
  $("remember-where").textContent = passwordStore();
  $("reveal-fixtures").replaceChildren(icon("folder"), showInFolder());
  $("build-fixture").replaceChildren(icon("plus"), "New Fixture Type");
  // With a window of its own (Windows), Openviz ends when the page has gone: this says it has not.
  setInterval(() => { api("/api/here").catch(() => {}); }, 30000);
  markSetup();
  api("/api/update").then(markUpdate).catch(() => {});
  warnIfStale();

  const file = $("file");
  file.addEventListener("change", () => { if (file.files.length) addFiles([...file.files]); file.value = ""; });
  // A file dropped anywhere on the window is taken, so a near miss does not make the browser open it.
  let over = 0;
  window.addEventListener("dragenter", () => { over += 1; const drop = $("drop"); if (drop) drop.classList.add("over"); });
  window.addEventListener("dragover", (event) => { event.preventDefault(); });
  window.addEventListener("dragleave", () => { over = Math.max(0, over - 1); const drop = $("drop"); if (drop && !over) drop.classList.remove("over"); });
  window.addEventListener("drop", (event) => {
    event.preventDefault();
    over = 0;
    const drop = $("drop");
    if (drop) drop.classList.remove("over");
    if (event.dataTransfer && event.dataTransfer.files.length) {
      const files = [...event.dataTransfer.files];
      if ($("view-shows").hidden) go("shows");
      addFiles(files);
    }
  });

  // Escape clears the patch selection (and closes the inspector), unless a field or a dialog has it.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || document.querySelector("dialog[open], .menu")) return;
    if (event.target.closest && event.target.closest("input, select, textarea")) return;
    const clear = [...document.querySelectorAll(".inspector.has-selection button")].find((button) => button.textContent === "Clear");
    if (clear) clear.click();
  });
  $("q").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(search, 180); });
  $("login").addEventListener("submit", login);
  $("reveal-fixtures").addEventListener("click", () => reveal("fixtures"));
  $("add-laser").addEventListener("click", () => laserDialog((answer) => {
    pageNotice().replaceChildren(notice(`${typeName(answer.file)} is saved in your fixture library, with ${answer.channels} channels. Add it to a show from the show's Patch tab.`, "ok"));
    loadLibrary();
  }));
  $("build-fixture").addEventListener("click", () => builderDialog({ done: (answer) => {
    pageNotice().replaceChildren(notice(`${typeName(answer.file)} is saved in your fixture library. Add it to a show from the show's Patch tab, or use it to replace a placeholder under Fixture Types.`, "ok"));
    loadLibrary();
  } }));

  try { route = Object.assign(route, JSON.parse(sessionStorage.getItem("route") || "{}")); } catch (error) { /* fine */ }
  go(route.view, route);
  search();
  renderRun(state.run);
  if (state.run.running || (state.output || {}).on) pollRun();
  loadXchange();
  // A show edited in Unreal while this window sat in the background shows its changes on return.
  window.addEventListener("focus", async () => {
    loadShows();
    try { state.stale = (await api("/api/state")).stale; warnIfStale(); } catch (error) { /* closed */ }
  });
  // Back in sight: what was asked less often, or not at all, meanwhile.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    if (xchangeTimer) loadXchange();
    if (state.run && (state.run.running || (state.run.building && state.run.building.running) || (state.run.output && state.run.output.on))) {
      api("/api/run").then(renderRun).catch(() => {});
      pollRun();
    }
  });
}

// Openviz keeps running the program it was opened with. After an update, say so, once.
function warnIfStale() {
  if (!state.stale || $("stale")) return;
  const banner = notice(`Openviz has been updated since this window opened. ${onMac() ? "Quit Openviz (⌘Q)" : "Close this window"} and open it again to use the new version. Close Unreal first if it is open.`, "info");
  banner.id = "stale";
  document.querySelector("main").prepend(banner);
}

start();
