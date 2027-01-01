"use strict";
// The light plot's sheets: which there are, what each shows, and the symbols fixtures are drawn with.
// The editor shows a sheet as it will be printed (launcher/svg.py draws it with the same calls as
// the PDF); what is clicked or dragged over on it can be taken off that sheet, or put on one of its own.
// Uses the helpers of app.js (el, put, api, icon, dialog, menuButton, notice, busy, plural).

const SVG = "http://www.w3.org/2000/svg";
const svgPart = (tag, props = {}) => { const node = document.createElementNS(SVG, tag); for (const [key, value] of Object.entries(props)) node.setAttribute(key, value); return node; };

const SHEET_VIEWS = [["plan", "Plan, from Above"], ["front", "Front, from the House"], ["back", "Back, from Upstage"], ["side", "Side, from Stage Left"], ["right", "Side, from Stage Right"], ["lux", "Light Levels on the Floor"]];
const VIEW_TITLES = { plan: "Plan view, from above", front: "Front view, from the house", back: "Back view, from upstage", side: "Side view, from stage left", right: "Side view, from stage right", lux: "Light levels, on the floor, everything at full" };
const SHEET_LAYOUTS = [["one", "One View"], ["columns", "Two Views, Side by Side"], ["rows", "Two Views, One above the Other"], ["four", "Four Views"]];
const viewOf = (view, more = {}) => Object.assign({ view, caption: "", scale: "auto", only: [], hide: [], hide_types: [], hide_layers: [], hide_objects: [], truss: true, scenery: true, screens: true, labels: "", focus: "", dimensions: null, spacing: null, window: [], marks: [], labels_at: {} }, more);
const sheetTitle = (sheet) => sheet.title || (sheet.panes.length > 1 ? viewsTitle(sheet.panes.map((pane) => pane.view)) : VIEW_TITLES[sheet.panes[0].view]);
// "Plan, front and side views": as paperwork.views_title has it.
const viewsTitle = (views) => { const names = [...new Set(views.map((view) => ({ plan: "plan", front: "front", back: "back", side: "side", right: "side", lux: "light level" })[view]))], said = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0]; return `${said[0].toUpperCase()}${said.slice(1)} views`; };
const newSheet = (pages, panes, more = {}) => { let n = 1; while (pages.some((sheet) => sheet.id === `sheet-${n}`)) n += 1; return Object.assign({ id: `sheet-${n}`, title: "", layout: panes.length > 2 ? "four" : panes.length > 1 ? "columns" : "one", key: true, notes: true, panes }, more); };

// A symbol as launcher/symbols.py describes it, for the page: dark on the paper's white.
function symbolArt(shapes, fill = "#ffffff", letters = "", size = 34) {
  const art = svgPart("svg", { viewBox: "-0.56 -0.56 1.12 1.12", width: size, height: size, class: "symbol", "aria-hidden": "true" });
  const bright = (hex) => { const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255); return 0.3 * r + 0.59 * g + 0.11 * b; };
  const ink = bright(fill) > 0.35 ? "#000000" : "#ffffff", fills = { fill, paper: "#ffffff", ink, tint: fill };
  for (const shape of shapes) {
    if (shape[0] === "circle") art.append(svgPart("circle", { cx: shape[1], cy: -shape[2], r: shape[3], fill: fills[shape[4]] || "none", stroke: shape[4] === "ink" ? "none" : "#000000", "stroke-width": 0.025 }));
    else art.append(svgPart(shape[0] === "poly" ? "polygon" : "polyline", { points: shape[1].map(([x, y]) => `${x},${-y}`).join(" "), fill: shape[0] === "poly" ? fills[shape[2]] || "none" : "none", stroke: shape[0] === "poly" ? "#000000" : ink, "stroke-width": 0.025 }));
  }
  if (letters) { const words = svgPart("text", { x: 0, y: 0.13, "text-anchor": "middle", "font-size": 0.38, "font-weight": 700, "font-family": "Helvetica, Arial, sans-serif", fill: "#000000", stroke: "#ffffff", "stroke-width": 0.12, "paint-order": "stroke", "stroke-linejoin": "round" }); words.textContent = letters; art.append(words); }
  return art;
}
const OUTLINE_ART = [["poly", [[-0.3, 0.42], [0.3, 0.42], [0.42, 0.1], [0.26, -0.42], [-0.26, -0.42], [-0.42, 0.1]], "fill"]];
const artOf = (known, key) => key === "outline" ? OUTLINE_ART : (known.find((entry) => entry.key === key) || { shapes: OUTLINE_ART }).shapes;

// How one fixture type is drawn: its symbol, a few letters on it, its colour. `change` saves; `done` draws whatever lies behind again.
function symbolDialog(entry, known, change, done) {
  dialog(`Symbol for ${entry.called}`, (close) => {
    const own = Object.assign({ symbol: "", letters: "", fill: "" }, entry.own), told = el("div"), grid = el("div", { class: "symbol-groups" }), sample = el("div", { class: "symbol-sample" });
    const fillOf = () => own.fill || entry.fill;
    const send = async (more) => {
      Object.assign(own, more);
      draw();
      try { if (await change({ types: { [entry.type]: more } })) await done(); } catch (error) { told.replaceChildren(notice(error.message, "error")); }
    };
    const letters = el("input", { type: "text", class: "narrow", maxlength: 4, value: own.letters, placeholder: "None", "aria-label": "Letters on the symbol", autocomplete: "off" });
    letters.addEventListener("change", () => send({ letters: letters.value.trim() }));
    const colour = el("input", { type: "color", value: fillOf(), "aria-label": "Colour of the symbol" });
    colour.addEventListener("change", () => send({ fill: colour.value }));
    const plain = el("button", { class: "small subtle", onclick: () => { colour.value = entry.fill; send({ fill: "" }); } }, "Automatic");
    const draw = () => {
      const now = own.symbol || entry.suited;
      const choice = (key, label, shapes) => el("button", { class: `symbol-choice${(own.symbol || "") === key ? " on" : ""}`, "aria-pressed": String((own.symbol || "") === key), onclick: () => send({ symbol: key }) }, symbolArt(shapes, "#ffffff", "", 44), el("span", {}, label));
      const groups = [["", [choice("", `Automatic: ${(known.find((one) => one.key === entry.suited) || { label: "True Outline" }).label}`, artOf(known, entry.suited)), choice("outline", "True Outline", OUTLINE_ART)]]];
      for (const one of known) { let group = groups.find(([name]) => name === one.group); if (!group) groups.push(group = [one.group, []]); group[1].push(choice(one.key, one.label, one.shapes)); }
      put(grid, groups.map(([name, choices]) => el("div", {}, name ? el("h4", {}, name) : null, el("div", { class: "symbol-grid" }, choices))));
      put(sample, symbolArt(artOf(known, now), fillOf(), own.letters, 84));
    };
    draw();
    return [[el("div", { class: "symbol-head" }, sample, el("div", { class: "fields" }, el("label", { class: "field" }, el("span", {}, "Letters"), letters), el("label", { class: "field" }, el("span", {}, "Colour"), el("span", { class: "badges" }, colour, plain))),
      el("p", { class: "help grow" }, "Letters, up to four, are set on the symbol. Types that share a symbol are told apart by their shade unless a colour is chosen.")), told, grid],
      [el("button", { class: "primary", onclick: close }, "Done")]];
  }, { wide: true });
}

// The card on the Paperwork tab: the sheets of the plot in their order.
function sheetsCard(detail, answer, change, redraw) {
  const pages = answer.edits.pages, card = el("div", { class: "card" });
  const save = async (next) => { if (await change({ pages: next })) { answer.edits.pages = next; card.replaceWith(sheetsCard(detail, answer, change, redraw)); } };
  const open = (index) => sheetEditor(detail, answer, change, index, () => { if (card.isConnected) card.replaceWith(sheetsCard(detail, answer, change, redraw)); redraw(); });
  const add = (panes, more) => { const next = [...pages, newSheet(pages, panes, more)]; return save(next).then(() => open(next.length - 1)); };
  const shows = (sheet) => sheet.panes.map((pane) => {
    const parts = [SHEET_VIEWS.find(([view]) => view === pane.view)[1]], out = pane.hide.length + pane.hide_types.length + pane.hide_layers.length;
    if (pane.only.length) parts.push(plural(pane.only.length, "chosen fixture"));
    if (out) parts.push([pane.hide.length ? plural(pane.hide.length, "fixture") : "", pane.hide_types.length ? plural(pane.hide_types.length, "type") : "", pane.hide_layers.length ? plural(pane.hide_layers.length, "layer") : ""].filter(Boolean).join(", ") + " hidden");
    if (!pane.truss || !pane.scenery || !pane.screens) parts.push(`without ${[pane.truss ? "" : "truss", pane.scenery ? "" : "scenery", pane.screens ? "" : "screens"].filter(Boolean).join(" and ")}`);
    return parts.join(" · ");
  }).join("; ");
  const swap = (index, by) => { const next = pages.slice(); [next[index], next[index + by]] = [next[index + by], next[index]]; return save(next); };
  put(card, el("div", { class: "card-head" }, el("div", {}, el("h3", {}, "Plot Sheets"), el("div", { class: "sub" }, "Each is a page of the Light Plot PDF, with its own views, scale and contents. Edit a sheet to choose what is on it.")),
    menuButton([icon("plus"), "Add Sheet"], [...SHEET_VIEWS.map(([view, label]) => ({ label, run: () => add([viewOf(view, { scale: "fit" })]) })), "-",
      { label: "Plan and Front on One Sheet", run: () => add([viewOf("plan"), viewOf("front")], { layout: "rows" }) }, { label: "Four Views on One Sheet", run: () => add([viewOf("plan"), viewOf("side"), viewOf("front"), viewOf("back")]) }], { class: "small" })),
    el("div", { class: "tablewrap" }, el("table", { class: "sheets" }, el("tbody", {}, pages.map((sheet, index) => el("tr", {}, el("td", { class: "num muted" }, String(index + 1)),
      el("td", {}, el("button", { class: "link", onclick: () => open(index) }, sheetTitle(sheet)), el("div", { class: "small-text muted" }, shows(sheet))),
      el("td", { class: "actions" }, el("button", { class: "small", onclick: () => open(index) }, icon("edit"), "Edit"),
        el("button", { class: "small subtle", title: "Move up", "aria-label": `Move ${sheetTitle(sheet)} up`, disabled: index === 0, onclick: () => swap(index, -1) }, "↑"), el("button", { class: "small subtle", title: "Move down", "aria-label": `Move ${sheetTitle(sheet)} down`, disabled: index === pages.length - 1, onclick: () => swap(index, 1) }, "↓"),
        el("button", { class: "small subtle", onclick: () => save([...pages.slice(0, index + 1), newSheet(pages, structuredClone(sheet.panes), { title: `${sheetTitle(sheet)} copy`, layout: sheet.layout, key: sheet.key, notes: sheet.notes }), ...pages.slice(index + 1)]) }, "Duplicate"),
        el("button", { class: "small subtle danger", disabled: pages.length === 1, title: pages.length === 1 ? "A plot has at least one sheet" : "", onclick: () => save(pages.filter((one) => one !== sheet)) }, icon("trash"), "Remove"))))))));
  return card;
}

// The sheet editor: the sheet in the middle, what is on it at the right.
function sheetEditor(detail, settings, change, start, closed) {
  let pages = structuredClone(settings.edits.pages), index = Math.min(start, pages.length - 1), active = 0, shown = null, chosen = new Set(), ghosts = false, zoom = 1, known = null, urls = [], asking = 0;
  let tool = "select", note = null;    // what a click on the sheet does; the note or dimension that is picked, by its number
  const past = [], stage = el("div", { class: "sheet-stage", tabindex: "0", "aria-label": "The sheet: click or drag over fixtures to select them" }), side = el("div", { class: "sheet-side" }), list = el("div", { class: "sheet-list", role: "tablist", "aria-label": "Sheets" }), told = el("div", { class: "sheet-told" }), openParts = new Set(["fixtures", "view", "sheet"]);
  const sheet = () => pages[index], pane = () => sheet().panes[active], view = () => shown && shown.views[active];
  const box = el("dialog", { class: "modal full sheet-editor" });

  // ---- keeping and drawing
  let waiting = Promise.resolve();
  const commit = (next, keep, to) => {    // one change after another; the sheet is drawn once the last is in. `to`: the sheet to go to
    past.push({ pages, index, active });
    if (past.length > 100) past.shift();
    pages = next;
    index = Math.min(to ?? index, pages.length - 1);
    active = to === undefined ? Math.min(active, sheet().panes.length - 1) : 0;
    if (to !== undefined) { shown = null; note = null; }
    if (!keep) chosen.clear();
    store();
  };
  const store = () => {
    const sent = pages;
    drawSide();
    drawList();
    waiting = waiting.then(() => change({ pages: sent })).then((fine) => { if (fine) settings.edits.pages = sent; return sent === pages ? load() : null; });
  };
  const undo = () => { const last = past.pop(); if (!last) return; ({ pages, index, active } = last); chosen.clear(); store(); };
  const setPane = (more, keep) => commit(pages.map((one, k) => k !== index ? one : Object.assign({}, one, { panes: one.panes.map((each, n) => n === active ? Object.assign({}, each, more) : each) })), keep);
  const setSheet = (more) => commit(pages.map((one, k) => k === index ? Object.assign({}, one, more) : one), true);
  const load = async () => {
    const mine = ++asking;
    stage.classList.add("busy");
    try {
      const paper = document.querySelector("[aria-label='Paper size']"), measures = document.querySelector("[aria-label='Units']");
      const answer = await api(`/api/paper/sheet?name=${encodeURIComponent(detail.name)}&sheet=${encodeURIComponent(sheet().id)}${ghosts ? "&ghosts=1" : ""}${paper ? `&paper=${paper.value}` : ""}${measures ? `&units=${measures.value}` : ""}`);
      if (mine !== asking) return;
      shown = answer;
      told.replaceChildren();
      drawSheet();
      drawSide();
    } catch (error) { if (mine === asking) told.replaceChildren(notice(error.message, "error")); }
    if (mine === asking) stage.classList.remove("busy");
  };

  // ---- the sheet
  let svg = null, over = null;
  const drawSheet = () => {
    const at = [stage.scrollLeft, stage.scrollTop];
    for (const url of urls.splice(0)) URL.revokeObjectURL(url);
    svg = document.importNode(new DOMParser().parseFromString(shown.svg, "image/svg+xml").documentElement, true);
    for (const picture of svg.querySelectorAll("image[data-picture]")) {
      const kept = shown.pictures[picture.dataset.picture];
      if (!kept) continue;
      const url = URL.createObjectURL(new Blob([Uint8Array.from(atob(kept.data), (c) => c.charCodeAt(0))], { type: kept.type }));
      urls.push(url);
      picture.setAttribute("href", url);
    }
    for (const group of svg.querySelectorAll("g.fixture")) {
      const row = shown.fixtures[group.dataset.id], words = svgPart("title");
      if (row) { words.textContent = `${row.id ? `${row.id}  ` : ""}${row.name}, ${row.called}`; group.prepend(words); }
    }
    over = svgPart("g", { class: "over" });
    svg.append(over);
    put(stage, svg);
    fit();
    mark();
    [stage.scrollLeft, stage.scrollTop] = at;
  };
  const fit = () => { if (!svg) return; const [, , w, h] = svg.getAttribute("viewBox").split(" ").map(Number), room = Math.min((stage.clientWidth - 24) / w, (stage.clientHeight - 24) / h); svg.setAttribute("width", w * room * zoom); svg.setAttribute("height", h * room * zoom); };
  const groups = () => svg ? [...svg.querySelectorAll(`g.pane[data-id="${active}"] g.fixture`)] : [];
  const mark = (band) => {
    if (!over) return;
    over.replaceChildren();
    if (sheet().panes.length > 1) {
      const field = svg.querySelector(`g.pane[data-id="${active}"] > clipPath rect`);
      if (field) over.append(svgPart("rect", { x: field.getAttribute("x"), y: field.getAttribute("y"), width: field.getAttribute("width"), height: field.getAttribute("height"), class: "active-view" }));
    }
    for (const group of groups()) {
      if (!chosen.has(group.dataset.id)) continue;
      const b = group.getBBox();
      over.append(svgPart("rect", { x: b.x - 1.5, y: b.y - 1.5, width: b.width + 3, height: b.height + 3, rx: 1.5, class: "chosen" }));
    }
    if (note !== null) {
      const group = svg.querySelector(`g.pane[data-id="${active}"] g.note[data-id="${note}"]`), b = group && group.getBBox();
      if (b) over.append(svgPart("rect", { x: b.x - 2, y: b.y - 2, width: b.width + 4, height: b.height + 4, rx: 1.5, class: "chosen" }));
    }
    if (band) over.append(svgPart("rect", { x: band[0], y: band[1], width: band[2], height: band[3], class: "band" }));
  };
  // The sheet's points and the stage's millimetres, in the view that is worked on.
  const toStage = ([x, y]) => { const [l, b, r, t] = view().area, [x0, y0, x1, y1] = view().frame, high = Number(svg.getAttribute("viewBox").split(" ")[3]); return [x0 + (x - l) / (r - l) * (x1 - x0), y0 + (high - y - b) / (t - b) * (y1 - y0)]; };
  const middleOf = (group) => { const b = group.getBBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
  // A place a dimension begins or ends at: the middle of a fixture that is near, else where the pointer is; straight across or up where it nearly is.
  const snapped = (at, from) => {
    const near = groups().map(middleOf).map((m) => [Math.hypot(m[0] - at[0], m[1] - at[1]), m]).sort((a, b) => a[0] - b[0])[0], reach = 7 / svg.getScreenCTM().a;
    let to = near && near[0] < Math.max(reach, 3) ? near[1] : at;
    if (from) { if (Math.abs(to[1] - from[1]) < Math.max(reach, Math.abs(to[0] - from[0]) * 0.05)) to = [to[0], from[1]]; else if (Math.abs(to[0] - from[0]) < Math.max(reach, Math.abs(to[1] - from[1]) * 0.05)) to = [from[0], to[1]]; }
    return to;
  };
  const setMarks = (marks) => setPane({ marks }, true);
  const textDialog = (at, number) => dialog(number === undefined ? "Add a Note" : "Edit Note", (closeIt) => {
    const words = el("textarea", { rows: "4", class: "wide", "aria-label": "Note", autofocus: true, maxlength: 1000 }, number === undefined ? "" : pane().marks[number].text), save = () => {
      const text = words.value.trimEnd();
      closeIt();
      if (number === undefined) { if (text.trim()) setMarks([...pane().marks, { kind: "text", at, text }]); } else setMarks(text.trim() ? pane().marks.map((one, k) => k === number ? Object.assign({}, one, { text }) : one) : pane().marks.filter((_, k) => k !== number));
    };
    words.addEventListener("keydown", (event) => { if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) save(); });
    return [[words, el("p", { class: "help" }, "Stays at its place on the stage, at any scale.")], [el("button", { onclick: closeIt }, "Cancel"), el("button", { class: "primary", onclick: save }, number === undefined ? "Add" : "Save")]];
  });
  const useTool = (name) => { tool = name; stage.dataset.tool = name; chosen.clear(); note = null; mark(); drawTools(); drawSide(); };
  const select = (uuids, more) => { note = null; const there = new Set([...(view() ? view().shown : []), ...(ghosts && view() ? view().hidden : [])]); if (!more) chosen.clear(); for (const uuid of uuids) if (there.has(uuid)) chosen.add(uuid); mark(); drawSide(); };
  const placeOf = (event) => { const at = new DOMPoint(event.clientX, event.clientY).matrixTransform(svg.getScreenCTM().inverse()); return [at.x, at.y]; };
  stage.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || !svg || !svg.contains(event.target)) return;
    const field = event.target.closest("g.pane"), from = placeOf(event), more = event.shiftKey || event.metaKey || event.ctrlKey, hit = event.target.closest("g.fixture");
    let now = field ? Number(field.dataset.id) : active, moved = false;
    if (!field) {    // the clear paper of a view belongs to it too
      const all = [...svg.querySelectorAll("g.pane")].findIndex((one) => { const r = one.querySelector("clipPath rect"); if (!r) return false; const [x, y, w, h] = ["x", "y", "width", "height"].map((key) => Number(r.getAttribute(key))); return from[0] >= x && from[0] <= x + w && from[1] >= y && from[1] <= y + h; });
      if (all >= 0) now = all;
    }
    if (now !== active) { active = now; chosen.clear(); note = null; drawSide(); mark(); }
    stage.focus({ preventScroll: true });
    event.preventDefault();
    const follow = (moving, done) => { const move = (next) => moving(placeOf(next), next), up = (next) => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); done(placeOf(next), next); }; window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); };
    if (tool === "text") { textDialog(toStage(from)); return; }
    if (tool === "dimension") {
      const a = snapped(from), line = svgPart("line", { x1: a[0], y1: a[1], x2: a[0], y2: a[1], class: "measuring" });
      over.append(line);
      follow((to) => { const b = snapped(to, a); line.setAttribute("x2", b[0]); line.setAttribute("y2", b[1]); }, (to) => { const b = snapped(to, a); line.remove(); if (Math.hypot(b[0] - a[0], b[1] - a[1]) > 4) setMarks([...pane().marks, { kind: "dimension", from: toStage(a), to: toStage(b) }]); });
      return;
    }
    if (tool === "window") {
      const area = (to) => [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.abs(to[0] - from[0]), Math.abs(to[1] - from[1])];
      follow((to) => mark(area(to)), (to) => { const [x, y, w, h] = area(to); useTool("select"); if (w < 8 || h < 8) return; const [x0, y1] = toStage([x, y]), [x1, y0] = toStage([x + w, y + h]); setPane({ window: [x0, y0, x1, y1], scale: "fit" }); });
      return;
    }
    const label = event.target.closest("g.label"), drawn = event.target.closest("g.note");
    if (drawn) {    // a note or a dimension: picked, dragged along, opened by a second click
      note = Number(drawn.dataset.id);
      chosen.clear();
      mark();
      drawSide();
      let gone = false;
      const number = note, by = (to) => [to[0] - from[0], to[1] - from[1]];
      follow((to) => { if (Math.hypot(...by(to)) > 1.5) gone = true; if (gone) drawn.setAttribute("transform", `translate(${by(to).join(" ")})`); }, (to) => {
        if (!gone) return;
        const [ax, ay] = toStage(from), [bx, by_] = toStage(to), shift = ([x, y]) => [x + bx - ax, y + by_ - ay];
        setMarks(pane().marks.map((one, k) => k !== number ? one : one.kind === "text" ? Object.assign({}, one, { at: shift(one.at) }) : Object.assign({}, one, { from: shift(one.from), to: shift(one.to) })));
      });
      return;
    }
    if (label && !more) {    // a label dragged away from what it lies on
      const owner = label.dataset.id, group = groups().find((one) => one.dataset.id === owner);
      let gone = false;
      const by = (to) => [to[0] - from[0], to[1] - from[1]];
      follow((to) => { if (Math.hypot(...by(to)) > 1.5) gone = true; if (gone) label.setAttribute("transform", `translate(${by(to).join(" ")})`); }, (to) => {
        if (!gone || !group) { select([owner]); return; }
        const [lx, ly] = middleOf(label), [gx, gy] = middleOf(group), [dx, dy] = by(to), millimetre = 72 / 25.4;
        setPane({ labels_at: Object.assign({}, pane().labels_at, { [owner]: [(lx + dx - gx) / millimetre, -(ly + dy - gy) / millimetre] }) }, true);
      });
      return;
    }
    const band = (to) => [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.abs(to[0] - from[0]), Math.abs(to[1] - from[1])];
    const move = (next) => { const to = placeOf(next); if (!moved && Math.hypot(next.clientX - event.clientX, next.clientY - event.clientY) < 5) return; moved = true; mark(band(to)); };
    const up = (next) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (moved) {
        const [x, y, w, h] = band(placeOf(next));
        select(groups().filter((group) => { const b = group.getBBox(), cx = b.x + b.width / 2, cy = b.y + b.height / 2; return cx >= x && cx <= x + w && cy >= y && cy <= y + h; }).map((group) => group.dataset.id), more);
      } else if (hit) {
        const uuid = hit.dataset.id;
        if (more && chosen.has(uuid)) { chosen.delete(uuid); mark(); drawSide(); } else select([uuid], more);
      } else if (!more) { note = null; select([]); }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
  stage.addEventListener("dblclick", (event) => { const drawn = tool === "select" && event.target.closest("g.note"); if (drawn && pane().marks[Number(drawn.dataset.id)]?.kind === "text") textDialog(null, Number(drawn.dataset.id)); });
  const scaleTo = (value) => { zoom = Math.max(1, Math.min(8, value)); fit(); };
  stage.addEventListener("wheel", (event) => { if (!event.ctrlKey && !event.metaKey) return; event.preventDefault(); scaleTo(zoom * Math.exp(-event.deltaY * 0.01)); }, { passive: false });

  // ---- taking things off a view, and putting them back
  const hide = (uuids) => { if (!uuids.length) return; const out = new Set(uuids), only = pane().only.filter((uuid) => !out.has(uuid)); setPane(pane().only.length && only.length ? { only } : { hide: [...new Set([...pane().hide, ...uuids])] }); };
  const unhide = (uuids) => {
    const back = new Set(uuids), rows = uuids.map((uuid) => shown.fixtures[uuid]).filter(Boolean);
    // One that is out because of its type or layer comes back alone: what else is of that type or layer stays out by itself.
    const types = pane().hide_types.filter((type) => rows.some((row) => row.type === type)), layers = pane().hide_layers.filter((layer) => rows.some((row) => row.layer === layer));
    const still = Object.entries(shown.fixtures).filter(([uuid, row]) => !back.has(uuid) && (types.includes(row.type) || layers.includes(row.layer))).map(([uuid]) => uuid);
    setPane({ hide: [...new Set([...pane().hide.filter((uuid) => !back.has(uuid)), ...still])], hide_types: pane().hide_types.filter((type) => !types.includes(type)), hide_layers: pane().hide_layers.filter((layer) => !layers.includes(layer)),
      only: pane().only.length ? [...new Set([...pane().only, ...uuids])] : [] });
  };
  const ownSheet = (uuids, move) => {    // a front view of these alone, at the scale that fits them
    const called = "Front elevation", taken = pages.filter((one) => one.title.startsWith(called)).length;
    const made = newSheet(pages, [viewOf("front", { scale: "fit", only: uuids })], { title: taken ? `${called} ${taken + 1}` : called });
    const out = new Set(uuids), left = pages.map((one, k) => k !== index || !move ? one : Object.assign({}, one, { panes: one.panes.map((each, n) => n === active ? Object.assign({}, each, { hide: [...new Set([...each.hide, ...out])] }) : each) }));
    commit([...left.slice(0, index + 1), made, ...left.slice(index + 1)], false, index + 1);
  };

  // ---- the panel at the right
  const field = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);
  const pick = (label, options, value, set) => { const list_ = el("select", { "aria-label": label }, options.map(([key, words]) => el("option", { value: String(key), selected: String(key) === String(value) }, words))); list_.addEventListener("change", () => set(options[list_.selectedIndex][0])); return field(label, list_); };
  const check = (label, on, set, title) => { const tick = el("input", { type: "checkbox", checked: on }); tick.addEventListener("change", () => set(tick.checked)); return el("label", { class: "check", title: title || "" }, tick, label); };
  const part = (key, title, ...body) => { const fold = el("details", { class: "sheet-part", open: openParts.has(key) }, el("summary", {}, title), body); fold.addEventListener("toggle", () => { if (fold.open) openParts.add(key); else openParts.delete(key); }); return fold; };
  const drawSide = () => {
    const now = pane(), at = side.scrollTop, seen = view(), several = sheet().panes.length > 1, flat = now.view === "plan" || now.view === "lux";
    const title = el("input", { type: "text", value: sheet().title, placeholder: sheetTitle(Object.assign({}, sheet(), { title: "" })), "aria-label": "Sheet title", autocomplete: "off", maxlength: 120 });
    title.addEventListener("change", () => setSheet({ title: title.value.trim() }));
    const rows = shown ? Object.entries(shown.fixtures) : [], total = rows.length, ids = [...chosen], hiddenOnes = seen ? ids.filter((uuid) => seen.hidden.includes(uuid)) : [], shownOnes = ids.filter((uuid) => !hiddenOnes.includes(uuid));
    const above = flat && seen ? seen.stacks : [], many = above.reduce((sum, spot) => sum + spot.length, 0);
    const by = (label, entries) => entries.length ? menuButton(label, entries.map(([name, uuids]) => ({ label: name || "(none)", hint: plural(uuids.length, "fixture"), run: () => select(uuids) })), { class: "small" }) : null;
    const grouped = (key) => { const found = new Map(); for (const [uuid, row] of rows) { if (!found.has(row[key])) found.set(row[key], []); found.get(row[key]).push(uuid); } return [...found].sort((a, b) => a[0].localeCompare(b[0])); };
    const usual = settings.edits, on = (key) => now[key] === null ? usual[key] : now[key];
    const labels = { id_patch: "ID and Address", id: "ID", patch: "Address", purpose: "Purpose (or ID)", none: "Nothing" };
    const flipList = (key, name, visible) => setPane({ [key]: visible ? now[key].filter((one) => one !== name) : [...now[key], name] }, true);
    put(side,
      several ? el("div", { class: "seg", role: "group", "aria-label": "View" }, sheet().panes.map((each, k) => el("button", { class: k === active ? "on" : "", "aria-pressed": String(k === active), onclick: () => { active = k; chosen.clear(); note = null; mark(); drawSide(); } }, SHEET_VIEWS.find(([key]) => key === each.view)[1].split(",")[0]))) : null,
      many ? el("div", { class: "notice info" }, icon("info"), el("div", {}, `${plural(many, "fixture")} here hang above one another in ${plural(above.length, "place")} and cannot be told apart from above.`,
        el("div", { class: "fields tight" }, el("button", { class: "small", onclick: () => ownSheet(above.flat(), true) }, "Move to an Elevation of Their Own"), el("button", { class: "small", onclick: () => hide(above.flatMap((spot) => spot.slice(1))) }, "Hide All but the Highest"), el("button", { class: "small subtle", onclick: () => select(above.flat()) }, "Select Them")))) : null,
      note !== null && now.marks[note] ? el("div", { class: "sheet-chosen" }, el("b", {}, now.marks[note].kind === "text" ? "Note" : "Dimension"), el("div", { class: "fields tight" }, now.marks[note].kind === "text" ? el("button", { class: "small primary", onclick: () => textDialog(null, note) }, "Edit…") : null,
        el("button", { class: "small danger", title: "Delete", onclick: () => { const gone = note; note = null; setMarks(now.marks.filter((_, k) => k !== gone)); } }, "Remove"))) : null,
      part("fixtures", seen ? `Fixtures: ${seen.shown.length} of ${total} on This View` : "Fixtures",
        ids.length ? el("div", { class: "sheet-chosen" }, el("b", {}, `${ids.length} selected`), el("div", { class: "fields tight" }, shownOnes.length ? el("button", { class: "small primary", title: "Delete", onclick: () => hide(shownOnes) }, "Hide on This View") : null, hiddenOnes.length ? el("button", { class: "small primary", onclick: () => unhide(hiddenOnes) }, "Show Again") : null,
          el("button", { class: "small", onclick: () => setPane({ only: ids, hide: [], hide_types: [], hide_layers: [] }) }, "Show Only These"), el("button", { class: "small", onclick: () => ownSheet(ids, true) }, "Move to a New Sheet"), el("button", { class: "small subtle", onclick: () => ownSheet(ids, false) }, "Copy to a New Sheet")))
          : el("p", { class: "help" }, "Click fixtures on the sheet or drag over several, then hide them here or give them a sheet of their own. Shift adds to the selection."),
        el("div", { class: "fields tight" }, el("span", { class: "small-text muted" }, "Select"), by("By Type", grouped("called")), by("By Truss", shown ? shown.positions.map((one) => [one.name, one.fixtures]) : []), by("By Layer", grouped("layer")), by("By Group", shown ? shown.groups.map((one) => [one.name, one.fixtures]) : [])),
        seen && seen.hidden.length ? el("div", { class: "fields tight" }, el("span", { class: "small-text" }, `${seen.hidden.length} hidden`), check("Show Faintly", ghosts, (value) => { ghosts = value; chosen.clear(); load(); }, "In the editor only, so that they can be picked and shown again"), el("button", { class: "small subtle", onclick: () => setPane({ only: [], hide: [], hide_types: [], hide_layers: [] }) }, "Show All")) : null),
      part("view", several ? "This View" : "View", el("div", { class: "sheet-block" }, pick("View", SHEET_VIEWS, now.view, (next) => setPane({ view: next }, true)),
        several ? (() => { const words = el("input", { type: "text", value: now.caption, placeholder: VIEW_TITLES[now.view].split(",")[0], "aria-label": "Caption", autocomplete: "off", maxlength: 120 }); words.addEventListener("change", () => setPane({ caption: words.value.trim() }, true)); return field("Caption", words); })() : null,
        pick("Scale", [["auto", several ? "Same as the Other Views" : "Same as the Other Sheets"], ["fit", "As Large as Fits"], ...settings.scales], now.scale, (scale) => setPane({ scale }, true)),
        now.window.length ? el("div", { class: "fields tight" }, el("span", { class: "small-text" }, "Cut to a part of the stage."), el("button", { class: "small", onclick: () => setPane({ window: [], scale: "auto" }) }, "Show All of It")) : null,
        Object.keys(now.labels_at).length ? el("div", { class: "fields tight" }, el("span", { class: "small-text" }, `${plural(Object.keys(now.labels_at).length, "label")} moved by hand.`), el("button", { class: "small subtle", onclick: () => setPane({ labels_at: {} }, true) }, "Reset Labels")) : null,
        seen && !(typeof now.scale === "number") ? el("p", { class: "help" }, `Drawn at ${seen.scale}.`) : null,
        now.view === "lux" ? null : pick("Labels", [["", `As the Whole Plot (${labels[usual.labels]})`], ...Object.entries(labels)], now.labels, (value) => setPane({ labels: value }, true)),
        el("div", { class: "fields tight" }, check("Truss", now.truss, (truss) => setPane({ truss }, true)), check("Scenery", now.scenery, (scenery) => setPane({ scenery }, true)), check("Screens", now.screens, (screens) => setPane({ screens }, true)),
          now.view === "lux" ? null : check("Truss Dimensions", on("dimensions"), (dimensions) => setPane({ dimensions }, true)), now.view === "plan" ? check("Fixture Spacing", on("spacing"), (spacing) => setPane({ spacing }, true)) : null))),
      part("sheet", "Sheet", el("div", { class: "sheet-block" }, field("Title", title), pick("Layout", SHEET_LAYOUTS, sheet().layout, (layout) => {
        const room = { one: 1, columns: 2, rows: 2, four: 4 }[layout], panes = sheet().panes.slice(0, room);
        for (const [each] of SHEET_VIEWS) if (panes.length < room && !panes.some((one) => one.view === each)) panes.push(viewOf(each));
        setSheet({ layout, panes });
      }), el("div", { class: "fields tight" }, check("Key", sheet().key, (key) => setSheet({ key })), check("How to Read It", sheet().notes, (notes) => setSheet({ notes }), "The lines under the key that explain labels, symbols and dimensions")))),
      part("types", "Fixture Types", known ? el("div", { class: "sheet-types" }, known.types.filter((entry) => !entry.own.hidden).map((entry) => el("div", { class: "sheet-type" }, check("", !now.hide_types.includes(entry.type), (value) => flipList("hide_types", entry.type, value), "On this view"),
        el("button", { class: "symbol-button", title: "Change its symbol", "aria-label": `${entry.called}: change its symbol`, onclick: () => symbolDialog(entry, known.symbols, change, async () => { await loadTypes(); await load(); }) }, symbolArt(artOf(known.symbols, entry.symbol), entry.fill, entry.letters, 30)), el("span", {}, entry.called, el("span", { class: "muted" }, `  ${entry.count}`))))) : el("p", { class: "help" }, "Loading…"),
        el("p", { class: "help" }, "Click a symbol to change it, for every sheet. A type can be left off all paper on the Paperwork tab.")),
      shown && shown.layers.length > 1 ? part("layers", "Layers", el("div", { class: "sheet-types" }, shown.layers.map((layer) => check(layer || "(none)", !now.hide_layers.includes(layer), (value) => flipList("hide_layers", layer, value))))) : null,
      shown && shown.objects.length ? part("objects", "Truss, Scenery and Screens", el("div", { class: "sheet-types" }, shown.objects.map((one) => check(one.name, !now.hide_objects.includes(one.key), (value) => flipList("hide_objects", one.key, value))))) : null);
    side.scrollTop = at;
  };
  const drawList = () => put(list, pages.map((one, k) => el("button", { role: "tab", "aria-selected": String(k === index), class: k === index ? "on" : "", title: sheetTitle(one), onclick: () => { if (k === index) return; index = k; active = 0; chosen.clear(); note = null; shown = null; drawList(); drawSide(); load(); } }, el("b", {}, String(k + 1)), el("span", {}, sheetTitle(one)))),
    menuButton([icon("plus"), "Add Sheet"], SHEET_VIEWS.map(([each, label]) => ({ label, run: () => commit([...pages, newSheet(pages, [viewOf(each, { scale: "fit" })])], false, pages.length) })), { class: "small" }));
  const loadTypes = async () => { try { known = await api(`/api/paper/types?name=${encodeURIComponent(detail.name)}`); drawSide(); } catch (error) { told.replaceChildren(notice(error.message, "error")); } };

  // ---- the window
  const close = () => { box.close(); };
  const onKey = (event) => {
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement && document.activeElement.tagName)) return;
    const command = event.metaKey || event.ctrlKey;
    if ((event.key === "Delete" || event.key === "Backspace") && note !== null) { event.preventDefault(); const gone = note; note = null; setMarks(pane().marks.filter((_, k) => k !== gone)); }
    else if (!command && ({ v: "select", t: "text", d: "dimension", c: "window" })[event.key.toLowerCase()]) useTool(({ v: "select", t: "text", d: "dimension", c: "window" })[event.key.toLowerCase()]);
    else if ((event.key === "Delete" || event.key === "Backspace") && chosen.size) { event.preventDefault(); hide([...chosen].filter((uuid) => view() && view().shown.includes(uuid))); }
    else if (command && event.key.toLowerCase() === "z") { event.preventDefault(); undo(); }
    else if (command && event.key.toLowerCase() === "a") { event.preventDefault(); select(view() ? view().shown : []); }
  };
  box.addEventListener("keydown", onKey);
  box.addEventListener("cancel", (event) => { if (tool !== "select" && document.querySelectorAll("dialog[open]").length === 1) { event.preventDefault(); useTool("select"); return; } if (chosen.size && document.querySelectorAll("dialog[open]").length === 1) { event.preventDefault(); select([]); } });    // Escape lets go of what is selected first
  const resized = new ResizeObserver(() => fit());
  box.addEventListener("close", () => { resized.disconnect(); for (const url of urls.splice(0)) URL.revokeObjectURL(url); box.remove(); waiting.then(() => closed && closed()); });
  const tools = el("div", { class: "seg", role: "group", "aria-label": "Tool" });
  const drawTools = () => put(tools, [["select", "Select", "Pick fixtures, drag labels, notes and dimensions (V)"], ["text", "Note", "Click where a note goes (T)"], ["dimension", "Dimension", "Drag from one thing to another; it catches the middles of fixtures (D)"], ["window", "Crop", "Drag over the part of the stage this view is to show (C)"]].map(([name, label, title]) => el("button", { class: tool === name ? "on" : "", "aria-pressed": String(tool === name), title, onclick: () => useTool(name) }, label)));
  drawTools();
  put(box, el("div", { class: "dialog-head" }, el("h3", {}, "Plot Sheets"), tools, el("div", { class: "fields tight" }, el("button", { class: "small subtle", title: `${onMac() ? "⌘" : "Ctrl+"}Z`, onclick: undo }, "Undo"), el("button", { class: "small subtle", "aria-label": "Zoom out", onclick: () => scaleTo(zoom / 1.4) }, "−"), el("button", { class: "small subtle", onclick: () => scaleTo(1) }, "Whole Sheet"), el("button", { class: "small subtle", "aria-label": "Zoom in", onclick: () => scaleTo(zoom * 1.4) }, "+"),
    el("button", { class: "primary small", onclick: close }, "Done"))), told, el("div", { class: "sheet-room" }, list, stage, side));
  document.body.append(box);
  box.showModal();
  resized.observe(stage);
  drawList();
  drawSide();
  load();
  loadTypes();
}
