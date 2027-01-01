"use strict";
// A show's Stage tab: the rig as it stands, to look at from above, from the house, from the side or in
// 3D, and to change: select, move, rotate, size, add, duplicate, remove. Whatever file a thing is kept in
// is the launcher's business (stage.py); an open show follows within half a second.
//
// The drawing is Stage3D's (stage3d.js). What is laid over it (names, handles, guides) is drawn on a
// plain canvas on top, in the window's pixels.

// Lengths as people say them: metres, or feet and inches where that is chosen; read either way whatever is
// shown: 3.5, 3.5m, 350cm, 12' 6", 12ft, 150in, 6 1/2".
const Lengths = {
  feet: false,
  unit() { return this.feet ? "ft" : "m"; },
  // For a field: to the millimetre, or the sixteenth of an inch.
  field(m) {
    if (!this.feet) return String(Math.round(m * 1000) / 1000 + 0);
    const parts = Math.round(Math.abs(m) / 0.0254 * 16), feet = Math.floor(parts / 192), inches = Math.floor((parts - feet * 192) / 16);
    let over = parts % 16, under = 16;
    while (over && over % 2 === 0) { over /= 2; under /= 2; }
    const small = over ? `${inches ? `${inches} ` : ""}${over}/${under}"` : inches ? `${inches}"` : "";
    return `${m < 0 && parts ? "-" : ""}${[feet || !small ? `${feet}'` : "", small].filter(Boolean).join(" ")}`;
  },
  // For the picture: to the centimetre, or the inch.
  say(m) {
    if (!this.feet) return `${(Math.abs(m) < 0.005 ? 0 : m).toFixed(2)} m`;
    const inches = Math.round(m / 0.0254);
    return this.field(inches * 0.0254);
  },
  // Metres from what was typed; NaN if it is no length.
  read(text) {
    const said = text.trim().toLowerCase().replace(/[\u2018\u2019\u2032]/g, "'").replace(/[\u201c\u201d\u2033]/g, '"').replace(/''/g, '"').replace(/\s+/g, " ").replace(/\u2212/g, "-");
    const plain = /^[-+]?\d*[.,]?\d+$/.exec(said);
    if (plain) return Number(said.replace(",", ".")) * (this.feet ? 0.3048 : 1);
    const metric = /^([-+]?\d*[.,]?\d+) ?(m|metres?|meters?|cm|mm)$/.exec(said);
    if (metric) return Number(metric[1].replace(",", ".")) * ({ m: 1, c: 0.01 }[metric[2][0]] ?? 1) * (metric[2] === "mm" ? 0.001 : 1);
    const number = (words) => { const found = /^(?:(\d*[.,]?\d+)(?: |-|$))?(?:(\d+)\/(\d+))?$/.exec(words.trim()); return found && (found[1] || found[2]) && found[3] !== "0" ? Number((found[1] || "0").replace(",", ".")) + (found[2] ? found[2] / found[3] : 0) : NaN; };
    const imperial = /^([-+])?(?:([\d., /]+?) ?(?:'|ft|feet|foot))?[ -]*(?:([\d., /-]+?) ?(?:"|in|inch|inches))?$/.exec(said);
    if (!imperial || (!imperial[2] && !imperial[3])) return NaN;
    return (imperial[1] === "-" ? -1 : 1) * ((imperial[2] ? number(imperial[2]) : 0) * 12 + (imperial[3] ? number(imperial[3]) : 0)) * 0.0254;
  },
};

const stageKept = { name: null, panel: null, refresh: null, dispose: null };
let stageWants = null;    // the view a Stage that is about to be opened is to begin in
const editStage = (name) => { stageWants = "orbit"; go("show", { show: name, tab: "stage" }); };
const stageViews = {};    // per show: how it was looked at, for when its tab is opened again

function stagePanel(row) {
  const name = row.name;
  const wants = stageWants;
  stageWants = null;
  if (stageKept.name === name && stageKept.panel) { gather(stageKept.refresh()); if (wants) stageKept.look(wants); return stageKept.panel; }
  if (stageKept.dispose) stageKept.dispose();

  // --------------------------------------------------------------------------- small arithmetic
  const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const times = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const long = (a) => Math.hypot(a[0], a[1], a[2]);
  const round = (value, step) => Math.round(value / step) * step;
  const matrixOf = (at) => [at[0], at[1], at[2], 0, at[3], at[4], at[5], 0, at[6], at[7], at[8], 0, at[9] / 1000, at[10] / 1000, at[11] / 1000, 1];
  const multiply = (a, b) => { const out = new Array(16); for (let c = 0; c < 4; c += 1) for (let r = 0; r < 4; r += 1) out[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3]; return out; };
  const through = (m, p) => [m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12], m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13], m[2] * p[0] + m[6] * p[1] + m[10] * p[2] + m[14]];
  const along = (m, p) => [m[0] * p[0] + m[4] * p[1] + m[8] * p[2], m[1] * p[0] + m[5] * p[1] + m[9] * p[2], m[2] * p[0] + m[6] * p[1] + m[10] * p[2]];
  const column = (m, k) => [m[k * 4], m[k * 4 + 1], m[k * 4 + 2]];
  const turnedAbout = (v, axis, degrees) => {    // a direction turned about a line one long, right-handed
    const c = Math.cos(degrees * Math.PI / 180), s = Math.sin(degrees * Math.PI / 180), much = dot(axis, v) * (1 - c);
    return [c * v[0] + s * (axis[1] * v[2] - axis[2] * v[1]) + much * axis[0], c * v[1] + s * (axis[2] * v[0] - axis[0] * v[2]) + much * axis[1], c * v[2] + s * (axis[0] * v[1] - axis[1] * v[0]) + much * axis[2]];
  };
  const UPWARD = [0, 0, 1];
  const spun = (m, degrees, about, by, axis = UPWARD) => {    // the same thing turned about a line through `about` (the vertical unless given), then shifted
    if (!degrees) return [...m.slice(0, 12), m[12] + by[0], m[13] + by[1], m[14] + by[2], 1];
    const middle = [about[0], about[1], about[2] || 0], away = turnedAbout([m[12] - middle[0], m[13] - middle[1], m[14] - middle[2]], axis, degrees);
    return [0, 1, 2].flatMap((k) => [...turnedAbout([m[k * 4], m[k * 4 + 1], m[k * 4 + 2]], axis, degrees), 0]).concat(away.map((part, k) => middle[k] + part + by[k]), 1);
  };
  // Its rotation as three angles, as the core reads one: about the world's X, then Y, then Z.
  const angles = (m) => {
    const [u, v, w] = [0, 1, 2].map((k) => { const c = column(m, k), size = long(c) || 1; return times(c, 1 / size); });
    const y = Math.asin(Math.max(-1, Math.min(1, -u[2])));
    const found = Math.abs(u[2]) > 0.999999 ? [Math.atan2(-w[1], v[1]) , y, 0] : [Math.atan2(v[2], w[2]), y, Math.atan2(u[1], u[0])];
    return found.map((angle) => Math.round(angle * 180 / Math.PI * 100) / 100 + 0);
  };
  const say2 = (value) => Lengths.say(value);

  // --------------------------------------------------------------------------- what is kept while the tab is open
  const kept = stageViews[name] = stageViews[name] || { view: null, snap: 0.1, labels: true, aims: false, showHidden: false, carry: true, light: null, locked: {}, groups: {}, wide: false };
  const RIGGING = ["truss", "triangle", "pipe", "circle", "corner", "boom"];
  const AMBER = [0.95, 0.66, 0.23];
  const MEASURES = {    // a set piece's measures: what each is called, and the axis of its own it lies along, where it can be drawn out
    deck: [["width", "Width", 0], ["depth", "Depth", 1], ["height", "Height", 2]], drape: [["width", "Width", 0], ["height", "Height", 2]],
    truss: [["width", "Length", 0], ["depth", "Profile", null]], box: [["width", "Width", 0], ["depth", "Depth", 1], ["height", "Height", 2]],
    person: [["height", "Height", null]], circle: [["width", "Diameter", 0], ["depth", "Profile", null]], corner: [["width", "Arm Length", 0], ["depth", "Profile", null]],
    triangle: [["width", "Length", 0], ["depth", "Profile", null]], pipe: [["width", "Length", 0], ["depth", "Diameter", null]], boom: [["height", "Height", 2], ["width", "Base", null]],
    crowd: [["width", "Width", 0], ["depth", "Depth", 1], ["height", "Height", null]], stairs: [["width", "Width", 0], ["depth", "Run", 1], ["height", "Height", 2]],
    rail: [["width", "Length", 0], ["depth", "Pipe Diameter", null], ["height", "Height", 2]],
    mirror: [["width", "Width", 0], ["height", "Height", 2]], ball: [["width", "Diameter", null]], model: [],
  };
  const measuresOf = (kind) => MEASURES[kind] || [["width", "Width", 0], ["depth", "Depth", 1], ["height", "Height", 2]];    // band gear, furniture: a box of measures
  // Where somebody goes who plays or uses a thing, and what they do there: beside its middle, in its own directions (millimetres), and how they are turned to it.
  const PLACES = { drums: ["drums", 20, 690, 0], piano: ["piano", -1330, 0, 90], keys: ["keys", 0, 440, 0], chair: ["sit", 0, -10, 0], mic: ["speak", 0, 330, 0], lectern: ["speak", 0, 480, 0], musicstand: ["stand", 0, 520, 0], mixdesk: ["keys", 0, -760, 180] };
  // The rig lit in a look, while that is asked for: the lamps with where their fixtures stood when it was worked out.
  let light = null, lightTimer = null;
  const PLAIN = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0];
  let data = null, items = [], byKey = new Map();
  let chosen = new Set();         // keys of what is selected
  let loose = new Set();          // ids of selected fixtures that have no position yet
  let overRing = -1;              // the ring under the pointer: 0, 1, 2 for X, Y, Z
  let hover = -1, drag = null, pointer = null, waiting = null, disposed = false, failed = null;
  let framed = !!kept.view;

  // --------------------------------------------------------------------------- the panel
  const scene = el("canvas", { class: "stage-scene", tabindex: "0", "aria-label": "The stage. Select things in the list beside it, or click them here." });
  const over = el("canvas", { class: "stage-over" });
  const where = el("div", { class: "stage-where" });
  const hint = el("div", { class: "stage-hint" });
  const said = el("div", { class: "stage-said" });
  // The box in the corner. A cube that shows from where the stage is seen: dragged, it turns the view any way; a press on
  // one of its sides, edges or corners looks from there. Under it, what dragging on the stage itself does.
  const cube = el("canvas", { class: "stage-cube", tabindex: "0", role: "group", "aria-label": "View cube: drag it to turn the view, press a side to look from there, or use the arrow keys" });
  const TOOLS = { select: ["pointer", "Select and move things (X)"], slide: ["hand", "Hand: drag the stage to move around (H)"], orbit: ["orbit", "Orbit: drag the stage to turn it, up and down too (O)"] };
  const toolButtons = Object.entries(TOOLS).map(([key, [drawn, title]]) => [key, el("button", { class: "icon-only", title, "aria-label": title, type: "button", onclick: (event) => { takeTool(key === tool ? null : key === "select" ? null : key); if (event.detail) scene.focus({ preventScroll: true }); } }, icon(drawn))]);
  const nav = el("div", { class: "stage-nav", role: "group", "aria-label": "Move the view" }, cube,
    el("div", { class: "stage-tools" }, toolButtons.map(([, button]) => button),
      el("button", { class: "icon-only", title: "Further away", "aria-label": "Further away", type: "button", onclick: () => zoom(drawer.width / 2, drawer.height / 2, 1.25) }, icon("minus")),
      el("button", { class: "icon-only", title: "Closer", "aria-label": "Closer", type: "button", onclick: () => zoom(drawer.width / 2, drawer.height / 2, 0.8) }, icon("plus"))));
  const area = el("div", { class: "stage-area" }, scene, over, where, hint, nav, said);
  const bar = el("div", { class: "toolbar stage-bar" });
  const inspector = el("div", { class: "card stage-inspector" });
  const list = el("div", { class: "card stage-list" });
  const panel = el("div", { class: "stage" }, bar, el("div", { class: "stage-body" }, area, el("div", { class: "stage-side" }, inspector, list)));
  let drawer = null;
  try {
    drawer = new Stage3D(scene);
    if (kept.view) drawer.view = kept.view; else kept.view = drawer.view;
    if (wants) drawer.view.mode = wants;
    drawer.setBox("#screen", [0.12, 0.2, 0.34], [-0.5, -0.03, 0], [1, 0.06, 1]);
    drawer.setBox("#projector", [0.3, 0.3, 0.33], [-0.25, -0.62, -0.14], [0.5, 0.6, 0.28]);
    drawer.setPlain("#focus", [[0.5, 0.5, 0], [0.5, 0.5, 1], [0, 0.5, 0.5], [1, 0.5, 0.5], [0.5, 0, 0.5], [0.5, 1, 0.5]],
      [[1, 3, 5], [1, 5, 2], [1, 2, 4], [1, 4, 3], [0, 5, 3], [0, 2, 5], [0, 4, 2], [0, 3, 4]], [0.95, 0.66, 0.23], [-0.15, -0.15, -0.15], [0.3, 0.3, 0.3]);
    drawer.setBox("#floor", [0.12, 0.12, 0.125], [-80, -80, -0.12], [160, 160, 0.11]);    // for a lit rig's light to fall on
    drawer.onrestored = () => wake();
  } catch (error) { failed = error; }

  let hush = null;    // what was done is said for a while; what went wrong until it is closed or the next thing works
  const say = (text, kind) => {
    clearTimeout(hush);
    said.replaceChildren(...(text ? [notice(text, kind, el("button", { class: "subtle icon-only small", "aria-label": "Close", onclick: () => said.replaceChildren() }, icon("close")))] : []));
    if (text && kind !== "error") hush = setTimeout(() => said.replaceChildren(), kind === "ok" ? 2500 : 9000);
  };
  let asleep = true;
  const wake = () => { if (asleep && !disposed) { asleep = false; requestAnimationFrame(() => { asleep = true; paint(); }); } };

  // --------------------------------------------------------------------------- what the launcher says is there
  const isRigging = (item) => item.kind === "piece" ? RIGGING.includes(item.what) : item.kind === "object" && (item.what === "Truss" || /truss|pipe|tower|traverse|ladder|\bbar\b/i.test(`${item.name} ${item.class}`));
  const nameOf = (item) => item.kind === "object" && (!item.name || item.name === "Geometry") ? (item.class || item.what) : item.name || "Unnamed";
  const outfit = (item) => {    // the parts it is drawn with, from where it is
    if (item.kind === "screen" && item.added && item.screen.curve) {
      const key = `#arc|${item.screen.width}|${item.screen.height}|${item.screen.curve}`;
      if (!drawer.shapes.has(key)) drawer.setArc(key, item.screen.width / 1000, item.screen.height / 1000, item.screen.curve, [0.12, 0.2, 0.34]);
      item.parts = [{ shape: key, matrix: item.m }];
    } else if (item.kind === "screen" && item.added) {
      item.parts = [{ shape: "#screen", matrix: multiply(item.m, [item.screen.width / 1000, 0, 0, 0, 0, 1, 0, 0, 0, 0, item.screen.height / 1000, 0, 0, 0, 0, 1]) }];
    } else if (item.kind === "projector") {
      const t = item.projector.tilt * Math.PI / 180, c = Math.cos(t), s = Math.sin(t);
      item.parts = [{ shape: "#projector", matrix: multiply(item.m, [1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1]) }];
    } else if (item.kind === "focus") item.parts = [{ shape: "#focus", matrix: item.m }];
    else if (light && light.fixtures[item.id] && item.kind === "fixture") {    // its base, and what moves of it as it stands in the look
      item.parts = light.fixtures[item.id].map((key, n) => ({ shape: `lit ${key}`, matrix: n ? multiply(item.m, matrixOf((light.poses[item.id] || [])[n - 1] || PLAIN)) : item.m }));
    } else item.parts = (item.given || []).map((part) => ({ shape: part.shape, matrix: part.at ? multiply(item.m, matrixOf(part.at)) : item.m }));
    item.box = null;
  };
  const place = (item, m) => { item.m = m; outfit(item); };
  // The box it fills in its own coordinates, and on the stage; as far as its shapes have come.
  const ownBox = (item) => {
    const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    const grow = (p) => { for (let k = 0; k < 3; k += 1) { low[k] = Math.min(low[k], p[k]); high[k] = Math.max(high[k], p[k]); } };
    if (item.kind === "screen" && item.added && item.screen.curve) { for (const { x, y } of Stage3D.arc(item.screen.width / 1000, item.screen.curve, 24)) { grow([x, y - 0.03, 0]); grow([x, y + 0.03, item.screen.height / 1000]); } return [low, high]; }
    if (item.kind === "screen" && item.added) { grow([-item.screen.width / 2000, -0.03, 0]); grow([item.screen.width / 2000, 0.03, item.screen.height / 1000]); return [low, high]; }
    for (const part of item.given || []) {
      const shape = drawer.shapes.get(part.shape);
      if (!shape || !shape.count) continue;
      const m = part.at ? matrixOf(part.at) : null;
      for (let corner = 0; corner < 8; corner += 1) {
        const p = [0, 1, 2].map((k) => shape.low[k] + ((corner >> k) & 1) * shape.size[k]);
        grow(m ? through(m, p) : p);
      }
    }
    return low[0] <= high[0] ? [low, high] : [[-0.1, -0.1, -0.1], [0.1, 0.1, 0.1]];
  };
  const boxOf = (item) => {
    if (item.box) return item.box;
    const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    for (const part of item.parts) {
      const shape = drawer.shapes.get(part.shape);
      if (!shape || !shape.count) continue;
      for (let corner = 0; corner < 8; corner += 1) {
        const p = through(part.matrix, [0, 1, 2].map((k) => shape.low[k] + ((corner >> k) & 1) * shape.size[k]));
        for (let k = 0; k < 3; k += 1) { low[k] = Math.min(low[k], p[k]); high[k] = Math.max(high[k], p[k]); }
      }
    }
    if (low[0] > high[0]) { const at = item.m.slice(12, 15); return [add(at, [-0.1, -0.1, -0.1]), add(at, [0.1, 0.1, 0.1])]; }    // no shape yet: asked again
    return (item.box = [low, high]);
  };
  const boxAll = (some) => some.map(boxOf).reduce(([low, high], [l, h]) => [low.map((v, k) => Math.min(v, l[k])), high.map((v, k) => Math.max(v, h[k]))], [[Infinity, Infinity, Infinity], [-Infinity, -Infinity, -Infinity]]);

  const take = (answer) => {
    data = answer;
    items = answer.items.map((entry) => {
      const item = Object.assign({}, entry, { key: `${entry.kind}|${entry.id}`, m: matrixOf(entry.at), given: entry.parts, front: entry.kind === "fixture" || entry.kind === "focus" });
      outfit(item);
      return item;
    });
    byKey = new Map(items.map((item) => [item.key, item]));
    chosen = new Set([...chosen].filter((key) => byKey.has(key)));
    const still = new Set(answer.unplaced.map((entry) => entry.id));
    loose = new Set([...loose].filter((id) => still.has(id)));
    hover = -1;
    dress();
    fetchShapes();
    drawSide();
    wake();
    if (kept.light) relight(150);
  };
  // Looks are worked out by the core from where everything is: again after every change, a moment later.
  const relight = (wait) => {
    clearTimeout(lightTimer);
    if (!kept.light) { light = null; if (drawer) drawer.setLook(null); for (const item of items) { item.glow = null; outfit(item); } dress(); wake(); return; }
    lightTimer = setTimeout(async () => {
      try {
        if (kept.light === "build" && !building) kept.light = null;    // a look that was being built is gone with the page
        if (!kept.light) return relight(0);
        const answer = kept.light === "build" ? (await api("/api/stage/program", { json: { name, levels: building.levels } })).light : await api(`/api/stage/light?name=${encodeURIComponent(name)}&look=${kept.light}`);
        if (disposed || !kept.light) return;
        shineOn(answer);
      } catch (error) { kept.light = null; light = null; drawer.setLook(null); say(error.message, "error"); drawBar(); }
    }, wait);
  };
  const shineOn = (answer) => {
        for (const [key, shape] of Object.entries(answer.shapes)) if (!drawer.shapes.has(`lit ${key}`) || !light) drawer.setShape(`lit ${key}`, shape);
        for (const lamp of answer.lamps) { const item = byKey.get(`fixture|${lamp.of}`); lamp.item = item; lamp.stood = item && item.m; }
        light = answer;
        light.exposure = Stage3D.exposureOf(answer.lamps);
        for (const item of items) { item.glow = item.kind === "fixture" ? (answer.glow[item.id] || [0, 0, 0]).map((part) => Math.pow(Math.min(1, part), 0.45)) : null; outfit(item); }
        dress(); wake();
  };

  // A look built here, without a console: the levels so far, and what was last asked of each fixture, for the controls.
  let building = null, asking = false, wishes = [], aiming = false, aimedAt = null;
  const buildLook = async (start) => {
    try {
      const answer = await api("/api/stage/program", { json: { name, start } });
      building = { levels: answer.levels, asked: {}, changed: false, scene: /^scene-/.test(start) ? start : null };
      kept.light = "build";
      shineOn(answer.light);
      drawBar(); drawInspector();
    } catch (error) { say(error.message, "error"); }
  };
  const lamps = () => picked().filter((item) => item.kind === "fixture");
  const ask = (wish, clear) => {
    const ids = lamps().map((item) => item.id), key = ids.join();
    if (!building || !ids.length) return;
    for (const id of ids) building.asked[id] = clear ? {} : Object.assign({}, building.asked[id], wish);
    const last = wishes[wishes.length - 1];
    if (last && last.key === key && !clear && !last.clear) Object.assign(last.wish, wish); else wishes.push(clear ? { key, ids, clear: true, wish: {} } : { key, ids, wish: Object.assign({}, wish) });
    grant();
  };
  // Where heads point as a row, each its own way: u runs from -1 at the audience's left end of the selection to 1 at its right.
  const POSITIONS = [["Straight", "Down from where they hang, or up from the floor", (x, y, z) => [x, y, z > 2.5 ? 0 : z + 12]], ["Centre Stage", "All to the middle of the stage", () => [0, 0, 1.2]],
    ["Fan Out", "Spread apart, toward the front of the stage", (x, y, z, u) => [x + u * 6, y - 3, z > 2.5 ? 0 : z + 7]], ["Cross", "Through each other", (x, y, z, u) => [x - u * 9, y - 3, z > 2.5 ? 0 : z + 7]],
    ["Audience", "Level, into the house", (x, y) => [x, y - 18, 2]], ["Air Fan", "Spread over the heads of the audience", (x, y, z, u) => [x + u * 10, y - 14, Math.max(z, 3) + 2.5]]];
  const point = (way) => {
    const heads = lamps(), across = heads.map((item) => item.at[9] / 1000), low = Math.min(...across), high = Math.max(...across);
    if (!building || !heads.length) return;
    aimedAt = null;
    heads.forEach((item, n) => {
      const [x, y, z] = item.at.slice(9, 12).map((part) => part / 1000), wish = { aim: way(x, y, z, high - low > 0.05 ? (across[n] - low) / (high - low) * 2 - 1 : 0).map(mm) };
      if ((building.asked[item.id] || {}).dimmer === undefined) wish.dimmer = 1;
      building.asked[item.id] = Object.assign({}, building.asked[item.id], wish);
      wishes.push({ key: `one|${item.id}`, ids: [item.id], wish });
    });
    grant();
    drawInspector();
  };
  const CANNOT = { dimmer: "a dimmer", color: "colour", zoom: "zoom", aim: "pan and tilt", pan: "pan", tilt: "tilt", gobo: "that gobo", goboturn: "gobo rotation", prism: "a prism", frost: "frost", iris: "an iris" };
  const grant = async () => {    // one request at a time; what is asked meanwhile goes together in the next
    if (asking || !wishes.length || !building) return;
    asking = true;
    const asked = wishes.splice(0).map(({ ids, clear, wish }) => ({ ids, clear, wish })), mine = building;
    try {
      const answer = await api("/api/stage/program", { json: { name, levels: mine.levels, asked, bare: !!light } });
      if (building === mine) {
        mine.levels = answer.levels; mine.changed = true;
        shineOn(answer.light);
        const no = Object.entries(answer.cannot).map(([what, count]) => what === "patch" ? `${plural(count, "fixture")} ${count === 1 ? "has" : "have"} no DMX address` : what === "type" ? `${plural(count, "fixture")} ${count === 1 ? "has" : "have"} no fixture type` : `${plural(count, "fixture")} ${count === 1 ? "has" : "have"} no ${(CANNOT[what] || what).replace(/^an? /, "")}`);
        if (no.length) say(`${no.join("; ")}.`, "info");
      }
    } catch (error) { say(error.message, "error"); }
    asking = false;
    grant();
  };
  const aimMode = (on) => { if (on) takeTool(null); aiming = on && !!building; aimedAt = null; scene.style.cursor = aiming ? "crosshair" : "default"; drawInspector(); wake(); };
  const aimFrom = (x, y) => {    // what is under the pointer: the top of what stands there, or the floor
    const index = drawer.pick(x, y), item = index >= 0 && index < shown.length && shown[index].kind !== "fixture" ? shown[index] : null;
    let point = null;
    if (drawer.view.mode === "front" || drawer.view.mode === "side") {
      const { right, up } = drawer.axes(), a = (x / drawer.width - 0.5) * drawer.view.span * drawer.width / drawer.height, b = (0.5 - y / drawer.height) * drawer.view.span, deep = item ? middleOf(item) : [0, 0, 0];
      point = drawer.view.centre.map((part, k) => right[k] || up[k] ? part + right[k] * a + up[k] * b : deep[k]);
    } else {
      const [low, high] = item ? boxOf(item) : [[0, 0, 0], [0, 0, 0]], upright = item && item.kind === "piece" && item.what === "person";
      point = drawer.meet(x, y, [0, 0, item && !upright ? high[2] : 0], [0, 0, 1]);
      if (upright) { const middle = middleOf(item); point = [middle[0], middle[1], low[2] + (high[2] - low[2]) * 0.8]; }    // a performer: chest and head
      else if (item && item.kind === "screen") point = middleOf(item);
    }
    if (!point || Math.hypot(...point) > 400) return;
    aimedAt = point;
    ask({ aim: point.map(mm) });
    wake();
  };
  const saveLook = () => dialog("Save Look", (close) => {
    const told = el("div"), scene = building.scene && data.scenes.find((one) => one.id === building.scene);
    const named = el("input", { type: "text", class: "wide", "aria-label": "Scene name", placeholder: "Opening, Verse Blue, Finale…", autocomplete: "off", autofocus: true });
    const save = el("button", { class: "primary" }, "Save as New Scene"), over = scene ? el("button", {}, `Replace ${scene.name}`) : null;
    const done = async (answer) => { close(); building.changed = false; const made = answer.scenes[answer.scenes.length - 1]; if (!building.scene) building.scene = made && made.id; await refresh(); refreshShowTop(name); drawBar(); say("Saved. The scene is on the Cues tab, for cues, and in the client presentation.", "ok"); };
    save.addEventListener("click", busy(save, async () => done(await api("/api/scene/add", { json: { name, scene: Object.assign({ kind: "levels", levels: building.levels }, named.value.trim() ? { name: named.value.trim() } : {}) } })), told));
    if (over) over.addEventListener("click", busy(over, async () => done(await api("/api/scene/set", { json: { name, id: scene.id, changes: { kind: "levels", levels: building.levels } } })), told));
    named.addEventListener("keydown", (event) => { if (event.key === "Enter") save.click(); });
    return [[labelled("Name", named), told], [el("button", { onclick: close }, "Cancel"), over, save].filter(Boolean)];
  });
  const endLook = () => {
    const end = () => { building = null; wishes = []; kept.light = null; aimMode(false); relight(0); drawBar(); drawInspector(); };
    if (!building || !building.changed) return end();
    dialog("Discard This Look?", (close) => [el("p", {}, "It has not been saved as a scene."), [el("button", { onclick: close }, "Keep Building"), el("button", { class: "danger", onclick: () => { close(); end(); } }, "Discard Look")]]);
  };
  const shine = () => {    // the lamps where their fixtures are now, also while they are dragged
    if (!light) return;
    const lamps = [];
    for (const lamp of light.lamps) {
      if (!lamp.item || (lamp.item.hidden && !kept.showHidden)) continue;
      const now = byKey.get(`fixture|${lamp.of}`), was = lamp.stood;
      if (!now) continue;
      if (now.m === was) { lamps.push(lamp); continue; }
      const back = (v) => [0, 1, 2].map((k) => dot(v, column(was, k)));    // a fixture is never scaled: its axes turned back are its inverse
      lamps.push(Object.assign({}, lamp, { at: through(now.m, back(sub(lamp.at, was.slice(12, 15)))), way: along(now.m, back(lamp.way)) }));
    }
    drawer.setLook({ lamps, exposure: light.exposure, haze: drawer.flat() ? 0.012 : 0.019, ambient: 0.16, bright: 1.1, most: 1 });
  };
  // What is drawn: everything but what is hidden (unless asked for), in the colours of how it stands.
  let shown = [], beneath = false;    // beneath: seen from under the floor, which is then left out of a lit rig
  const dress = () => {
    if (!drawer) return;
    shown = items.filter((item) => !item.hidden || kept.showHidden);
    tint();
    drawer.setItems(light && !beneath ? [...shown, { parts: [{ shape: "#floor", matrix: matrixOf(PLAIN) }] }] : shown);    // the floor last: what is picked of it is nothing
  };
  const tint = () => {
    shown.forEach((item, index) => {
      const on = chosen.has(item.key);
      item.faint = !!item.hidden;
      item.tint = on ? [...AMBER, 0.62] : index === hover ? [1, 1, 1, 0.3] : item.kind === "screen" && !item.added ? [0.12, 0.2, 0.34, 0.55]
        : (item.kind === "object" || item.kind === "piece") ? [0.1, 0.11, 0.13, isRigging(item) ? 0.25 : 0.6] : item.kind === "fixture" ? [0.72, 0.76, 0.84, 0.34] : [0, 0, 0, 0];    // scenery steps back behind the rig, black housings come forward
    });
    if (drawer) drawer.touch();
  };
  const asked = new Set();
  const fetchShapes = async () => {
    if (!drawer) return;
    const keys = [...new Set(items.flatMap((item) => (item.given || []).map((part) => part.shape)))].filter((key) => !drawer.shapes.has(key) && !asked.has(key));
    if (!keys.length) { if (!framed && items.length) frameAll(); return; }
    for (const key of keys) asked.add(key);
    try {
      const answer = await api("/api/stage/shapes", { json: { name, keys } });
      if (disposed) return;
      for (const key of keys) drawer.setShape(key, answer.shapes[key] || { low: [0, 0, 0], size: [0, 0, 0], wide: 16, points: "", colours: "", triangles: "" });
      for (const item of items) item.box = null;
      dress();
      if (!framed) frameAll();
      drawInspector();
    } catch (error) { say(error.message, "error"); }
    for (const key of keys) asked.delete(key);
    wake();
  };
  const refresh = async () => {
    try { const answer = await api(`/api/stage?name=${encodeURIComponent(name)}`); if (disposed) return; if (drag) waiting = answer; else take(answer); if (!panel.dataset.ready) { panel.dataset.ready = "1"; drawBar(); } }
    catch (error) { say(error.message, "error"); }
  };

  // --------------------------------------------------------------------------- changing things
  // One after another, in the order they were made; what is on the window is moved at once, and put right
  // by what the launcher answers.
  let queue = Promise.resolve();
  const change = (path, body, done) => {
    queue = queue.then(async () => {
      try {
        const answer = await api(path, { json: { name, ...body } });
        if (disposed) return;
        if (said.querySelector(".error")) say("");
        if (done) await done(answer);
        if (path.startsWith("/api/stage/")) { if (drag) waiting = answer; else take(answer); } else await refresh();
      } catch (error) { say(error.message, "error"); await refresh(); }
      refreshShowTop(name);
    });
    return queue;
  };
  const refs = (some) => some.map((item) => ({ kind: item.kind, id: item.id }));
  const picked = () => items.filter((item) => chosen.has(item.key));
  const movable = (item) => !item.fixed;
  // What moves with a selection: the fixtures that hang on truss that is moved, unless that is switched off.
  const withHung = (some) => {
    if (!kept.carry) return some;
    const out = new Set(some);
    for (const truss of some.filter(isRigging)) {    // in the truss's own directions, however it is turned or tipped
      const [low, high] = ownBox(truss), sizes = [0, 1, 2].map((k) => long(column(truss.m, k)) || 1), start = truss.m.slice(12, 15);
      for (const item of items) {
        if (item.kind !== "fixture" || out.has(item)) continue;
        const away = sub(item.m.slice(12, 15), start), at = [0, 1, 2].map((k) => dot(away, column(truss.m, k)) / (sizes[k] * sizes[k]));
        if ([0, 1, 2].every((k) => at[k] > low[k] - (k === 2 ? 0.5 : 0.3) / sizes[k] && at[k] < high[k] + 0.3 / sizes[k])) out.add(item);
      }
    }
    return [...out];
  };
  const mm = (value) => Math.round(value * 1e6) / 1000;    // metres to millimetres, to the micrometre
  const shift = (some, by, turn = 0, about = [0, 0], axis = UPWARD) => {
    const moving = withHung(some.filter(movable));
    if (!moving.length) { say("The MVR gives these no identity of their own, so they cannot be moved here.", "error"); return Promise.resolve(); }
    for (const item of moving) place(item, spun(item.m, turn, about, by, axis));
    drawer.touch(); dress(); wake();
    return change("/api/stage/move", { moves: [{ items: refs(moving), by: by.map(mm), turn: Math.round(turn * 1000) / 1000, about: about.map(mm), axis }] });
  };
  const remove = () => { const some = picked(); if (some.length) change("/api/stage/remove", { items: refs(some) }); };
  const copyable = (item) => item.kind !== "object" && item.kind !== "focus" && (item.kind !== "screen" || (item.added && !item.screen.replaces.length));
  const duplicate = (mirror) => {
    const some = picked();
    if (!some.length) return;
    if (!some.every(copyable)) { say("Scenery from the MVR, focus points and screens in the place of fixtures cannot be duplicated.", "error"); return; }
    const [low, high] = boxAll(some);
    const by = drawer.view.mode === "side" ? [0, Math.max(0.5, high[1] - low[1]), 0] : [Math.max(0.5, high[0] - low[0]), 0, 0];
    change("/api/stage/copy", mirror === true ? { items: refs(some), mirror: true } : { items: refs(some), by: by.map(mm) }, (answer) => {
      chosen = new Set(answer.copied.map((one) => `${one.kind}|${one.id}`));
      const fixtures = answer.copied.filter((one) => one.kind === "fixture").length;
      if (fixtures) setTimeout(() => say(`${plural(fixtures, "fixture")} duplicated without a DMX address: patch ${fixtures === 1 ? "it" : "them"} on the Patch tab.`, "info"), 0);
    });
  };
  const screenOver = (some) => change("/api/screen/wall", { fixtures: some.map((item) => item.id) }, (answer) => { chosen = new Set([`screen|${answer.added}`]); setTimeout(() => say("Choose what the wall shows under Shows. Until then its fixtures show their DMX.", "info"), 0); });
  const step = (which) => { queue = queue.then(async () => { try { const answer = await api(`/api/${which}`, { json: { name } }); say(`${which === "undo" ? "Undone" : "Redone"}: ${answer.done}.`, "ok"); await refresh(); } catch (error) { say(error.message, "error"); } refreshShowTop(name); }); };
  let nudged = null;    // arrow keys: many small steps, told once they stop
  const nudge = (by) => {
    const some = picked().filter(movable);
    if (!some.length) return;
    if (nudged) clearTimeout(nudged.timer);
    else nudged = { by: [0, 0, 0], moving: withHung(some) };
    nudged.by = add(nudged.by, by);
    for (const item of nudged.moving) place(item, spun(item.m, 0, [0, 0], by));
    dress(); drawInspector(); wake();
    nudged.timer = setTimeout(() => { const { by: total, moving } = nudged; nudged = null; change("/api/stage/move", { moves: [{ items: refs(moving), by: total.map(mm) }] }); }, 450);
  };
  // Each to its own place: lined up, or spread evenly.
  const arrange = (moves) => change("/api/stage/move", { moves: moves.filter((move) => long(move.by) > 1e-6).map((move) => ({ items: refs(withHung([move.item])), by: move.by.map(mm) })) });
  const middleOf = (item) => { if (item.kind === "fixture") return item.m.slice(12, 15); const [low, high] = boxOf(item); return times(add(low, high), 0.5); };
  const lineUp = (axis) => {
    const some = picked().filter(movable), first = some.length ? middleOf(some[0])[axis] : 0;
    arrange(some.map((item) => ({ item, by: [0, 1, 2].map((k) => k === axis ? first - middleOf(item)[axis] : 0) })));
  };
  // Evenly spaced between the two outermost: along one axis of the stage, or (null) on the straight line from one to the other.
  const spread = (axis) => {
    const some = picked().filter(movable), places = some.map(middleOf);
    if (some.length < 3) return;
    const along = axis ?? [0, 1, 2].map((k) => Math.max(...places.map((p) => p[k])) - Math.min(...places.map((p) => p[k]))).reduce((best, size, k, sizes) => size > sizes[best] + 1e-6 ? k : best, 0);
    some.sort((a, b) => middleOf(a)[along] - middleOf(b)[along]);
    const from = middleOf(some[0]), to = middleOf(some[some.length - 1]);
    arrange(some.map((item, n) => ({ item, by: [0, 1, 2].map((k) => axis === null || k === axis ? from[k] + (to[k] - from[k]) * n / (some.length - 1) - middleOf(item)[k] : 0) })));
  };

  // --------------------------------------------------------------------------- looking
  const frameAll = () => { const seen = shown.filter((item) => !(item.kind === "piece" && item.what === "crowd")); if (!seen.length || !drawer) return; drawer.resize(); framed = true; drawer.frame(...boxAll(seen)); drawer.view.span = Math.max(drawer.view.span, 12); wake(); };    // never closer than a small stage: the first deck of a new show is not the whole window
  const frameChosen = () => { swinging = anchor = null; const some = picked(); if (some.length) { drawer.frame(...boxAll(some)); drawer.view.span = Math.max(drawer.view.span * 1.6, 3); wake(); } else frameAll(); };
  // The visualizer's camera sees 90 degrees across a 16:9 picture, this one less: a view is stored from nearer, or
  // seen here from farther, so that both show the same.
  const WIDE = 9 / 16;
  const goTo = (view) => {
    swinging = anchor = null;
    const all = items.filter((item) => item.parts), out = view.way.map((part) => -part), [low, high] = all.length ? boxAll(all) : [[0, 0, 0], [0, 0, 3]];
    const deep = Math.max(2, Math.min(200, view.way.reduce((sum, part, k) => sum + part * ((low[k] + high[k]) / 2 - view.eye[k]), 0)));
    Object.assign(drawer.view, { mode: "orbit", centre: view.eye.map((part, k) => part + view.way[k] * deep), span: 2 * deep * WIDE,
      pitch: Math.asin(Math.max(-1, Math.min(1, out[2]))) * 180 / Math.PI, yaw: Math.atan2(out[0], -out[1]) * 180 / Math.PI });
    drawBar(); wake();
  };
  const storeView = () => dialog("Store This View", (close) => {
    const said = el("div", { class: "grow" }), free = [1, 2, 3, 4, 5, 6, 7, 8, 9].find((number) => !data.views.includes(number)) || 9;
    const pick = el("select", { "aria-label": "View number", autofocus: true }, [1, 2, 3, 4, 5, 6, 7, 8, 9].map((number) =>
      el("option", { value: String(number), selected: number === free }, data.views.includes(number) ? `View ${number} (replace)` : `View ${number}`)));
    const store = el("button", { class: "primary" }, "Store View");
    store.addEventListener("click", busy(store, async () => {
      const { out } = drawer.axes(), away = drawer.view.span / 2 / WIDE;
      Object.assign(data, await api("/api/stage/view", { json: { name, number: Number(pick.value), eye: drawer.view.centre.map((part, k) => part + out[k] * away), way: out.map((part) => -part) } }));
      close(); drawBar(); drawInspector(); say(`View ${pick.value} stored.`, "ok");
    }, said));
    return [[el("label", { class: "field" }, el("span", {}, "Store As"), pick),
      el("p", { class: "help" }, "Views are the numbers 1 to 9 in the visualizer. A video, the timeline and the client presentation move between them, and a screen can show what a camera standing at one sees.")],
      [said, el("button", { onclick: close }, "Cancel"), store]];
  });
  const look = (mode) => { drawer.view.mode = mode; drawBar(); frameChosen(); };
  // The place on stage that a pixel of the 3D view shows: on the thing seen there, else on the floor, else as far off as the
  // view's middle. Nothing much farther than that middle counts, or the view would race along with the horizon.
  const placeAt = (x, y, most = 4) => {
    const { out } = drawer.axes(), eye = drawer.eye(), middle = drawer.view.centre, away = dot(sub(eye, middle), out);
    const near = (place) => place && dot(sub(eye, place), out) < away * most && dot(sub(eye, place), out) > away * 0.02;
    const thing = drawer.surface(x, y);
    if (near(thing)) return thing;
    const floor = eye[2] > 0 ? drawer.meet(x, y, [0, 0, 0], UPWARD) : null;
    return near(floor) ? floor : drawer.meet(x, y, middle, out) || middle;
  };
  let anchor = null;    // the place being zoomed in on, for as long as the wheel turns
  const zoom = (x, y, factor) => {    // about the pointer: what is under it stays there
    const { right, up } = drawer.axes(), view = drawer.view;
    const span = Math.max(0.3, Math.min(600, view.span * factor)), real = span / view.span;
    swinging = null;
    if (drawer.flat()) {
      const a = (x / drawer.width - 0.5) * view.span * drawer.width / drawer.height, b = (0.5 - y / drawer.height) * view.span;
      view.centre = view.centre.map((part, k) => part + right[k] * a * (1 - real) + up[k] * b * (1 - real));
    } else {
      const now = performance.now();
      if (!anchor || anchor.x !== x || anchor.y !== y || now - anchor.when > 400) anchor = { x, y, at: placeAt(x, y) };
      anchor.when = now;
      view.centre = view.centre.map((part, k) => anchor.at[k] + (part - anchor.at[k]) * real);
    }
    view.span = span;
    wake();
  };
  // Turned about a place that stays where it is in the window: 90 looks straight down, -90 straight up.
  const turnView = (yaw, pitch, about) => {
    const view = drawer.view, was = drawer.axes(), off = sub(view.centre, about), parts = [dot(off, was.right), dot(off, was.up), dot(off, was.out)];
    view.yaw = ((yaw + 180) % 360 + 360) % 360 - 180;
    view.pitch = Math.max(-90, Math.min(90, pitch));
    const now = drawer.axes();
    view.centre = [0, 1, 2].map((k) => about[k] + now.right[k] * parts[0] + now.up[k] * parts[1] + now.out[k] * parts[2]);
    anchor = null;
    wake();
  };
  // What the view is turned about: what is selected, where it is in sight; else what is seen in the window's middle.
  const turnAbout = () => {
    const middle = drawer.view.centre, { out } = drawer.axes(), eye = drawer.eye(), away = dot(sub(eye, middle), out);
    const thing = drawer.surface(drawer.width / 2, drawer.height / 2), held = pivot(), spotted = held && drawer.project(held);
    if (spotted && spotted[0] > 0 && spotted[1] > 0 && spotted[0] < drawer.width && spotted[1] < drawer.height) return held;
    const far = thing ? dot(sub(eye, thing), out) / away : 0;
    return far > 0.3 && far < 1.3 ? thing : middle;
  };
  // A flat view turned becomes the 3D one, from the side it was seen from.
  const FROM = { plan: [0, 90], front: [0, 0], side: [90, 0] };
  const intoDepth = () => { const view = drawer.view; if (!drawer.flat()) return; [view.yaw, view.pitch] = FROM[view.mode]; view.mode = "orbit"; drawBar(); };
  let swinging = null;    // on the way to where a press on the cube looks from
  const swingTo = (yaw, pitch) => {
    intoDepth();
    const view = drawer.view, about = turnAbout(), from = [view.yaw, view.pitch], round = ((yaw - view.yaw + 540) % 360 + 360) % 360 - 180;
    const long = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 280, start = performance.now();
    const step = (now) => {
      if (swinging !== step || disposed) return;
      const share = long ? Math.max(0, Math.min(1, (now - start) / long)) : 1, eased = share * share * (3 - 2 * share);
      turnView(from[0] + round * eased, from[1] + (pitch - from[1]) * eased, about);
      if (share < 1) requestAnimationFrame(step); else swinging = null;
    };
    swinging = step;
    requestAnimationFrame(step);
  };
  const slide = (dx, dy, scale) => { const { right, up } = drawer.axes(); drawer.view.centre = drawer.view.centre.map((part, k) => part - right[k] * dx * scale + up[k] * dy * scale); anchor = null; wake(); };
  // How much stage a pixel is, where the pointer takes hold: so what it took hold of stays under it.
  const grain = (x, y) => drawer.flat() ? drawer.scale() : 2 * Math.tan(drawer.lens / 2) * dot(sub(drawer.eye(), placeAt(x, y)), drawer.axes().out) / drawer.height;

  // What dragging with the left button does: null selects and moves things, "slide" is the hand, "orbit" turns the view.
  let tool = null;
  const pointerShape = (other) => { scene.style.cursor = drag && (drag.what === "slide" || drag.what === "orbit") ? "grabbing" : spaced || tool ? "grab" : walking || measuring || (aiming && lamps().length) ? "crosshair" : other || "default"; };
  const takeTool = (wanted) => {
    tool = wanted;
    for (const [key, button] of toolButtons) { const on = key === (tool || "select"); button.classList.toggle("on", on); button.setAttribute("aria-pressed", String(on)); }
    if (tool && hover >= 0) { hover = -1; tint(); }
    overRing = -1;
    pointerShape(); wake();
  };

  // The cube: each side's name, the way it looks out, and the ways its writing runs and stands.
  const SIDES = [[["FRONT"], [0, -1, 0], [1, 0, 0], [0, 0, 1]], [["BACK"], [0, 1, 0], [-1, 0, 0], [0, 0, 1]], [["STAGE", "LEFT"], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
    [["STAGE", "RIGHT"], [-1, 0, 0], [0, -1, 0], [0, 0, 1]], [["TOP"], [0, 0, 1], [1, 0, 0], [0, 1, 0]], [["BELOW"], [0, 0, -1], [1, 0, 0], [0, -1, 0]]];
  const CUBE = { wide: 124, high: 112, half: 33, rim: 0.56 };    // pixels; rim: where an edge or a corner begins, as a share of a side's half
  let overCube = null;    // the way from the middle to the side, edge or corner under the pointer
  const cubeAt = (x, y) => {
    const { right, up, out } = drawer.axes(), sx = (x - CUBE.wide / 2) / CUBE.half, sy = (CUBE.high / 2 - y) / CUBE.half;
    for (const [, way, a, b] of SIDES) {
      if (dot(way, out) < 0.02) continue;
      const ax = dot(a, right), ay = dot(a, up), bx = dot(b, right), by = dot(b, up), px = sx - dot(way, right), py = sy - dot(way, up), whole = ax * by - ay * bx;
      const u = (px * by - py * bx) / whole, v = (ax * py - ay * px) / whole;
      if (Math.abs(u) <= 1 && Math.abs(v) <= 1) { const [i, j] = [u, v].map((part) => Math.abs(part) > CUBE.rim ? Math.sign(part) : 0); return way.map((part, k) => part + a[k] * i + b[k] * j); }
    }
    return null;
  };
  const drawCube = () => {
    const scale = Math.min(window.devicePixelRatio || 1, 2), { right, up, out } = drawer.axes(), { wide, high, half, rim } = CUBE;
    if (cube.width !== wide * scale) { cube.width = wide * scale; cube.height = high * scale; }
    const pen = cube.getContext("2d"), spot = (p) => [wide / 2 + dot(p, right) * half, high / 2 - dot(p, up) * half];
    pen.setTransform(scale, 0, 0, scale, 0, 0);
    pen.clearRect(0, 0, wide, high);
    pen.lineJoin = "round"; pen.textAlign = "center"; pen.textBaseline = "middle";
    for (const [name, way, a, b] of SIDES) {
      const facing = dot(way, out);
      if (facing < 0.02) continue;
      const patch = (u0, v0, u1, v1) => { pen.beginPath(); [[u0, v0], [u1, v0], [u1, v1], [u0, v1]].forEach(([u, v], n) => pen[n ? "lineTo" : "moveTo"](...spot(way.map((part, k) => part + a[k] * u + b[k] * v)))); pen.closePath(); };
      const light = Math.round(46 + 34 * facing + (way[2] > 0 ? 12 : 0));
      patch(-1, -1, 1, 1);
      pen.fillStyle = `rgb(${light},${light + 4},${light + 13})`; pen.fill();
      if (overCube) {    // what a press would look from, on every side it reaches round to
        const i = dot(overCube, a), j = dot(overCube, b), ends = (n) => n ? [n * rim, n] : [-rim, rim];
        if (dot(overCube, way) > 0.5) { const [u, v] = [ends(i), ends(j)]; patch(u[0], v[0], u[1], v[1]); pen.fillStyle = "rgba(242,169,59,0.85)"; pen.fill(); }
      }
      patch(-1, -1, 1, 1);
      pen.strokeStyle = "rgba(233,235,239,0.45)"; pen.lineWidth = 1; pen.stroke();
      if (facing < 0.2) continue;    // too much from the side to be read
      const at = spot(way);
      pen.save();
      pen.transform(dot(a, right), -dot(a, up), -dot(b, right), dot(b, up), at[0], at[1]);
      pen.font = `700 ${name.length > 1 ? 13 : 16}px -apple-system, 'Segoe UI', sans-serif`;
      pen.fillStyle = overCube && overCube.every((part, k) => part === way[k]) ? "#1b1405" : `rgba(233,235,239,${Math.min(1, 0.35 + facing)})`;
      name.forEach((word, n) => pen.fillText(word, 0, (n - (name.length - 1) / 2) * 15));
      pen.restore();
    }
  };
  const cubeSpot = (event) => { const box = cube.getBoundingClientRect(); return cubeAt(event.clientX - box.left, event.clientY - box.top); };
  let cubeDrag = null;
  cube.addEventListener("mousedown", (event) => event.preventDefault());    // the keys stay with the stage
  cube.addEventListener("contextmenu", (event) => event.preventDefault());
  cube.addEventListener("pointerdown", (event) => { if (!data || cubeDrag) return; swinging = null; cube.setPointerCapture(event.pointerId); cubeDrag = { x: event.clientX, y: event.clientY, on: cubeSpot(event), about: null }; });
  cube.addEventListener("pointermove", (event) => {
    if (!data) return;
    if (!cubeDrag) {
      overCube = cubeSpot(event);
      cube.title = overCube ? `Look from ${[overCube[1] < 0 ? "the house" : overCube[1] > 0 ? "upstage" : "", overCube[0] > 0 ? "stage left" : overCube[0] < 0 ? "stage right" : "", overCube[2] > 0 ? "above" : overCube[2] < 0 ? "below" : ""].filter(Boolean).join(", ")}. Drag to turn the view any way.` : "Drag to turn the view any way";
      wake();
      return;
    }
    const dx = event.clientX - cubeDrag.x, dy = event.clientY - cubeDrag.y;
    if (!cubeDrag.about) { if (Math.hypot(dx, dy) < 3) return; intoDepth(); cubeDrag.about = turnAbout(); overCube = null; cube.classList.add("held"); }
    turnView(drawer.view.yaw - dx * 0.8, drawer.view.pitch + dy * 0.8, cubeDrag.about);
    cubeDrag.x = event.clientX; cubeDrag.y = event.clientY;
  });
  for (const kind of ["pointerup", "pointercancel"]) cube.addEventListener(kind, () => {
    const was = cubeDrag;
    cubeDrag = null; cube.classList.remove("held");
    if (!was || was.about || !was.on || kind === "pointercancel") return;
    const [x, y, z] = was.on, pitch = Math.atan2(z, Math.hypot(x, y)) * 180 / Math.PI;
    if (drawer.flat() && FROM[drawer.view.mode][1] === pitch && (pitch === 90 || FROM[drawer.view.mode][0] === Math.atan2(x, -y) * 180 / Math.PI)) return;    // the side it is seen from already
    swingTo(x || y ? Math.atan2(x, -y) * 180 / Math.PI : 0, pitch);
  });
  cube.addEventListener("pointerleave", () => { if (overCube) { overCube = null; wake(); } });
  cube.addEventListener("keydown", (event) => {
    const by = { ArrowLeft: [15, 0], ArrowRight: [-15, 0], ArrowUp: [0, -15], ArrowDown: [0, 15] }[event.key];
    if (!by || !data) return;
    event.preventDefault(); event.stopPropagation();
    swinging = null;
    intoDepth();
    turnView(drawer.view.yaw + by[0], drawer.view.pitch + by[1], turnAbout());
  });
  nav.addEventListener("wheel", (event) => { event.preventDefault(); if (data) zoom(drawer.width / 2, drawer.height / 2, turned(event)); }, { passive: false });
  const turned = (event) => Math.exp((event.ctrlKey ? 6 : 1) * (event.deltaMode ? event.deltaY * 18 : event.deltaY) * 0.0016);    // how much a wheel's turn zooms

  // The things to take hold of round a selection: arrows along the stage's axes, a ring to rotate by, and
  // squares on the sides of one thing that has a size.
  const pivot = () => { const some = picked(); if (!some.length) return null; if (some.length === 1 && some[0].kind === "fixture") return some[0].m.slice(12, 15); const [low, high] = boxAll(some); return times(add(low, high), 0.5); };
  const measures = (item) => {    // the sizes of one thing that can be drawn out: [{key, axis, value (m), sides, symmetric}]
    if (item.fixed) return [];
    if (item.kind === "piece") return measuresOf(item.what).filter(([, , axis]) => axis !== null).map(([key, label, axis]) => ({ key, label, axis, value: item.piece[key] / 1000,
      sides: axis === 2 || item.what === "corner" ? [1] : [-1, 1], symmetric: item.what === "circle", still: axis === 2 || item.what === "corner" }));
    if (item.kind === "screen" && item.added && !item.screen.replaces.length) return [{ key: "width", label: "Width", axis: 0, value: item.screen.width / 1000, sides: [-1, 1] }, { key: "height", label: "Height", axis: 2, value: item.screen.height / 1000, sides: [1], still: true }];
    if (item.kind === "object" || (item.kind === "screen" && !item.added)) {
      const [low, high] = ownBox(item);
      return [0, 1, 2].map((axis) => ({ key: `scale${"xyz"[axis]}`, label: ["Width", "Depth", "Height"][axis], axis, own: high[axis] - low[axis], value: (high[axis] - low[axis]) * long(column(item.m, axis)), sides: [-1, 1] })).filter((one) => one.own > 0.001);
    }
    return [];
  };
  // The lines a selection is rotated about. Several things: the stage's own. One thing: the three its angles are about,
  // so that each ring changes one of the numbers in the inspector.
  const turnAxes = (some) => {
    if (some.length !== 1) return [[1, 0, 0], [0, 1, 0], UPWARD];
    const item = some[0], own = column(item.m, 0), size = long(own) || 1, z = angles(item.m)[2] * Math.PI / 180;
    if (item.kind === "projector") { const x = item.projector.tilt * Math.PI / 180; return [times(own, 1 / size), [-Math.sin(z) * Math.cos(x), Math.cos(z) * Math.cos(x), Math.sin(x)], UPWARD]; }    // up and down, about its beam, and round
    return [times(own, 1 / size), [-Math.sin(z), Math.cos(z), 0], UPWARD];
  };
  const RINGS = ["#f2675c", "#45c486", "#6aa5ff"];
  const handles = () => {
    const some = picked(), none = { squares: [], arrows: [], rings: [] };
    if (!drawer || !some.length || tool || (drag && drag.what !== "size" && drag.what !== "turn")) return none;    // with the hand in use there is nothing to take hold of
    if (drag && drag.what === "turn") return { ...none, rings: drag.rings };
    const { out } = drawer.axes(), squares = [], arrows = [];
    if (some.length === 1) {
      const item = some[0], [low, high] = ownBox(item), middle = times(add(low, high), 0.5);
      for (const measure of measures(item)) {
        const axis = column(item.m, measure.axis), size = long(axis) || 1, way = times(axis, 1 / size);
        if (Math.abs(dot(way, out)) > 0.86) continue;    // it runs toward the eye: nothing to see of it from here
        if (measure.sides.length > 1 && measure.value / drawer.scale() < 30) continue;    // too thin to have a square on either side
        for (const side of measure.sides) {
          const at = middle.slice();
          at[measure.axis] = side > 0 ? high[measure.axis] : low[measure.axis];
          const spot = drawer.project(through(item.m, at));
          if (spot) squares.push({ spot, measure, side, way, item });
        }
      }
    }
    const centre = pivot(), at = drawer.project(centre), pixel = drawer.scale();
    if (!at || !some.some(movable)) return { ...none, squares };
    [[1, 0, 0], [0, 1, 0], [0, 0, 1]].forEach((axis, k) => {
      if (Math.abs(dot(axis, out)) > 0.92) return;
      const tip = drawer.project(add(centre, times(axis, pixel * 100)));
      if (!tip) return;
      const size = Math.hypot(tip[0] - at[0], tip[1] - at[1]) || 1, way = [(tip[0] - at[0]) / size, (tip[1] - at[1]) / size];
      arrows.push({ axis: k, from: at, way, tip: [at[0] + way[0] * 58, at[1] + way[1] * 58], colour: ["#f2675c", "#45c486", "#6aa5ff"][k] });
    });
    // A ring for each line it can be rotated about. From one side only the one that is seen round; in 3D all three, the
    // half behind drawn faintly.
    const rings = [];
    if (some.some((item) => item.kind !== "focus") || some.length > 1) turnAxes(some).forEach((axis, k) => {
      const facing = Math.abs(dot(axis, out));
      if (drawer.flat() ? facing < 0.5 : facing < 0.06) return;
      const first = Math.abs(axis[2]) > 0.9 ? [1, 0, 0] : UPWARD, a = unitOf(sub(first, times(axis, dot(first, axis)))), b = [axis[1] * a[2] - axis[2] * a[1], axis[2] * a[0] - axis[0] * a[2], axis[0] * a[1] - axis[1] * a[0]];
      const points = [];
      for (let n = 0; n <= 72; n += 1) {
        const angle = n * Math.PI / 36, away = add(times(a, Math.cos(angle)), times(b, Math.sin(angle))), spot = drawer.project(add(centre, times(away, pixel * 82)));
        if (!spot) return;
        points.push({ spot, near: dot(away, out) > -0.02 });
      }
      rings.push({ axis, k, a, b, points, facing });
    });
    return { squares, arrows, rings, at };
  };
  const unitOf = (v) => times(v, 1 / (long(v) || 1));
  const nearSegment = (p, a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1))); return Math.hypot(p[0] - a[0] - dx * t, p[1] - a[1] - dy * t); };
  const grip = (x, y) => {    // which of them is at a pixel
    const have = handles();
    const square = have.squares.find((one) => Math.hypot(one.spot[0] - x, one.spot[1] - y) <= 8);
    if (square) return { what: "size", ...square };
    const arrow = have.arrows.find((one) => nearSegment([x, y], [one.from[0] + one.way[0] * 14, one.from[1] + one.way[1] * 14], [one.tip[0] + one.way[0] * 6, one.tip[1] + one.way[1] * 6]) <= 6);
    if (arrow) return { what: "axis", ...arrow };
    let best = null;
    for (const ring of have.rings) for (let n = 1; n < ring.points.length; n += 1) {
      const one = ring.points[n - 1], two = ring.points[n], far = nearSegment([x, y], one.spot, two.spot) + (one.near && two.near ? 0 : 2.5);    // the half in front comes first
      if (far <= 6 && (!best || far < best.far)) best = { far, ring, n };
    }
    return best ? { what: "turn", k: best.ring.k, ring: best.ring, n: best.n, rings: have.rings } : null;
  };

  // Where round its ring the pointer is, in degrees: where it meets the ring's plane, or, where that is seen from the
  // edge, how far it has gone along the ring from where it was taken hold of.
  const ringAngle = (x, y) => {
    const { ring, n, centre } = drag;
    if (ring.facing > 0.25) {
      const point = drawer.meet(x, y, centre, ring.axis);
      if (!point) return null;
      const away = sub(point, centre);
      return Math.atan2(dot(away, ring.b), dot(away, ring.a)) * 180 / Math.PI;
    }
    const from = ring.points[Math.max(0, n - 2)].spot, to = ring.points[Math.min(72, n + 1)].spot, steps = Math.min(72, n + 1) - Math.max(0, n - 2);
    const way = [to[0] - from[0], to[1] - from[1]], size = way[0] ** 2 + way[1] ** 2 || 1;
    return ((x - drag.x) * way[0] + (y - drag.y) * way[1]) / size * steps * 5;
  };

  // --------------------------------------------------------------------------- snapping
  // What a thing offers to line up with along an axis of the stage: a fixture where it hangs, the rest their sides and middle.
  const edges = (item, axis) => { if (item.kind === "fixture" || item.kind === "focus" || item.kind === "projector") return [item.m[12 + axis]]; const [low, high] = boxOf(item); return [low[axis], (low[axis] + high[axis]) / 2, high[axis]]; };
  const snapMove = (by, axes) => {    // `by` in metres, taken to what is near; the lines to draw
    const lines = [];
    if (!drag.offers) {
      const moving = new Set(drag.moving);
      drag.offers = [0, 1, 2].map((axis) => shown.filter((item) => !moving.has(item) && !(item.kind === "piece" && item.what === "crowd")).flatMap((item) => edges(item, axis).map((value) => [value, item])));
      drag.mine = [0, 1, 2].map((axis) => edges(drag.item || drag.moving[0], axis));
    }
    const reach = drawer.scale() * 7, out = by.slice();
    for (const axis of axes) {
      if (Math.abs(by[axis]) < 1e-9) continue;
      if (Math.abs(by[axis]) < reach && axes.length > 1) { out[axis] = 0; continue; }    // hardly moved that way: a straight line was meant
      let best = null;
      for (const mine of drag.mine[axis]) {
        for (const [value, item] of drag.offers[axis]) {
          const off = value - (mine + by[axis]);
          if (Math.abs(off) < reach && (!best || Math.abs(off) < Math.abs(best.off))) best = { off, value, item };
        }
      }
      if (best) { out[axis] += best.off; lines.push({ axis, value: best.value }); }
      else if (kept.snap) { const start = (drag.item || drag.moving[0]).m[12 + axis] - (drag.done ? drag.done[axis] : 0); out[axis] = round(start + by[axis], kept.snap) - start; }
    }
    return [out, lines];
  };

  // --------------------------------------------------------------------------- the pointer
  const spot = (event) => { const box = scene.getBoundingClientRect(); return [event.clientX - box.left, event.clientY - box.top]; };
  const lockOf = (item) => item.kind === "fixture" ? "fixtures" : item.kind === "object" ? "scenery" : item.kind === "screen" ? "screens" : "pieces";
  const at = (x, y) => { const index = drawer.pick(x, y); return index >= 0 && index < shown.length && !kept.locked[lockOf(shown[index])] ? index : -1; };
  const choose = (keys, more) => {
    if (!more) { chosen = new Set(keys); loose.clear(); } else for (const key of keys) { if (chosen.has(key) && keys.length === 1) chosen.delete(key); else chosen.add(key); }
    tint(); drawSide(); wake();
    mark();
  };
  let markTimer2 = null;
  const mark = () => { if (!data || !data.watching) return; clearTimeout(markTimer2); markTimer2 = setTimeout(() => api("/api/show/mark", { json: { name, uuids: picked().filter((item) => item.kind === "fixture").map((item) => item.id) } }).catch(() => {}), 150); };

  scene.addEventListener("contextmenu", (event) => event.preventDefault());
  scene.addEventListener("pointerdown", (event) => {
    if (!data || drag) return;
    scene.focus({ preventScroll: true });
    const [x, y] = spot(event);
    scene.setPointerCapture(event.pointerId);
    const more = event.shiftKey || event.metaKey || event.ctrlKey;
    swinging = null;
    // The left button does what the tool says, or slides while Space is held; the right one turns the view in 3D and slides in the
    // flat views; the middle one slides. Shift has the hand turn and the others slide.
    const deep = !drawer.flat(), other = { slide: deep ? "orbit" : "slide", orbit: "slide" };
    const way = event.button === 1 || (event.button === 0 && spaced) ? "slide" : event.button === 2 ? (deep ? (event.shiftKey ? "slide" : "orbit") : "slide") : event.button === 0 && tool ? (event.shiftKey ? other[tool] : tool) : null;
    if (way) { drag = { what: way, x, y, grain: way === "slide" ? grain(x, y) : 0, about: null, click: event.button === 0 && !spaced && !more ? [x, y] : null }; pointerShape(); wake(); return; }
    if (event.button !== 0) return;
    if (aiming && lamps().length) { drag = { what: "aim", x, y, started: true }; aimFrom(x, y); return; }
    if (measuring) { drag = { what: "measure", x, y, to: [x, y], started: false }; return; }
    if (walking) { const point = steps(x, y, event.altKey); if (point && event.detail < 2) { walking.points.push(point); drawInspector(); } wake(); return; }
    const held = more ? null : grip(x, y);
    if (held && held.what === "size") { drag = { ...held, x, y, started: false, was: held.measure.value, m: held.item.m.slice() }; return; }
    if (held) {
      const moving = withHung(picked().filter(movable));
      drag = { ...held, x, y, started: false, moving, item: moving[0], starts: moving.map((item) => item.m), centre: pivot() };
      if (held.what === "turn") drag.first = ringAngle(x, y);
      return;
    }
    const index = at(x, y), item = index >= 0 ? shown[index] : null;
    if (!item || (more && event.shiftKey)) { drag = { what: "box", x, y, to: [x, y], more, item, started: false }; return; }
    if (more) { choose([item.key], true); return; }
    const was = chosen.has(item.key);
    if (!was) choose([item.key], false);
    drag = { what: "move", x, y, item, was, started: false };
  });
  scene.addEventListener("pointermove", (event) => {
    const [x, y] = spot(event);
    pointer = [x, y];
    if (!drag) {
      if (!data) return;
      if (tool || spaced) { if (hover >= 0) { hover = -1; tint(); } overRing = -1; pointerShape(); wake(); return; }
      const held = measuring || aiming || walking ? null : grip(x, y);
      if (walking) { walking.next = steps(x, y, event.altKey); scene.style.cursor = "crosshair"; wake(); return; }
      if (aiming && lamps().length) { scene.style.cursor = "crosshair"; wake(); return; }
      if (measuring) { scene.style.cursor = "crosshair"; wake(); return; }
      overRing = held && held.what === "turn" ? held.k : -1;
      const index = held ? -1 : at(x, y);
      scene.style.cursor = held ? (held.what === "turn" ? "grab" : held.what === "size" ? "pointer" : "move") : index >= 0 ? "pointer" : "default";
      if (index !== hover) { hover = index; tint(); }
      wake();
      return;
    }
    const dx = x - drag.x, dy = y - drag.y;
    if (drag.what === "slide" || drag.what === "orbit") {
      if (drag.click && Math.hypot(x - drag.click[0], y - drag.click[1]) >= 4) drag.click = null;
      if (drag.what === "slide") slide(dx, dy, drag.grain);
      else {
        if (!drag.about) { if (Math.hypot(dx, dy) < 2) return; intoDepth(); drag.about = turnAbout(); }
        turnView(drawer.view.yaw - dx * 0.35, drawer.view.pitch + dy * 0.35, drag.about);
      }
      drag.x = x; drag.y = y;
      return;
    }
    if (!drag.started) {
      if (Math.hypot(dx, dy) < 4) return;    // a click, so far
      drag.started = true;
      if (drag.what === "move") { drag.moving = withHung(picked().filter(movable)); drag.starts = drag.moving.map((item) => item.m); if (!drag.moving.length) { say("The MVR gives this no identity of its own, so it cannot be moved here.", "error"); drag = null; return; } if (!drag.moving.includes(drag.item)) drag.item = drag.moving[0]; }
    }
    if (drag.what === "aim") { aimFrom(x, y); return; }
    const free = event.altKey;
    drag.lines = [];
    if (drag.what === "box") drag.to = [x, y];
    else if (drag.what === "measure") {
      const [a, b] = [rule(drag.x, drag.y, null, free), rule(x, y, event.shiftKey ? [drag.x, drag.y] : null, free)];
      if (a && b) { tape = [a, b]; }
    }
    else if (drag.what === "move" || drag.what === "axis") {
      let by = [0, 0, 0], axes = [0, 1, 2];
      if (drag.done) for (let n = 0; n < drag.moving.length; n += 1) place(drag.moving[n], drag.starts[n]);
      const scale = drawer.scale();
      if (drag.what === "axis") {
        const step = drawer.project(add(drag.centre, [0, 1, 2].map((k) => k === drag.axis ? scale * 100 : 0))), zero = drawer.project(drag.centre);
        const across = [step[0] - zero[0], step[1] - zero[1]], size = across[0] ** 2 + across[1] ** 2;
        by[drag.axis] = (dx * across[0] + dy * across[1]) / size * scale * 100;
        axes = [drag.axis];
      } else if (drawer.flat()) {
        const { right, up } = drawer.axes();
        by = right.map((part, k) => part * dx * scale - up[k] * dy * scale);
        axes = [0, 1, 2].filter((k) => right[k] || up[k]);
      } else {    // in 3D: across the floor's directions, at the height it was taken hold of
        const point = [0, 0, middleOf(drag.item)[2]], from = drawer.meet(drag.x, drag.y, point, [0, 0, 1]), to = drawer.meet(x, y, point, [0, 0, 1]);
        if (from && to && long(sub(to, from)) < drawer.view.span * 8) by = [to[0] - from[0], to[1] - from[1], 0];
        axes = [0, 1];
      }
      if (event.shiftKey && drag.what === "move") { const largest = axes.reduce((best, k) => Math.abs(by[k]) > Math.abs(by[best]) ? k : best, axes[0]); by = by.map((part, k) => k === largest ? part : 0); axes = [largest]; }
      if (!free) { drag.done = null; [by, drag.lines] = snapMove(by, axes); }
      drag.done = by;
      drag.moving.forEach((item, n) => place(item, spun(drag.starts[n], 0, [0, 0], by)));
      drag.told = by.map((part, k) => Math.abs(part) > 1e-6 ? `${"XYZ"[k]} ${part > 0 ? "+" : "−"}${say2(Math.abs(part))}` : null).filter(Boolean).join("   ");
      drawer.touch(); dress();
    } else if (drag.what === "turn") {
      const now = ringAngle(x, y);
      if (now === null || drag.first === null) return;
      let turn = now - drag.first;
      turn = ((turn + 540) % 360) - 180;
      if (!free) turn = round(turn, event.shiftKey ? 45 : 5);
      drag.done = turn;
      drag.moving.forEach((item, n) => place(item, spun(drag.starts[n], turn, drag.centre, [0, 0, 0], drag.ring.axis)));
      drag.told = `${"XYZ"[drag.k]} ${turn > 0 ? "+" : ""}${Math.round(turn * 10) / 10}°${drag.moving.length === 1 && drag.moving[0].kind !== "projector" ? `   now ${angles(drag.moving[0].m)[drag.k]}°` : ""}`;
      drawer.touch(); dress();
    } else if (drag.what === "size") {
      const { item, measure, side, way } = drag, scale = drawer.scale();
      const zero = drawer.project(item.m.slice(12, 15)) || [0, 0], step = drawer.project(add(item.m.slice(12, 15), times(way, scale * 100))) || [1, 0];
      const across = [step[0] - zero[0], step[1] - zero[1]], size = across[0] ** 2 + across[1] ** 2 || 1;
      let grown = side * (dx * across[0] + dy * across[1]) / size * scale * 100 * (measure.symmetric ? 2 : 1);
      const unit = item.kind === "screen" && item.screen.panel ? item.screen.panel[measure.axis === 0 ? 0 : 1] / 1000 : 0;
      let value = drag.was + grown;
      if (unit) value = Math.max(1, Math.round(value / unit)) * unit;    // an LED wall grows by whole panels
      else if (!free && kept.snap) value = round(value, kept.snap);
      value = Math.max(item.kind === "screen" ? 0.1 : 0.02, Math.min(100, value));
      grown = value - drag.was;
      const m = drag.m.slice();
      for (let k = 0; k < 3; k += 1) m[measure.axis * 4 + k] = drag.m[measure.axis * 4 + k] * value / drag.was;
      // The other side stays where it is.
      const [low, high] = ownBox(item), still = side > 0 ? low[measure.axis] : high[measure.axis];
      const slip = measure.still || measure.symmetric ? 0 : still * (long(column(drag.m, measure.axis)) - long(column(m, measure.axis)));
      for (let k = 0; k < 3; k += 1) m[12 + k] += way[k] * slip;
      place(item, m);
      drag.done = { value, slip: times(way, slip) };
      drag.told = `${measure.label} ${say2(value)}${unit ? ` (${Math.round(value / unit)} panels)` : ""}`;
      drawer.touch(); dress();
    }
    wake();
  });
  // Measuring: from where the button went down to where the pointer is, on the plane that is looked at; ends catch
  // on the sides and middles of things.
  let measuring = false, tape = null;
  const rule = (x, y, from, free) => {
    let point = null;
    if (drawer.flat()) { const { right, up } = drawer.axes(), a = (x / drawer.width - 0.5) * drawer.view.span * drawer.width / drawer.height, b = (0.5 - y / drawer.height) * drawer.view.span; point = drawer.view.centre.map((part, k) => part + right[k] * a + up[k] * b); }
    else point = drawer.meet(x, y, [0, 0, 0], [0, 0, 1]);
    if (!point) return null;
    const axes = drawer.flat() ? [0, 1, 2].filter((k) => drawer.axes().right[k] || drawer.axes().up[k]) : [0, 1], reach = drawer.scale() * 9;
    if (!free) for (const axis of axes) {
      let best = null;
      for (const item of shown) for (const value of edges(item, axis)) if (Math.abs(value - point[axis]) < reach && (best === null || Math.abs(value - point[axis]) < Math.abs(best - point[axis]))) { const spotted = drawer.project(middleOf(item)), [low, high] = boxOf(item); if (spotted && axes.every((k) => k === axis || (point[k] > low[k] - 1.5 && point[k] < high[k] + 1.5))) best = value; }
      if (best !== null) point[axis] = best;
    }
    if (from && tape) { const other = tape[0], [a, b] = axes, keep = Math.abs(point[a] - other[a]) > Math.abs(point[b] - other[b]) ? b : a; point[keep] = other[keep]; }
    return point;
  };
  // A path that a performer walks: click after click on the floor, from where they stand; Enter ends it.
  let walking = null;    // { item, points: [[x, y] in metres...], next }
  const steps = (x, y, free) => {
    const point = drawer.meet(x, y, [0, 0, walking.item.piece.z / 1000], [0, 0, 1]);
    if (!point || Math.hypot(point[0], point[1]) > 400) return null;
    return [0, 1].map((k) => free || !kept.snap ? point[k] : round(point[k], kept.snap));
  };
  const walkMode = (item, keep = false) => {
    const was = walking;
    walking = item ? { item, points: [], next: null } : null;
    if (item) { takeTool(null); measureMode(false); if (!["plan", "orbit"].includes(drawer.view.mode)) look("plan"); say(""); }
    scene.style.cursor = walking ? "crosshair" : "default";
    if (was && keep && was.points.length) {
      const before = was.item.piece.walk || {};
      change("/api/piece/set", { id: was.item.id, changes: { walk: { points: was.points.map((point) => point.map(mm)), speed: before.speed || 1200, rest: before.rest ?? 1, round: before.round || false } } });
    }
    drawInspector(); wake();
  };
  const measureMode = (on) => { if (on) takeTool(null); measuring = on; if (!on) tape = null; scene.style.cursor = on ? "crosshair" : "default"; drawBar(); wake(); };
  const letGoOf = (cancelled) => {
    const was = drag;
    drag = null;
    if (!was) return;
    if (was.what === "slide" || was.what === "orbit") {
      pointerShape();
      if (!cancelled && was.click && (chosen.size || loose.size) && at(...was.click) < 0) choose([], false);    // pressed, not dragged, on nothing: as without the hand
    }
    const back = () => { if (was.starts) was.moving.forEach((item, n) => place(item, was.starts[n])); if (was.m) place(was.item, was.m); dress(); wake(); };
    if (cancelled) { back(); if (waiting) take(waiting); waiting = null; return; }
    if (was.what === "aim") { wake(); return; }
    if (was.what === "measure") { if (!was.started) tape = null; wake(); return; }
    if (was.what === "box") {
      if (!was.started) { if (was.item) choose([was.item.key], true); else if (!was.more) choose([], false); }
      else {
        const [x0, x1] = [Math.min(was.x, was.to[0]), Math.max(was.x, was.to[0])], [y0, y1] = [Math.min(was.y, was.to[1]), Math.max(was.y, was.to[1])];
        const inside = shown.filter((item) => { if (kept.locked[lockOf(item)]) return false; const p = drawer.project(middleOf(item)); return p && p[0] >= x0 && p[0] <= x1 && p[1] >= y0 && p[1] <= y1; }).map((item) => item.key);
        choose(was.more ? [...new Set([...chosen, ...inside])] : inside, false);
      }
    } else if (was.what === "move" && !was.started) { if (was.was && chosen.size > 1) choose([was.item.key], false); }
    else if (was.started && was.done) {
      if (was.what === "turn") { if (was.done) change("/api/stage/move", { moves: [{ items: refs(was.moving), turn: was.done, about: was.centre.map(mm), axis: was.ring.axis }] }); }
      else if (was.what === "size") sized(was);
      else if (long(was.done) > 1e-6) change("/api/stage/move", { moves: [{ items: refs(was.moving), by: was.done.map(mm) }] });
      waiting = null;
    }
    if (waiting) { take(waiting); waiting = null; }
    drawInspector(); wake();
  };
  const sized = ({ item, measure, done }) => {
    const spots = done.slip.map(mm), value = Math.round(done.value * 1e6) / 1000;
    if (item.kind === "piece" || (item.kind === "screen" && item.added)) {
      const now = item.kind === "piece" ? item.piece : item.screen, changes = { [measure.key]: value };
      ["x", "y", "z"].forEach((key, k) => { if (Math.abs(spots[k]) > 0.001) changes[key] = Math.round((now[key] + spots[k]) * 1000) / 1000; });
      change(item.kind === "piece" ? "/api/piece/set" : "/api/screen/set", { id: item.id, changes });
    } else {
      change("/api/stage/object", { ids: [item.id], changes: { [measure.key]: done.value / measure.own, x: mm(item.m[12]), y: mm(item.m[13]), z: mm(item.m[14]) } });
    }
  };
  scene.addEventListener("pointerup", () => letGoOf(false));
  scene.addEventListener("pointercancel", () => letGoOf(true));
  scene.addEventListener("pointerleave", () => { pointer = null; if (hover >= 0 && !drag) { hover = -1; tint(); } wake(); });
  // Two clicks: everything of its kind that touches it, as the panels of an LED wall or a run of truss do.
  scene.addEventListener("dblclick", (event) => { if (tool) return; const index = at(...spot(event)); if (index >= 0) choose(connected(shown[index]).map((item) => item.key), false); });
  const connected = (first) => {
    const alike = items.filter((item) => item.kind === first.kind && (item.kind !== "fixture" || item.type === first.type) && (first.kind === "fixture" || isRigging(item) === isRigging(first)));
    const out = new Set([first]), open = [first];
    while (open.length) {
      const [low, high] = boxOf(open.pop());
      for (const item of alike) {
        if (out.has(item)) continue;
        const [l, h] = boxOf(item);
        if ([0, 1, 2].every((k) => l[k] <= high[k] + 0.03 && h[k] >= low[k] - 0.03)) { out.add(item); open.push(item); }
      }
    }
    return [...out];
  };
  scene.addEventListener("wheel", (event) => {
    event.preventDefault();
    const [x, y] = spot(event);
    zoom(x, y, turned(event));
  }, { passive: false });

  let spaced = false;    // Space is held: dragging slides the view
  const space = (event) => {
    if (event.key !== " " || (event.type === "keydown" && document.activeElement !== scene)) return;
    spaced = event.type === "keydown";
    event.preventDefault();
    pointerShape();
  };
  scene.addEventListener("keydown", space);
  document.addEventListener("keyup", space);
  const keys = (event) => {
    if (!panel.isConnected || $("view-show").hidden || document.querySelector("dialog[open]")) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement && document.activeElement.tagName)) return;
    const command = event.metaKey || event.ctrlKey, key = event.key.toLowerCase();
    const inStage = document.activeElement === scene;
    if (command && key === "z") { event.preventDefault(); step(event.shiftKey ? "redo" : "undo"); return; }
    if (command && key === "a" && inStage) { event.preventDefault(); choose(shown.filter((item) => !kept.locked[lockOf(item)]).map((item) => item.key), false); return; }
    if (command && key === "d") { event.preventDefault(); duplicate(); return; }
    if (command || event.altKey) return;
    if (walking && (key === "enter" || key === "backspace" || key === "delete")) { event.preventDefault(); if (key === "enter") walkMode(null, true); else { walking.points.pop(); drawInspector(); wake(); } return; }
    if (key === "escape") { if (drag) letGoOf(true); else if (tool) { takeTool(null); if (chosen.size || loose.size) choose([], false); } else if (walking) walkMode(null); else if (aiming) aimMode(false); else if (measuring) measureMode(false); else if (chosen.size || loose.size) choose([], false); else if (kept.wide) widen(false); return; }
    if (key === "delete" || key === "backspace") { event.preventDefault(); remove(); return; }
    if (key === "f") return frameChosen();
    if (key === "h" || key === "o") { const wanted = key === "h" ? "slide" : "orbit"; if (!event.repeat) takeTool(tool === wanted ? null : wanted); return; }
    if (key === "x") return takeTool(null);
    if (key === "m") return measureMode(!measuring);
    if (key === "a" && building && lamps().length) return aimMode(!aiming);
    const views = { 1: "plan", 2: "front", 3: "side", 4: "orbit" };
    if (views[key]) return look(views[key]);
    const arrow = { arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, 1], arrowdown: [0, -1] }[key];
    if (arrow && chosen.size && inStage) {
      event.preventDefault();
      const flat = drawer.flat() ? drawer.axes() : { right: [1, 0, 0], up: [0, 1, 0] }, far = event.shiftKey ? 1 : kept.snap || 0.01;
      nudge(flat.right.map((part, k) => (part * arrow[0] + flat.up[k] * arrow[1]) * far));
    }
  };
  document.addEventListener("keydown", keys);
  // Esc in a field beside the stage: what was typed is given up, and with nothing typed nothing is selected any more.
  inspector.addEventListener("focusin", (event) => { if (event.target.tagName === "INPUT") event.target.dataset.was = event.target.value; });
  inspector.addEventListener("keydown", (event) => {
    const box = event.target;
    if (event.key !== "Escape" || !/^(INPUT|SELECT)$/.test(box.tagName) || inspector.querySelector("[aria-expanded='true']")) return;
    event.preventDefault(); event.stopPropagation();
    const typed = !!box.dataset.typing;
    if (typed) { box.value = box.dataset.was; delete box.dataset.typing; }
    scene.focus({ preventScroll: true });
    if (!typed) choose([], false);
  });

  // --------------------------------------------------------------------------- drawing
  const gridStep = () => { const least = drawer.scale() * 26; for (const step of Lengths.feet ? [1 / 12, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500].map((feet) => feet * 0.3048) : [0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100]) if (step >= least) return step; return 200; };
  const paint = () => {
    if (!drawer || !panel.isConnected || !area.clientWidth) return;
    drawer.resize();
    if (beneath !== (!drawer.flat() && drawer.eye()[2] < 0)) { beneath = !beneath; if (light) dress(); }
    const { mode, centre, span } = drawer.view, { right, up } = drawer.axes(), step = gridStep(), lines = [];
    const grid = (a, b, from, to, fixed) => {    // lines along a at every step of b, and the other way
      const colour = (value) => Math.abs(value) < 1e-6 ? [1, 1, 1, 0.24] : Math.abs(value / (step * 5) - Math.round(value / (step * 5))) < 1e-6 ? [1, 1, 1, 0.1] : [1, 1, 1, 0.045];
      const point = (u, v) => { const p = fixed.slice(); p[a] = u; p[b] = v; return p; };
      for (let u = Math.ceil(from[0] / step) * step; u <= to[0]; u += step) lines.push({ from: point(u, from[1]), to: point(u, to[1]), colour: colour(u) });
      for (let v = Math.ceil(from[1] / step) * step; v <= to[1]; v += step) lines.push({ from: point(from[0], v), to: point(to[0], v), colour: colour(v) });
    };
    const wide = span * drawer.width / drawer.height;
    if (mode === "orbit") { const reach = Math.min(60, Math.max(12, span * 1.5)); const x = round(centre[0], 5), y = round(centre[1], 5); grid(0, 1, [x - reach, y - reach], [x + reach, y + reach], [0, 0, 0]); }
    else { const a = right.findIndex((part) => part), b = up.findIndex((part) => part), behind = [0, 0, 0]; behind[3 - a - b] = mode === "front" ? 900 : mode === "plan" && drawer.look ? 0.002 : -900; grid(a, b, [centre[a] - wide / 2, centre[b] - span / 2], [centre[a] + wide / 2, centre[b] + span / 2], behind); }
    // Where fixtures point as they hang, and what projectors throw.
    for (const item of shown) {
      const on = chosen.has(item.key);
      if (item.kind === "fixture" && item.beam && !light && (on || kept.aims)) {    // a lit rig shows it by its beams
        const from = through(item.m, item.beam.from), way = along(item.m, item.beam.way), size = long(way) || 1;
        let far = 4;
        if (way[2] / size < -0.05) far = Math.min(30, Math.max(0.5, from[2] / (-way[2] / size)));
        lines.push({ from, to: add(from, times(way, far / size)), colour: [...AMBER, on ? 0.75 : 0.3], when: "over" });
      }
      if (item.kind === "projector" && item.projector.source !== "off") {
        const { throw: ratio, aspect, shift_x: sx, shift_y: sy, roll } = item.projector, far = 8, w = far / ratio, h = w / aspect, c = Math.cos(-roll * Math.PI / 180), s = Math.sin(-roll * Math.PI / 180);
        const m = item.parts[0].matrix, corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => { const x = (a / 2 + sx) * w, z = (b / 2 + sy) * h; return through(m, [c * x - s * z, far, s * x + c * z]); });
        corners.forEach((corner, n) => { lines.push({ from: item.m.slice(12, 15), to: corner, colour: [0.42, 0.65, 1, on ? 0.7 : 0.25], when: "over" }); lines.push({ from: corner, to: corners[(n + 1) % 4], colour: [0.42, 0.65, 1, on ? 0.7 : 0.25], when: "over" }); });
      }
      // The panels of an LED wall.
      if (item.kind === "screen" && item.screen.panel) {
        const w = item.screen.width / 1000, h = item.screen.height / 1000, [pw, ph] = item.screen.panel.map((part) => part / 1000), colour = [0.6, 0.75, 1, 0.35];
        if (w / pw <= 200 && h / ph <= 200) {
          // On the front of the wall, along its curve where it has one.
          const front = ({ x, y, turn }, z) => through(item.m, [x - Math.sin(turn) * 0.035, y - Math.cos(turn) * 0.035, z]), across = Stage3D.arc(w, item.screen.curve || 0, Math.max(1, Math.round(w / pw)));
          across.slice(1, -1).forEach((spot) => lines.push({ from: front(spot, 0), to: front(spot, h), colour, when: "on" }));
          for (let z = ph; z < h - 0.001; z += ph) for (let n = 1; n < across.length; n += 1) lines.push({ from: front(across[n - 1], z), to: front(across[n], z), colour, when: "on" });
        }
      }
    }
    // The paths that performers walk; the one being drawn as far as the pointer.
    for (const item of shown) {
      const mine = walking && walking.item.id === item.id, walk = item.kind === "piece" && (mine ? { points: [...walking.points, walking.next].filter(Boolean).map((point) => point.map(mm)), round: (item.piece.walk || {}).round } : item.piece.walk);
      if (!walk || !walk.points.length) continue;
      const lift = item.piece.z / 1000 + 0.02, at = item.m.slice(12, 14), spots = [at, ...walk.points.map((point) => point.map((part) => part / 1000)), ...(walk.round ? [at] : [])];
      for (let n = 1; n < spots.length; n += 1) lines.push({ from: [...spots[n - 1], lift], to: [...spots[n], lift], colour: [...AMBER, mine || chosen.has(item.key) ? 0.95 : 0.4], when: "over" });
    }
    if (drag && drag.lines) for (const { axis, value } of drag.lines) {
      const { out } = drawer.axes(), other = [0, 1, 2].filter((k) => k !== axis && Math.abs(out[k]) < 0.9)[0] ?? (axis + 1) % 3, base = middleOf(drag.item);
      const from = base.slice(), to = base.slice();
      from[axis] = to[axis] = value; from[other] = -200; to[other] = 200;
      lines.push({ from, to, colour: [0.42, 0.65, 1, 0.9], when: "over" });
    }
    shine();
    drawer.background = drawer.look ? [0.003, 0.0034, 0.0044] : [0.071, 0.078, 0.094];
    drawer.lines = !drawer.look ? lines : lines.map((line) => line.when === "over" ? line : Object.assign({}, line, { when: "on", colour: [...line.colour.slice(0, 3), line.colour[3] * 0.09] }));
    drawer.draw();
    overlay(step);
    drawCube();
  };

  const mark2 = (value) => Lengths.feet ? (Math.abs(value) < 0.001 ? "0" : Lengths.field(Math.round(value / 0.0254) * 0.0254)) : String(Math.round(value * 100) / 100 + 0);
  const overlay = (step) => {
    const scale = Math.min(window.devicePixelRatio || 1, 2), wide = drawer.width, high = drawer.height;
    if (over.width !== Math.round(wide * scale) || over.height !== Math.round(high * scale)) { over.width = Math.round(wide * scale); over.height = Math.round(high * scale); }
    const pen = over.getContext("2d");
    pen.setTransform(scale, 0, 0, scale, 0, 0);
    pen.clearRect(0, 0, wide, high);
    pen.font = "11px -apple-system, 'Segoe UI', sans-serif";
    pen.textBaseline = "middle";
    // How far everything is, along the window's edges.
    if (drawer.flat()) {
      const { right, up } = drawer.axes(), a = right.findIndex((part) => part), b = up.findIndex((part) => part), { centre, span } = drawer.view, across = span * wide / high;
      const every = step * (26 * 2.2 / (step / drawer.scale()) > 1 ? 2 : 1);
      pen.fillStyle = "rgba(163,169,181,0.75)";
      pen.textAlign = "center";
      for (let u = Math.ceil((centre[a] - across / 2) / every) * every; u <= centre[a] + across / 2; u += every) { const x = ((u - centre[a]) / across + 0.5) * wide; if (x > 34 && x < wide - 12) pen.fillText(mark2(u), x, high - 9); }
      pen.textAlign = "left";
      for (let v = Math.ceil((centre[b] - span / 2) / every) * every; v <= centre[b] + span / 2; v += every) { const y = (0.5 - (v - centre[b]) / span) * high; if (y > 12 && y < high - 24) pen.fillText(mark2(v), 6, y); }
    }
    // Names: those of what is selected or under the pointer always, the fixtures' numbers where there is room.
    const taken = [];
    const write = (item, strong) => {
      const p = drawer.project(item.kind === "fixture" ? item.m.slice(12, 15) : middleOf(item));
      if (!p || p[0] < 0 || p[1] < 0 || p[0] > wide || p[1] > high) return;
      const text = strong ? (item.number ? `${item.number}  ${nameOf(item)}` : nameOf(item)) : (item.number || nameOf(item));
      const size = pen.measureText(text).width + 8, box = [p[0] + 9, p[1] - 17, size, 15];
      if (!strong && taken.some((other) => box[0] < other[0] + other[2] && box[0] + box[2] > other[0] && box[1] < other[1] + other[3] && box[1] + box[3] > other[1])) return;
      taken.push(box);
      pen.textAlign = "left";
      if (strong) { pen.fillStyle = "rgba(12,13,16,0.82)"; pen.beginPath(); pen.roundRect(...box, 4); pen.fill(); }
      if (!strong) { pen.strokeStyle = "rgba(12,13,16,0.75)"; pen.lineWidth = 3; pen.lineJoin = "round"; pen.strokeText(text, box[0] + 4, box[1] + 8); }
      pen.fillStyle = strong || chosen.has(item.key) ? "#f7d59b" : "rgba(233,235,239,0.85)";
      pen.fillText(text, box[0] + 4, box[1] + 8);
    };
    if (!drag || drag.what === "slide" || drag.what === "orbit") {
      const some = picked();
      if (some.length <= 3) some.forEach((item) => write(item, true));
      if (hover >= 0 && shown[hover] && !chosen.has(shown[hover].key)) write(shown[hover], true);
    }
    if (kept.labels) for (const item of shown) if ((item.kind === "fixture" || item.kind === "focus") && !(chosen.has(item.key) && chosen.size <= 3)) write(item, false);
    // Handles.
    const have = handles();
    for (const ring of have.rings) {
      if (drag && drag.what === "turn" && drag.k !== ring.k) continue;
      const held = (drag && drag.what === "turn") || overRing === ring.k;
      pen.strokeStyle = RINGS[ring.k]; pen.lineWidth = held ? 3 : 1.75;
      for (const near of [false, true]) {
        pen.globalAlpha = near ? 0.95 : 0.22;
        pen.beginPath();
        let drawing = false;
        ring.points.forEach((point, n) => { const on = n > 0 && point.near === near && ring.points[n - 1].near === near; if (on && !drawing) pen.moveTo(...ring.points[n - 1].spot); if (on) pen.lineTo(...point.spot); drawing = on; });
        pen.stroke();
      }
      pen.globalAlpha = 1;
      if (held && !drag) { const spot = ring.points[9].near ? ring.points[9].spot : ring.points[45].spot; pen.save(); pen.font = "600 12px -apple-system, 'Segoe UI', sans-serif"; pen.textAlign = "center"; pen.lineWidth = 3; pen.strokeStyle = "rgba(12,13,16,0.85)"; pen.fillStyle = RINGS[ring.k]; pen.strokeText(`Rotate ${"XYZ"[ring.k]}`, spot[0], spot[1] - 13); pen.fillText(`Rotate ${"XYZ"[ring.k]}`, spot[0], spot[1] - 13); pen.restore(); }
    }
    for (const arrow of have.arrows) {
      const [x, y] = arrow.tip, [wx, wy] = arrow.way;
      pen.strokeStyle = pen.fillStyle = arrow.colour; pen.lineWidth = 2;
      pen.beginPath(); pen.moveTo(arrow.from[0] + wx * 14, arrow.from[1] + wy * 14); pen.lineTo(x, y); pen.stroke();
      pen.beginPath(); pen.moveTo(x + wx * 9, y + wy * 9); pen.lineTo(x - wy * 4.5, y + wx * 4.5); pen.lineTo(x + wy * 4.5, y - wx * 4.5); pen.fill();
    }
    pen.lineWidth = 1.5;
    for (const { spot: [x, y] } of have.squares) { pen.fillStyle = "#16181d"; pen.strokeStyle = "#f2a93b"; pen.beginPath(); pen.rect(x - 4.5, y - 4.5, 9, 9); pen.fill(); pen.stroke(); }
    if (aimedAt && aiming) {
      const spotted = drawer.project(aimedAt);
      if (spotted) { pen.strokeStyle = "#f2a93b"; pen.lineWidth = 1.5; pen.beginPath(); pen.arc(spotted[0], spotted[1], 9, 0, Math.PI * 2); for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) { pen.moveTo(spotted[0] + dx * 5, spotted[1] + dy * 5); pen.lineTo(spotted[0] + dx * 15, spotted[1] + dy * 15); } pen.stroke(); }
    }
    for (const item of walking ? [walking.item] : picked().filter((one) => one.kind === "piece" && one.piece.walk)) {
      const points = walking ? walking.points : item.piece.walk.points.map((point) => point.map((part) => part / 1000));
      points.forEach((point, n) => {
        const p = drawer.project([...point, item.piece.z / 1000]);
        if (!p) return;
        pen.fillStyle = "#16181d"; pen.strokeStyle = "#f2a93b"; pen.lineWidth = 1.5; pen.beginPath(); pen.arc(p[0], p[1], 8, 0, Math.PI * 2); pen.fill(); pen.stroke();
        pen.fillStyle = "#f7d59b"; pen.textAlign = "center"; pen.fillText(String(n + 1), p[0], p[1] + 0.5);
      });
    }
    if (tape) {
      const a = drawer.project(tape[0]), b = drawer.project(tape[1]), by = sub(tape[1], tape[0]), parts = [0, 1, 2].filter((k) => Math.abs(by[k]) > 0.0005);
      if (a && b) {
        pen.strokeStyle = "#6aa5ff"; pen.lineWidth = 1.5; pen.beginPath(); pen.moveTo(...a); pen.lineTo(...b); pen.stroke();
        const way = Math.atan2(b[1] - a[1], b[0] - a[0]) + Math.PI / 2;
        for (const end of [a, b]) { pen.beginPath(); pen.moveTo(end[0] - Math.cos(way) * 6, end[1] - Math.sin(way) * 6); pen.lineTo(end[0] + Math.cos(way) * 6, end[1] + Math.sin(way) * 6); pen.stroke(); }
        const text = `${say2(long(by))}${parts.length > 1 ? `   (${parts.map((k) => `${"XYZ"[k]} ${say2(Math.abs(by[k]))}`).join(", ")})` : ""}`, size = pen.measureText(text).width + 14, at = [(a[0] + b[0]) / 2 - size / 2, (a[1] + b[1]) / 2 - 26];
        pen.fillStyle = "rgba(12,13,16,0.92)"; pen.beginPath(); pen.roundRect(at[0], at[1], size, 20, 5); pen.fill();
        pen.fillStyle = "#cfe0ff"; pen.textAlign = "left"; pen.fillText(text, at[0] + 7, at[1] + 10);
      }
    }
    if (drag && drag.what === "box" && drag.started) {
      const box = [Math.min(drag.x, drag.to[0]), Math.min(drag.y, drag.to[1]), Math.abs(drag.to[0] - drag.x), Math.abs(drag.to[1] - drag.y)];
      pen.fillStyle = "rgba(106,165,255,0.12)"; pen.strokeStyle = "rgba(106,165,255,0.9)"; pen.lineWidth = 1; pen.fillRect(...box); pen.strokeRect(...box);
    }
    if (drag && drag.told && pointer) {
      const size = pen.measureText(drag.told).width + 14;
      pen.fillStyle = "rgba(12,13,16,0.9)"; pen.beginPath(); pen.roundRect(pointer[0] + 16, pointer[1] + 14, size, 20, 5); pen.fill();
      pen.fillStyle = "#e9ebef"; pen.textAlign = "left"; pen.fillText(drag.told, pointer[0] + 23, pointer[1] + 24);
    }
    // Where the pointer is.
    let told = "";
    if (pointer) {
      const { right, up } = drawer.axes();
      if (drawer.flat()) { const u = (pointer[0] / wide - 0.5) * drawer.view.span * wide / high, v = (0.5 - pointer[1] / high) * drawer.view.span; const p = drawer.view.centre.map((part, k) => part + right[k] * u + up[k] * v); told = [0, 1, 2].filter((k) => right[k] || up[k]).map((k) => `${"XYZ"[k]} ${say2(p[k])}`).join("   "); }
      else { const p = drawer.meet(pointer[0], pointer[1], [0, 0, 0], [0, 0, 1]); if (p && Math.hypot(p[0], p[1]) < 300) told = `X ${say2(p[0])}   Y ${say2(p[1])}   on the floor`; }
    }
    where.textContent = told;
    hint.textContent = tool && (!drag || drag.what === "slide" || drag.what === "orbit") ? (tool === "slide" ? `Hand: drag to move around   ${drawer.flat() ? "" : "Shift: turn   "}H or Esc when done` : "Orbit: drag to turn, up and down too   Shift: slide   O or Esc when done") : !drag ? "" : drag.what === "move" ? "Shift: one direction   Option: no snapping" : drag.what === "turn" ? "Steps of 5°   Shift: 45°   Option: free" : drag.what === "size" || drag.what === "axis" ? "Option: no snapping" : "";
    if (!onMac()) hint.textContent = hint.textContent.replace("Option", "Alt");
  };

  // --------------------------------------------------------------------------- the bar over the stage
  const widen = (on) => { kept.wide = on; panel.classList.toggle("full", on); drawBar(); wake(); };
  const SNAPS = { metres: [[0, "Off"], [0.01, "1 cm"], [0.05, "5 cm"], [0.1, "10 cm"], [0.25, "25 cm"], [0.5, "50 cm"], [1, "1 m"]], feet: [[0, "Off"], [0.0254, "1 in"], [0.0762, "3 in"], [0.1524, "6 in"], [0.3048, "1 ft"], [0.6096, "2 ft"], [1.524, "5 ft"]] };
  const measureIn = async (feet) => {    // for every show, and kept
    try { await api("/api/settings", { json: { units: feet ? "imperial" : "metric" } }); } catch (error) { say(error.message, "error"); return; }
    state.units = feet ? "imperial" : "metric";
    setUnits();
    kept.snap = feet ? 0.1524 : 0.1;
    drawBar(); drawInspector(); wake();
  };
  const strip = el("div", { class: "stage-look", hidden: true });
  area.append(strip);
  const drawBar = () => {
    if (!data) return;
    strip.hidden = !building;
    if (building) put(strip, "Building a look", el("button", { class: "small primary", onclick: saveLook }, "Save as Scene…"), el("button", { class: "small", onclick: endLook }, "Done"));
    if (!SNAPS[Lengths.feet ? "feet" : "metres"].some(([value]) => value === kept.snap)) kept.snap = Lengths.feet ? 0.1524 : 0.1;
    const flip = (key, value) => { kept[key] = value; dress(); drawBar(); wake(); };
    const lock = (key) => { kept.locked[key] = !kept.locked[key]; drawBar(); };
    const mode = drawer ? drawer.view.mode : "plan";
    const ticked = (on, label) => `${on ? "✓ " : "   "}${label}`;
    put(bar,
      el("div", { class: "seg", role: "group", "aria-label": "View" }, [["plan", "Plan", 1], ["front", "Front", 2], ["side", "Side", 3], ["orbit", "3D", 4]].map(([key, label, number]) =>
        el("button", { class: mode === key ? "on" : "", "aria-pressed": String(mode === key), title: `${{ plan: "From above", front: "From the house", side: "From stage left", orbit: "In perspective: turn it with the cube in the corner, or by right-dragging" }[key]} (${number})`, onclick: () => look(key) }, label))),
      el("button", { title: "Show everything, or what is selected (F)", onclick: frameChosen }, "Frame"),
      el("button", { class: measuring ? "on-mark" : "", "aria-pressed": String(measuring), title: "Drag from one thing to another to measure between them (M)", onclick: () => measureMode(!measuring) }, "Measure"),
      el("label", { class: "stage-snap" }, el("span", {}, "Snap"), el("select", { "aria-label": "Snap to a grid of", onchange: (event) => { kept.snap = Number(event.target.value); } },
        SNAPS[Lengths.feet ? "feet" : "metres"].map(([value, label]) => el("option", { value: String(value), selected: value === kept.snap }, label)))),
      menuButton("View Options", [
        { label: ticked(kept.labels, "Fixture Numbers"), run: () => flip("labels", !kept.labels) },
        { label: ticked(kept.aims, "Aim Lines"), hint: "Where every fixture points as it hangs", run: () => flip("aims", !kept.aims) },
        { label: ticked(kept.showHidden, "Hidden Layers and Groups"), run: () => flip("showHidden", !kept.showHidden) }, "-",
        { label: ticked(kept.carry, "Move Fixtures with Their Truss"), run: () => flip("carry", !kept.carry) }, "-",
        ...[["fixtures", "Fixtures"], ["scenery", "MVR Scenery"], ["pieces", "Set Pieces"], ["screens", "Screens"]].map(([key, label]) => ({ label: ticked(kept.locked[key], `Lock ${label}`), run: () => lock(key) })), "-",
        { label: ticked(!Lengths.feet, "Metres"), run: () => measureIn(false) }, { label: ticked(Lengths.feet, "Feet and Inches"), hint: "Lengths can be typed either way whichever is shown", run: () => measureIn(true) }, "-",
        { label: "Mouse and Keys…", run: helpDialog }], { wide: true }),
      menuButton("Views", [
        ...data.view_places.map((view) => ({ label: `Go to ${view.name}`, run: () => goTo(view) })), data.view_places.length ? "-" : null,
        { label: "Store This View…", hint: mode === "orbit" ? "Under a number, for the visualizer, videos and cameras on stage" : "In the 3D view", disabled: mode !== "orbit", run: storeView }].filter(Boolean), { wide: true }),
      menuButton("Light", [
        ...[[null, "Plain Drawing"], ["full", "Full Rig"], ["live", "From the Console"], ...data.scenes.slice(0, 14).map((scene) => [scene.id, scene.name])].map(([key, label]) =>
          ({ label: ticked(kept.light === key, label), hint: key === "live" ? "As it is this moment; choose it again to look again" : key === "full" ? "Every dimmer up" : undefined, disabled: !!building, run: () => { kept.light = key; drawBar(); relight(0); } })), "-",
        { label: "Build a Look…", hint: "Light fixtures here, without a console, and save it as a scene", disabled: !!building, run: () => buildLook("dark") },
        kept.light && kept.light !== "build" ? { label: "Build from This Look…", hint: "Start with what is shown now", run: () => buildLook(kept.light) } : null], { wide: true, class: kept.light ? "on-mark" : "" }),
      Object.values(kept.locked).some(Boolean) ? el("span", { class: "badge" }, `Locked: ${[["fixtures", "fixtures"], ["scenery", "MVR scenery"], ["pieces", "set pieces"], ["screens", "screens"]].filter(([key]) => kept.locked[key]).map(([, label]) => label).join(", ")}`) : null,
      el("span", { class: "grow" }),
      el("button", { title: kept.wide ? "Back to the show's page (Esc)" : "Fill the window with the stage", "aria-pressed": String(kept.wide), onclick: () => widen(!kept.wide) }, kept.wide ? "Exit Full Window" : "Full Window"),
      menuButton([icon("plus"), "Add"], addItems(), { class: "primary", wide: true }));
  };

  const helpDialog = () => dialog("Mouse and Keys", (close) => {
    const command = onMac() ? "⌘" : "Ctrl+", option = onMac() ? "Option" : "Alt", rows = [
      ["Click", "Select. Shift or " + (onMac() ? "Command" : "Control") + " adds and takes away"], ["Double-click", "Select everything of its kind that touches it: an LED wall, a run of truss"], ["Drag over empty floor", "Select what is inside. With Shift, also from on top of something"],
      ["Drag", "Move. Shift keeps to one direction, " + option + " switches snapping off"], ["Arrows on a selection", "Move along one axis of the stage: the one way to change height in 3D"], ["Rings", "Rotate about X (red), Y (green) or Z (blue), in steps of 5°; Shift 45°, " + option + " freely. The flat views have the one they see round"], ["Squares", "Size: truss, decks, drapes, LED walls (by whole panels) and scenery from the MVR"],
      ["View cube", "Drag it to turn the view, up and down as well as round. Click a side, an edge or a corner to look from there"], ["H", "Hand: drag the stage to move around; with Shift, to turn it. H again, X or Esc to select things"], ["O", "Orbit: drag the stage to turn it any way; with Shift, to slide"], ["Scroll", "Zoom in on the pointer, and out"], ["Right-drag", "In 3D, turn the view; in the flat views, slide"], ["Space and drag", "Slide the view; so do the middle button and, in 3D, Shift with right-drag"], ["1  2  3  4", "Plan, front, side, 3D"], ["F", "Frame what is selected, or everything"], ["A", "While a look is built: aim the selected fixtures by clicking or dragging on the stage"], ["M", "Measure: drag from one thing to another; Shift for straight along or up"], ["Arrow keys", "Move by one snap step; Shift by a metre"], [command + "D", "Duplicate"], ["Delete", "Remove"], [command + "Z", "Undo; with Shift, redo"], [command + "A", "Select everything that is not locked"], ["Esc, or a click on nothing", "Select nothing"]];
    return [[el("table", {}, el("tbody", {}, rows.map(([key, what]) => el("tr", {}, el("td", {}, el("b", {}, key)), el("td", {}, what))))),
      el("p", { class: "help" }, "Moving truss takes the fixtures hanging on it along, unless that is switched off under View Options. An open show follows every change within half a second.")], [el("button", { class: "primary", onclick: close }, "Close")]];
  }, { wide: true });

  // --------------------------------------------------------------------------- adding things
  const here = () => { const c = drawer ? drawer.view.centre : [0, 0, 0]; const step = kept.snap || 0.1; return [mm(round(c[0], step)), mm(round(c[1], step))]; };
  const added = (kind) => (answer) => { chosen = new Set([`${kind}|${answer.added}`]); };
  const capital = (text) => text.replace(/\b\w/g, (letter) => letter.toUpperCase()).replace(/ (On|A|Of) /g, (word) => word.toLowerCase()).replace(" A ", " a ");
  const addPiece = (kind, more) => { const [x, y] = here(), flat = drawer && drawer.view.mode !== "front" && drawer.view.mode !== "side"; change("/api/piece/add", { kind, changes: Object.assign(flat ? { x, y } : { x }, more) }, added("piece")); };
  // A guard rail goes where one is wanted: along the upstage edge of the deck that is selected, as long as the deck is wide.
  const addRail = () => {
    const deck = picked().length === 1 && picked()[0].what === "deck" ? picked()[0].piece : null;
    if (!deck) { addPiece("rail"); return; }
    const turn = deck.turn * Math.PI / 180, out = deck.depth / 2 - 30;
    change("/api/piece/add", { kind: "rail", changes: { x: deck.x - Math.sin(turn) * out, y: deck.y + Math.cos(turn) * out, z: deck.z + deck.height, turn: deck.turn, width: deck.width } }, added("piece"));
  };
  // Somebody on stage, in what they do; at the drums, the piano or the lectern where one is selected.
  const personDialog = () => dialog("Add a Person", (close) => {
    const thing = picked().length === 1 && picked()[0].kind === "piece" && PLACES[picked()[0].what] ? picked()[0] : null, told = el("div");
    const add = (pose, at) => { close(); if (!at) { addPiece("person", { pose }); return; } const p = thing.piece, turn = p.turn * Math.PI / 180, [, x, y, way] = PLACES[thing.what]; change("/api/piece/add", { kind: "person", changes: { pose, x: p.x + x * Math.cos(turn) - y * Math.sin(turn), y: p.y + x * Math.sin(turn) + y * Math.cos(turn), z: p.z, turn: p.turn + way > 360 ? p.turn + way - 360 : p.turn + way } }, added("piece")); };
    return [[thing ? el("button", { class: "primary", onclick: () => add(PLACES[thing.what][0], true) }, `At ${thing.name}`) : null, thing ? el("p", { class: "help" }, "Or in the middle of the view:") : null,
      el("div", { class: "pick-grid" }, data.poses.map((one) => el("button", { onclick: () => add(one.pose) }, one.label))), el("p", { class: "help" }, thing ? "" : "Select a drum kit, a keyboard, a piano, a lectern, a chair or a mixing desk first to put somebody at it. Clothes and skin tone are set afterwards."), told], [el("button", { onclick: close }, "Cancel")]];
  });
  // What a band, a speaker and a crew bring on. It stays open: a stage needs several.
  const gearDialog = () => dialog("Add Band and Stage Gear", (close) => {
    const groups = [...new Set(data.kinds.map((entry) => entry.group).filter(Boolean))], told = el("div");
    const add = (entry) => busy(null, async () => { await addPiece(entry.kind); put(told, notice(`${capital(entry.label)} added.`, "ok")); }, told);
    return [[groups.map((group) => [el("h4", {}, group), el("div", { class: "pick-grid" }, data.kinds.filter((entry) => entry.group === group).map((entry) => el("button", { onclick: add(entry) }, capital(entry.label))))]), told],
      [el("button", { class: "primary", onclick: close }, "Done")]];
  }, { wide: true });
  // Truss as it is hired: a make's profile, a length, and as many as are wanted, one behind the other.
  const trussDialog = () => dialog("Add Truss", (close) => {
    const PROFILES = [["truss|290", "Box truss, 29 cm"], ["truss|305", "Box truss, 30.5 cm (12 in)"], ["truss|400", "Box truss, 40 cm"], ["truss|520", "Box truss, 52 cm (20.5 in)"], ["triangle|290", "Triangle truss, 29 cm"], ["triangle|220", "Triangle truss, 22 cm"], ["pipe|48", "Pipe, 48 mm"]];
    const told = el("div"), profile = el("select", { "aria-label": "Truss type", class: "wide", autofocus: true }, PROFILES.map(([value, text]) => el("option", { value }, text)));
    const lengths = el("datalist", { id: "stage-truss-lengths" }, (Lengths.feet ? [5, 8, 10, 20, 30, 40, 50, 60].map((feet) => feet * 0.3048) : [1, 2, 3, 4, 6, 8, 9, 10, 12, 15, 18]).map((value) => el("option", { value: L(value) })));
    const length = small("Length", L(Lengths.feet ? 12.192 : 12), { list: "stage-truss-lengths" }), height = small("Height of its underside", L(Lengths.feet ? 6.096 : 6)), count = small("Quantity", 1, { inputmode: "numeric" }), apart = small("Distance between them", L(Lengths.feet ? 3.048 : 3));
    const named = el("input", { type: "text", class: "wide", "aria-label": "Name", placeholder: "Front Truss", autocomplete: "off" });
    const between = labelled(`Apart, Upstage (${U()})`, apart);
    const swap = () => { between.hidden = !(Number(count.value) > 1); };
    count.addEventListener("input", swap);
    swap();
    const go = el("button", { class: "primary" }, "Add Truss");
    go.addEventListener("click", busy(go, async () => {
      const [kind, side] = profile.value.split("|"), many = Math.round(read(count, "Quantity", 1, 50)), width = mm(readLength(length, "Length", 0.1, 100)), z = mm(readLength(height, "Height", -20, 200)), gap = mm(readLength(apart, "Distance", 0, 100)), stem = named.value.trim(), [x, y] = here(), made = [];
      close();
      for (let n = 0; n < many; n += 1) {
        await change("/api/piece/add", { kind, changes: Object.assign({ x, y: (drawer && ["plan", "orbit"].includes(drawer.view.mode) ? y : 0) + n * gap, z, width, depth: Number(side), height: Number(side) }, stem ? { name: many > 1 ? `${stem} ${n + 1}` : stem } : {}) }, (answer) => { made.push(`piece|${answer.added}`); });
      }
      choose(made, false);
    }, told));
    return [[labelled("Type", profile), lengths, el("div", { class: "grid2" }, labelled(`Length (${U()})`, length), labelled(`Height, Underside (${U()})`, height)), el("div", { class: "grid2" }, labelled("Quantity", count), between), labelled("Name", named),
      el("p", { class: "help" }, "Afterwards draw it out by its ends, rotate it by the rings, and hang fixtures on it: select them and choose it under Hang On."), told], [el("button", { onclick: close }, "Cancel"), go]];
  });
  const addItems = () => {
    const kinds = data.kinds.filter((entry) => entry.kind !== "model"), label = (kind) => capital((kinds.find((entry) => entry.kind === kind) || { label: kind }).label);
    return [
      { label: "Fixtures…", hint: "From your fixture library, in a row or on a truss", run: addFixtures },
      { label: "LED Wall…", hint: "By its panels, or as one screen", run: () => wallDialog() }, "-",
      { label: "Truss or Pipe…", hint: "By its type and length, one or several", run: trussDialog },
      ...["corner", "circle", "boom"].map((kind) => ({ label: label(kind), run: () => addPiece(kind) })), "-",
      { label: "Person…", hint: "Speaking, singing, playing; at the drums or lectern selected", run: personDialog }, { label: "Band and Stage Gear…", hint: "Drums, piano, amps, lectern, line arrays, barriers", run: gearDialog }, "-",
      ...kinds.filter((entry) => !RIGGING.includes(entry.kind) && !entry.group && entry.kind !== "person").map((entry) => entry.kind === "rail" ? { label: capital(entry.label), hint: "On the edge of the deck selected", run: addRail } : { label: capital(entry.label), run: () => addPiece(entry.kind) }),
      ...data.models.slice(0, 12).map((file) => ({ label: file, hint: "3D model from your library", run: () => addPiece("model", { file }) })), "-",
      { label: "Projector", run: () => { const [x] = here(); change("/api/projector/add", { projector: { x } }, added("projector")); } },
      { label: "Focus Point", run: () => { const [x, y] = here(); let n = 1; while (items.some((item) => item.kind === "focus" && item.name === `Focus ${n}`)) n += 1; change("/api/focus/add", { point: `Focus ${n}`, place: [x, y, 1600] }, (answer) => { if (answer.added) chosen = new Set([`focus|${answer.added}`]); }); } },
    ];
  };
  const small = (label, value, more = {}) => el("input", Object.assign({ type: "text", "aria-label": label, value: String(value), autocomplete: "off", inputmode: "decimal" }, more));
  const read = (box, what, low, high) => { const value = Number(box.value.trim().replace(",", ".")); if (!box.value.trim() || !Number.isFinite(value) || value < low || value > high) throw new Error(`${what} is a number from ${low} to ${high}.`); return value; };
  const readLength = (box, what, low, high) => { const value = Lengths.read(box.value); if (!Number.isFinite(value) || value < low || value > high) throw new Error(`${what} is a length from ${Lengths.say(low)} to ${Lengths.say(high)}, such as ${Lengths.feet ? "12' 6\"" : "3.5"}.`); return value; };
  const L = (m) => Lengths.field(m), U = () => Lengths.unit();
  const labelled = (text, control) => el("label", { class: "field" }, el("span", {}, text), control);

  const wallDialog = () => dialog("Add LED Wall", (close) => {
    const told = el("div");
    const PANELS = [["500x500", "500 × 500 mm"], ["500x1000", "500 × 1000 mm"], ["600x600", "600 × 600 mm"], ["600x337.5", "600 × 337.5 mm"], ["1000x1000", "1000 × 1000 mm"], ["", "Other…"]];
    const kind = el("select", { "aria-label": "Panel", class: "wide", autofocus: true }, PANELS.map(([value, text]) => el("option", { value }, text)));
    const pw = small("Panel width, millimetres", 500), ph = small("Panel height, millimetres", 500), columns = small("Columns", 8, { inputmode: "numeric" }), rows = small("Rows", 5, { inputmode: "numeric" });
    const named = el("input", { type: "text", class: "wide", "aria-label": "Name", placeholder: "Upstage Wall", autocomplete: "off" });
    const foot = small("Height above the floor", L(Lengths.feet ? 0.9144 : 1)), curve = small("Curve, degrees in all", 0), size = el("p", { class: "help" });
    const own = el("div", { class: "grid2" }, labelled("Panel Width (mm)", pw), labelled("Panel Height (mm)", ph));
    const measure = () => { const [w, h] = kind.value ? kind.value.split("x").map(Number) : [Number(pw.value), Number(ph.value)], c = Number(columns.value), r = Number(rows.value); own.hidden = !!kind.value; size.textContent = w > 0 && h > 0 && c > 0 && r > 0 ? `${say2(w * c / 1000)} wide, ${say2(h * r / 1000)} high, ${plural(c * r, "panel")}.` : ""; };
    for (const box of [kind, pw, ph, columns, rows]) box.addEventListener("input", measure);
    measure();
    const go = el("button", { class: "primary" }, "Add LED Wall");
    go.addEventListener("click", busy(go, async () => {
      const [w, h] = kind.value ? kind.value.split("x").map(Number) : [read(pw, "Panel width", 50, 5000), read(ph, "Panel height", 50, 5000)];
      const c = Math.round(read(columns, "Columns", 1, 400)), r = Math.round(read(rows, "Rows", 1, 400)), z = mm(readLength(foot, "Height above the floor", -50, 200)), bent = read(curve, "Curve", -350, 350);
      const [x, y] = here(), screen = { width: w * c, height: h * r, panel: [w, h], curve: bent, x, y: drawer && ["plan", "orbit"].includes(drawer.view.mode) ? y : 5000, z };
      if (named.value.trim()) screen.name = named.value.trim();
      close();
      await change("/api/screen/add", { screen }, added("screen"));
    }, told));
    return [[labelled("Name", named), el("div", { class: "grid3" }, labelled("Panel", kind), labelled("Columns", columns), labelled("Rows", rows)), own, el("div", { class: "grid2" }, labelled(`Bottom Edge above Floor (${U()})`, foot), labelled("Curve (°)", curve)), size,
      el("p", { class: "help" }, "A curve above 0 brings its ends toward the audience, below 0 away. It shows the test pattern until you choose what it shows. For a wall that the console drives as fixtures, add its panels as fixtures instead."), told],
      [el("button", { onclick: close }, "Cancel"), go]];
  });

  // Truss to hang things on: the middle line of each, its underside, and which way it runs.
  const runs = () => {
    // Sections that carry on from one another in a straight line, at one height, are one length of truss.
    const out = [];
    for (const run of lengths()) {
      let now = run;
      for (let n = out.length - 1; n >= 0; n -= 1) {
        const other = out[n], unit = times(sub(now.to, now.from), 1 / now.length);
        const ends = [other.from, other.to].map((p) => { const away = sub(p, now.from), t = dot(away, unit); return { p, t, off: long(sub(away, times(unit, t))) }; });
        if (now.raked || other.raked || Math.abs(now.foot - other.foot) > 0.05 || ends.some((end) => end.off > 0.06)) continue;
        const [low, high] = [Math.min(ends[0].t, ends[1].t), Math.max(ends[0].t, ends[1].t)];
        if (low > now.length + 0.08 || high < -0.08) continue;
        const from = Math.min(0, low), to = Math.max(now.length, high);
        now = { items: [...now.items, ...other.items], from: add(now.from, times(unit, from)), to: add(now.from, times(unit, to)), foot: Math.min(now.foot, other.foot), length: to - from, turn: now.turn, level: true };
        out.splice(n, 1);
      }
      out.push(now);
    }
    for (const run of out) {    // read from the audience's left to right, or from the house upstage
      const way = sub(run.to, run.from);
      if (way[0] < -0.01 * run.length || (Math.abs(way[0]) <= 0.01 * run.length && way[1] < 0)) [run.from, run.to] = [run.to, run.from];
      run.turn = Math.atan2(run.to[1] - run.from[1], run.to[0] - run.from[0]) * 180 / Math.PI;
    }
    return out.filter((run) => run.length > 0.5).sort((a, b) => nameOf(a.items[0]).localeCompare(nameOf(b.items[0]), undefined, { numeric: true }));
  };
  const lengths = () => items.filter((item) => isRigging(item) && !["circle", "corner", "boom"].includes(item.what)).map((item) => {
    const [low, high] = ownBox(item), scale = [0, 1, 2].map((k) => long(column(item.m, k)));
    const sizes = [0, 1, 2].map((k) => (high[k] - low[k]) * scale[k]), axis = sizes[0] >= sizes[1] ? 0 : 1;
    const middle = times(add(low, high), 0.5), from = middle.slice(), to = middle.slice();
    from[axis] = low[axis]; to[axis] = high[axis];
    const a = through(item.m, from), b = through(item.m, to), way = sub(b, a);
    return { items: [item], from: a, to: b, foot: boxOf(item)[0][2], length: long(way), turn: 0, raked: Math.abs(way[2]) > 0.01 * long(way), under: sizes[2] / 2 / Math.max(0.2, Math.hypot(way[0], way[1]) / (long(way) || 1)), level: Math.abs(way[2]) < 0.94 * long(way) && sizes[2] < sizes[axis] };
  }).filter((run) => run.length > 0.3 && run.level);
  const hangOn = (uuids, run) => {
    const count = uuids.length, spacing = run.length / count, unit = times(sub(run.to, run.from), 1 / run.length), first = add(run.from, times(unit, spacing / 2));
    // Those that stood on the floor, upside down to the rig, hang the right way up.
    const stood = uuids.filter((id) => { const item = byKey.get(`fixture|${id}`); return item && item.m[10] < 0; });
    if (stood.length) change("/api/show/set", { uuids: stood, changes: { rx: 0, ry: 0 } });
    return change("/api/show/set", { uuids, changes: { x: mm(first[0]), y: mm(first[1]), z: mm(run.raked ? first[2] - run.under : run.foot), stepx: mm(unit[0] * spacing), stepy: mm(unit[1] * spacing), ...(run.raked ? { stepz: mm(unit[2] * spacing) } : {}), rz: Math.round(run.turn * 100) / 100 } });
  };
  const rowOf = (uuids, spacing, z) => { const [x, y] = here(); return change("/api/show/set", { uuids, changes: { x: x - mm(spacing) * (uuids.length - 1) / 2, y, z: mm(z), stepx: mm(spacing) } }); };
  const runPicker = (first) => { const all = runs(); return [all, el("select", { "aria-label": "Position", class: "wide" }, first ? el("option", { value: "" }, first) : null, all.map((run, n) => el("option", { value: String(n), selected: run.items.some((item) => chosen.has(item.key)) }, `${nameOf(run.items[0])} (${say2(run.length)}, ${say2(run.foot)} high)`)))]; };

  async function addFixtures() {
    let types;
    try { types = await libraryTypes(); } catch (error) { say(error.message, "error"); return; }
    dialog("Add Fixtures", (close) => {
      if (!types.length) return [el("p", { class: "muted" }, "Your fixture library is empty. Download fixture types under Fixture Library, or drop GDTF files on this window."), [el("button", { onclick: close }, "Close")]];
      // Patched and numbered from the next that is free: a universe of their own, the IDs going on.
      const next = (key, most) => { const used = items.filter((item) => item.kind === "fixture").map((item) => Number(item[key])).filter((value) => Number.isInteger(value) && value > 0 && value < most); return used.length ? Math.max(...used) + 1 : 1; };
      const told = el("div");
      const type = el("select", { "aria-label": "Fixture type", class: "wide", autofocus: true }, types.map((entry) => el("option", { value: entry.file }, typeName(entry.file))));
      const mode = el("select", { "aria-label": "Mode", class: "wide" });
      const modes = () => mode.replaceChildren(...types.find((entry) => entry.file === type.value).modes.map((entry) => el("option", { value: entry.name }, `${entry.name} (${plural(entry.footprint, "slot")})`)));
      type.addEventListener("change", modes);
      modes();
      const count = small("Quantity", 6, { inputmode: "numeric" }), universe = small("Universe", next("universe", 32767), { inputmode: "numeric" }), address = small("Start address", 1, { inputmode: "numeric" }), firstId = small("First fixture ID", next("number", 999999), { inputmode: "numeric" });
      const [all, on] = runPicker("In a row, at the centre of the view");
      on.children[0].after(el("option", { value: "wall" }, "As a wall of panels, facing the house"));
      const spacing = small("Spacing", L(Lengths.feet ? 0.9144 : 1)), height = small("Height", L(0));
      const row = el("div", { class: "grid2" }, labelled(`Spacing (${U()})`, spacing), labelled(`Height (${U()})`, height));
      const across = small("Columns", 8, { inputmode: "numeric" }), down = small("Rows", 4, { inputmode: "numeric" }), pw = small("Panel width, millimetres", 500), ph = small("Panel height, millimetres", 500), foot = small("Bottom edge above the floor", L(Lengths.feet ? 0.9144 : 1));
      const wall = el("div", { class: "grid4" }, labelled("Columns", across), labelled("Rows", down), labelled("Width (mm)", pw), labelled("Height (mm)", ph), labelled(`Bottom (${U()})`, foot));
      const many = labelled("Quantity", count);
      const swap = () => { row.hidden = on.value !== ""; wall.hidden = on.value !== "wall"; many.hidden = on.value === "wall"; };
      on.addEventListener("change", swap);
      swap();
      const go = el("button", { class: "primary" }, "Add Fixtures");
      go.addEventListener("click", busy(go, async () => {
        const body = { fixture: type.value, mode: mode.value, count: Math.round(read(count, "Quantity", 1, 512)), universe: Math.round(read(universe, "Universe", 0, 32767)), address: Math.round(read(address, "Start Address", 1, 512)), first_id: Math.round(read(firstId, "First Fixture ID", 0, 999999)) };
        const apart = readLength(spacing, "Spacing", 0, 100), z = readLength(height, "Height", -50, 200), run = on.value === "" || on.value === "wall" ? null : all[Number(on.value)];
        const grid = on.value !== "wall" ? null : { columns: Math.round(read(across, "Columns", 1, 100)), rows: Math.round(read(down, "Rows", 1, 100)), w: read(pw, "Panel width", 50, 5000), h: read(ph, "Panel height", 50, 5000), foot: mm(readLength(foot, "Bottom edge", -50, 200)) };
        if (grid) { body.count = grid.columns * grid.rows; if (body.count > 512) throw new Error("At most 512 fixtures at a time."); }
        const answer = await api("/api/show/add", { json: { name, ...body } });
        close();
        chosen = new Set(answer.added.map((uuid) => `fixture|${uuid}`));
        if (grid) {    // row by row from the top left, each panel's light toward the house
          const [x, y] = here();
          for (let r = 0; r < grid.rows; r += 1) {
            await change("/api/show/set", { uuids: answer.added.slice(r * grid.columns, (r + 1) * grid.columns), changes: { x: x - grid.w * (grid.columns - 1) / 2, y, z: grid.foot + grid.h * (grid.rows - r - 0.5), stepx: grid.w, rx: -90, ry: 0, rz: 0 } });
          }
        } else await (run ? hangOn(answer.added, run) : rowOf(answer.added, apart, z));
      }, told));
      return [[labelled("Fixture Type", type), el("div", { class: "grid2" }, labelled("Mode", mode), many), labelled("Position", on), row, wall,
        el("div", { class: "grid3" }, labelled("Universe", universe), labelled("Start Address", address), labelled("First Fixture ID", firstId)),
        el("p", { class: "help" }, "The next free universe and ID. Universe 0 leaves them unpatched, ID 0 unnumbered."), told], [el("button", { onclick: close }, "Cancel"), go]];
    });
  }

  // --------------------------------------------------------------------------- beside the stage: what is selected
  const drawSide = () => { drawInspector(); drawList(); };
  const TITLES = { fixture: "Fixture", object: "MVR Scenery", piece: "Set Piece", screen: "Screen", projector: "Projector", focus: "Focus Point" };
  let later = false;
  const drawInspector = () => {
    if (!data) return;
    if (inspector.querySelector("[aria-expanded='true']")) {    // a menu of it is open: drawn once that is closed
      if (!later) { later = true; released().then(() => { later = false; if (!disposed) drawInspector(); }); }
      return;
    }
    if (inspector.contains(document.activeElement) && document.activeElement.tagName === "INPUT" && document.activeElement.dataset.typing) return;    // being typed in: drawn once it is left
    const some = picked();
    if (loose.size) return drawLoose();
    if (!some.length) {
      put(inspector, el("div", { class: "card-body" }, el("div", { class: "placeholder" }, icon("pointer"), el("b", {}, "Nothing selected"),
        el("p", { class: "help" }, "Click something on the stage or in the list; drag over several to select them. Drag to move, use the rings to rotate and the squares to size."),
        el("p", { class: "help" }, "To move around, take the hand (H) and drag, or drag the cube in the corner to turn the view. Scroll to zoom. F frames everything."))));
      return;
    }
    const one = some.length === 1 ? some[0] : null;
    // A field that is saved when it is left.
    const number = (label, value, send, what, low = -500, high = 500) => {
      const box = small(`${label}${one ? ` of ${nameOf(one)}` : ""}`, value);
      box.addEventListener("input", () => { box.dataset.typing = "1"; });
      box.addEventListener("change", () => { delete box.dataset.typing; try { send(read(box, what || label, low, high)); } catch (error) { say(error.message, "error"); box.value = value; } });
      return labelled(label, box);
    };
    const length = (label, value, send, what, low = -500, high = 500) => {    // in metres, shown and typed as lengths are
      const box = small(`${label}${one ? ` of ${nameOf(one)}` : ""}`, L(value), { inputmode: "text" });
      box.addEventListener("input", () => { box.dataset.typing = "1"; });
      box.addEventListener("change", () => { delete box.dataset.typing; try { send(readLength(box, what || label, low, high)); } catch (error) { say(error.message, "error"); box.value = L(value); } });
      return labelled(label, box);
    };
    const text = (label, value, send) => { const box = el("input", { type: "text", "aria-label": label, value, autocomplete: "off" }); box.addEventListener("input", () => { box.dataset.typing = "1"; }); box.addEventListener("change", () => { delete box.dataset.typing; send(box.value.trim()); }); return labelled(label, box); };
    // The light of fixtures that are selected, while a look is built.
    const lightBlock = () => {
      const lit = lamps();
      if (!building || !lit.length) return null;
      const shared = (key) => { const first = (building.asked[lit[0].id] || {})[key]; return lit.every((item) => JSON.stringify((building.asked[item.id] || {})[key]) === JSON.stringify(first)) ? first : undefined; };
      const slide = (label, key, low, high, scale, unit, usual) => {
        const now = shared(key), box = el("input", { type: "range", min: String(low), max: String(high), step: "1", value: String(now === undefined ? usual : now / scale), "aria-label": label }), told = el("output", {}, now === undefined ? "—" : `${Math.round(now / scale)}${unit}`);
        box.addEventListener("input", () => { told.textContent = `${box.value}${unit}`; ask({ [key]: Number(box.value) * scale }); });
        return el("label", { class: "field slide" }, el("span", {}, label, told), box);
      };
      const linear = (hex) => [1, 3, 5].map((at) => Math.pow(parseInt(hex.slice(at, at + 2), 16) / 255, 2.2)), colour = shared("color");
      const paint = (hex) => { ask(Object.assign({ color: linear(hex) }, shared("dimmer") === undefined ? { dimmer: 1 } : {})); drawInspector(); };
      const COLOURS = [["White", "#ffffff"], ["Warm White", "#ffd9a0"], ["Amber", "#ff9a00"], ["Orange", "#ff5a00"], ["Red", "#ff0000"], ["Pink", "#ff4fa0"], ["Magenta", "#ff00ff"], ["Lavender", "#a070ff"], ["Congo Blue", "#2a00ff"], ["Blue", "#0030ff"], ["Light Blue", "#50b0ff"], ["Cyan", "#00ffff"], ["Green", "#00ff00"], ["Yellow", "#ffff00"]];
      const own = el("input", { type: "color", value: "#ffffff", title: "Any colour", "aria-label": "Any colour" });
      own.addEventListener("change", () => paint(own.value));
      const swatches = COLOURS.map(([label, hex]) => { const node = el("button", { class: "swatch", title: label, "aria-label": label, onclick: () => paint(hex) }); node.style.background = hex; if (colour && JSON.stringify(colour) === JSON.stringify(linear(hex))) node.classList.add("on"); return node; });
      const gobo = el("select", { "aria-label": "Gobo", onchange: (event) => { ask({ gobo: Number(event.target.value) }); drawInspector(); } }, el("option", { value: "1" }, "Open"), [...Array(9)].map((_, n) => el("option", { value: String(n + 2), selected: shared("gobo") === n + 2 }, `Gobo ${n + 1}`)));
      return el("div", { class: "light-block" }, el("h4", {}, "Light"), slide("Intensity", "dimmer", 0, 100, 0.01, "%", 0),
        el("div", { class: "swatches" }, swatches, own), slide("Zoom", "zoom", 2, 70, 1, "°", 20), (shared("gobo") || 1) > 1 ? slide("Gobo Rotation", "goboturn", -180, 180, 1, "°", 0) : null,
        el("div", { class: "fields tight" }, el("button", { class: aiming ? "on-mark" : "", "aria-pressed": String(aiming), title: "Then click or drag on the stage: the light follows (A)", onclick: () => aimMode(!aiming) }, aiming ? "Aiming: Click on the Stage" : "Aim…"), field2("Gobo", gobo), el("button", { class: "subtle", title: "Back to how it rests, dark", onclick: () => { ask({}, true); drawInspector(); } }, "Clear")),
        el("div", { class: "positions", role: "group", "aria-label": "Positions" }, POSITIONS.map(([label, title, way]) => el("button", { class: "small", title, onclick: () => point(way) }, label))),
        el("details", { open: kept.moreLight, ontoggle: (event) => { kept.moreLight = event.target.open; } }, el("summary", {}, "Frost, Iris and Prism"),
          slide("Frost", "frost", 0, 100, 0.01, "%", 0), slide("Iris", "iris", 0, 100, 0.01, "%", 100),
          el("label", { class: "check small-text" }, el("input", { type: "checkbox", checked: (shared("prism") || 0) > 0, onchange: (event) => ask({ prism: event.target.checked ? 1 : 0 }) }), "Prism")));
    };
    const field2 = (label, control) => el("label", { class: "beside" }, el("span", {}, label), control);
    // What hangs on truss that is selected, and how heavy it is.
    const load = () => {
      const rigging = some.filter(isRigging);
      if (!rigging.length || rigging.length !== some.length) return null;
      const was = kept.carry;
      kept.carry = true;
      const hung = withHung(rigging).filter((item) => item.kind === "fixture");
      kept.carry = was;
      if (!hung.length) return null;
      const kg = hung.reduce((sum, item) => sum + (item.weight || 0), 0), watts = hung.reduce((sum, item) => sum + (item.power || 0), 0), silent = hung.filter((item) => !item.weight).length;
      const run = runs().find((one) => one.items.some((item) => rigging.includes(item)) && rigging.every((item) => one.items.includes(item))), whole = run && run.items.length === rigging.length ? run.length : null;
      const heavy = (value) => Lengths.feet ? `${(value * 2.2046226).toFixed(0)} lb` : `${value.toFixed(value < 100 ? 1 : 0)} kg`;
      return el("div", {}, el("h4", {}, "Hanging Here"), el("p", { class: "load" }, `${plural(hung.length, "fixture")}, ${heavy(kg)}${whole ? ` (${Lengths.feet ? `${(kg * 2.2046226 / (whole / 0.3048)).toFixed(1)} lb per ft` : `${(kg / whole).toFixed(1)} kg per m`})` : ""}, ${watts >= 1000 ? `${(watts / 1000).toFixed(1)} kW` : `${watts.toFixed(0)} W`}. `,
        el("button", { class: "link", onclick: () => choose(hung.map((item) => item.key), false) }, "Select Them")),
        el("p", { class: "help" }, `The fixtures' own weight, without clamps, cable or truss${silent ? `; ${silent} of them state none` : ""}.`));
    };
    const toTab = (tab, label) => el("button", { class: "link", onclick: () => {
      if (tab === "patch") { const patch = patchKept[name] = patchKept[name] || newPatchKept(); patch.ticked = new Set(some.filter((item) => item.kind === "fixture").map((item) => item.id)); }
      go("show", { tab });
    } }, label);
    const panels = some.every((item) => item.kind === "fixture") && some.every((item) => { const [low, high] = ownBox(item), sizes = [0, 1, 2].map((k) => high[k] - low[k]).sort((a, b) => a - b); return sizes[0] < sizes[1] * 0.5 && sizes[1] > 0.15; });    // flat things: LED panels, perhaps
    const actions = el("div", { class: "button-row" },
      some.every(copyable) ? el("button", { title: `${onMac() ? "⌘" : "Ctrl+"}D`, onclick: duplicate }, icon("copy"), "Duplicate") : null,
      menuButton("Arrange", some.length < 2 ? [
        { label: "Duplicate Mirrored", hint: "On the other side of the centre line", disabled: !some.every(copyable), run: () => duplicate(true) },
        panels ? { label: "Show Pictures on This Panel", hint: "Puts a screen in its place", run: () => screenOver(some) } : null,
        one.kind === "fixture" ? { label: "Select All of This Type", run: () => choose(shown.filter((item) => item.type === one.type).map((item) => item.key), false) } : null] : [
        { label: "Duplicate Mirrored", hint: "On the other side of the centre line", disabled: !some.every(copyable), run: () => duplicate(true) },
        panels ? { label: "Show Pictures on These Panels", hint: "Puts a screen in the place of the LED wall", run: () => screenOver(some) } : null, "-",
        { label: "Line Up Left to Right", hint: "All at the first one's X", run: () => lineUp(0) }, { label: "Line Up Upstage", hint: "All at the first one's Y", run: () => lineUp(1) }, { label: "Same Height", hint: "All at the first one's Z", run: () => lineUp(2) }], { wide: true }),
      some.length < 2 ? null : menuButton("Distribute", [["Across the Stage", "Evenly from left to right", 0], ["Upstage", "Evenly from front to back", 1], ["In Height", "Evenly from the lowest to the highest", 2], ["Along a Straight Line", "Evenly from one end to the other, also on an angled or sloped truss", null]].map(([label, hint, axis]) =>
        ({ label, hint, disabled: some.filter(movable).length < 3, run: () => spread(axis) })), { wide: true, title: some.filter(movable).length < 3 ? "Select three or more things to space them out evenly" : "Spaces what is selected evenly; the two at the ends stay where they are" }),
      one && connected(one).length > 1 ? el("button", { title: "Everything of its kind that touches it: an LED wall, a run of truss (double-click)", onclick: () => choose(connected(one).map((item) => item.key), false) }, "Select Connected") : null,
      el("button", { class: "danger", title: "Delete", onclick: remove }, icon("trash"), "Remove"));
    const body = [];
    if (one) {
      const at3 = one.m.slice(12, 15), turn = angles(one.m), three = (labels, make) => el("div", { class: "grid3" }, labels.map(make));
      const position = (send) => [el("h4", {}, `Position (${U()})`), three(["X", "Y", "Z"], (label, k) => length(label, at3[k], (value) => send("xyz"[k], mm(value))))];
      const setter = (path) => (changes) => change(path, { id: one.id, changes });
      if (one.kind === "fixture") {
        const send = (changes) => change("/api/show/set", { uuids: [one.id], changes });
        body.push(el("div", { class: "sub" }, `${typeName(one.type)}${one.universe > 0 ? `  ·  ${one.universe}.${String(one.address).padStart(3, "0")}` : "  ·  not patched"}`),
          position((axis, value) => send({ [axis]: value })), el("h4", {}, "Rotation (°)"), three(["X", "Y", "Z"], (label, k) => number(label, turn[k], (value) => send({ [`r${"xyz"[k]}`]: value }), `Rotation ${label}`, -360, 360)));
        const [all, on] = runPicker("Choose a truss or pipe…");
        if (all.length) { on.addEventListener("change", () => { if (on.value !== "") hangOn([one.id], all[Number(on.value)]); }); body.push(labelled("Hang on", on)); }
        if (one.moved && !one.added) actions.prepend(el("button", { onclick: () => send({ reset: "place" }) }, "Reset Position"));
        body.push(el("p", { class: "help" }, toTab("patch", "Edit its patch, mode, type and more on the Patch tab")));
      } else if (one.kind === "piece") {
        const send = setter("/api/piece/set"), sizes = measuresOf(one.what);
        body.push(text("Name", one.name, (value) => send({ name: value })),
          sizes.length ? [el("h4", {}, `Size (${U()})`), el("div", { class: "grid3" }, sizes.map(([key, label]) => length(label, one.piece[key] / 1000, (value) => send({ [key]: mm(value) }), label, 0.001, 100)))] : null,
          position((axis, value) => send({ [axis]: value })), el("h4", {}, "Rotation (°)"), three(["X", "Y", "Z"], (label, k) => number(label, degrees(one.piece[["rx", "ry", "turn"][k]] || 0), (value) => send({ [["rx", "ry", "turn"][k]]: value }), `Rotation ${label}`, -360, 360)),
          one.piece.rx || one.piece.ry ? el("p", { class: "help" }, el("button", { class: "link", onclick: () => send({ rx: 0, ry: 0 }) }, "Stand it upright")) : null,
          el("div", { class: "grid3" }, one.what === "mirror" ? number("Tilt (°)", degrees(one.piece.tilt), (value) => send({ tilt: value }), "Tilt", -90, 90) : one.what === "ball" ? number("Speed (rpm)", degrees(one.piece.spin), (value) => send({ spin: value }), "Speed", -60, 60) : null));
        const choice = (label, key, options) => { const box = el("select", { "aria-label": label }, options.map(([value, words]) => el("option", { selected: (one.piece[key] ?? options[0][0]) === value }, words))); box.addEventListener("change", () => send({ [key]: options[box.selectedIndex][0] })); return labelled(label, box); };
        const tone = (value) => value ? `Clothed, Skin Tone ${value}` : "Plain Figure";
        if (one.what === "person") body.push(el("div", { class: "grid2" }, one.piece.skin ? choice("Pose", "pose", data.poses.map((each) => [each.pose, each.label])) : null, choice("Figure", "skin", [0, 1, 2, 3, 4, 5, 6].map((value) => [value, tone(value)]))));
        const looks = [one.what === "drape" && !one.piece.picture ? choice("Folds", "fullness", FULLNESS.some(([value]) => value === one.piece.fullness) ? FULLNESS : [...FULLNESS, [one.piece.fullness, `${Math.round(one.piece.fullness * 100)}%`]]) : null,
          one.what === "deck" ? choice("Underneath", "legs", UNDER) : null, ["model", "mirror", "ball"].includes(one.what) ? null : choice("Finish", "finish", FINISHES)].filter(Boolean);
        if (looks.length) body.push(el("div", { class: "grid2" }, looks));
        if (["person", "box", "deck", "model"].includes(one.what) && !one.piece.tracker) {
          const walk = one.piece.walk, set = (changes) => send({ walk: Object.assign({}, walk, changes) });
          if (walking && walking.item.id === one.id) body.push(el("h4", {}, "Path"), el("p", { class: "help" }, `Click on the stage where ${one.name} goes next. ${walking.points.length ? `${plural(walking.points.length, "point")} so far; Delete takes the last one back.` : ""}`),
            el("div", { class: "fields tight" }, el("button", { class: "primary", disabled: !walking.points.length, title: "Enter", onclick: () => walkMode(null, true) }, "Finish Path"), el("button", { title: "Escape", onclick: () => walkMode(null) }, "Cancel")));
          else body.push(el("h4", {}, "Path"), walk ? [el("div", { class: "grid2" }, length(Lengths.feet ? "Speed (ft/s)" : "Speed (m/s)", walk.speed / 1000, (value) => set({ speed: mm(value) }), "Speed", 0.05, 10), number("Rest (s)", String(walk.rest), (value) => set({ rest: value }), "Rest at each point", 0, 3600)),
              el("div", { class: "seg", role: "group", "aria-label": "Which way" }, [[false, "There and Back"], [true, "Round"]].map(([value, label]) => el("button", { class: walk.round === value ? "on" : "", "aria-pressed": String(walk.round === value), onclick: () => set({ round: value }) }, label))),
              el("div", { class: "fields tight" }, el("button", { onclick: () => walkMode(one) }, "Draw Again…"), el("button", { class: "subtle", onclick: () => send({ walk: null }) }, "Remove Path"))]
            : el("p", { class: "help" }, el("button", { onclick: () => walkMode(one) }, one.what === "person" ? "Draw a Walk…" : "Draw a Path…"), " Moves along it while the show is watched; cameras can follow."));
        }
        body.push(el("p", { class: "help" }, toTab("pieces", "Colour, picture, tracker and more on the Set Pieces tab")));
      } else if (one.kind === "screen" && one.added) {
        const send = setter("/api/screen/set"), screen = one.screen, stands = screen.replaces.length > 0;
        body.push(text("Name", one.name, (value) => send({ name: value })));
        if (stands) body.push(el("p", { class: "help" }, `In the place of ${plural(screen.replaces.length, "fixture")}, and as large as they are. Moving it moves them.`));
        else {
          if (screen.panel) body.push(el("h4", {}, "Panels"), el("div", { class: "grid2" }, number("Columns", Math.round(screen.width / screen.panel[0]), (value) => send({ width: Math.round(value) * screen.panel[0] }), "Columns", 1, 400), number("Rows", Math.round(screen.height / screen.panel[1]), (value) => send({ height: Math.round(value) * screen.panel[1] }), "Rows", 1, 400),
            number("Panel Width (mm)", screen.panel[0], (value) => send({ panel: [value, screen.panel[1]], width: Math.round(screen.width / screen.panel[0]) * value }), "Panel width", 50, 5000), number("Panel Height (mm)", screen.panel[1], (value) => send({ panel: [screen.panel[0], value], height: Math.round(screen.height / screen.panel[1]) * value }), "Panel height", 50, 5000)),
            el("p", { class: "help" }, `${say2(screen.width / 1000)} wide, ${say2(screen.height / 1000)} high. `, el("button", { class: "link", onclick: () => send({ panel: null }) }, "Size it freely")));
          else body.push(el("h4", {}, `Size (${U()})`), el("div", { class: "grid3" }, length("Width", screen.width / 1000, (value) => send({ width: mm(value) }), "Width", 0.1, 100), length("Height", screen.height / 1000, (value) => send({ height: mm(value) }), "Height", 0.1, 100)),
            el("p", { class: "help" }, el("button", { class: "link", onclick: () => send({ panel: [500, 500], width: Math.max(1, Math.round(screen.width / 500)) * 500, height: Math.max(1, Math.round(screen.height / 500)) * 500 }) }, "Build it from LED panels")));
          body.push(position((axis, value) => send({ [axis]: value })), el("h4", {}, "Rotation (°)"), three(["X", "Y", "Z"], (label, k) => number(label, turn[k], (value) => send({ rotation: turn.map((angle, n) => n === k ? value : angle) }), `Rotation ${label}`, -360, 360)),
            el("div", { class: "grid3" }, number("Curve (°)", degrees(screen.curve || 0), (value) => send({ curve: value }), "Curve", -350, 350)),
            el("p", { class: "help" }, screen.curve ? `Bent ${Math.abs(screen.curve)}° in all, ${screen.curve > 0 ? "its ends toward the audience" : "its ends away from the audience"}, a radius of ${say2(screen.width / 1000 / Math.abs(screen.curve * Math.PI / 180))}${screen.panel && screen.width / screen.panel[0] > 1 ? `, ${(Math.abs(screen.curve) / (screen.width / screen.panel[0] - 1)).toFixed(1)}° between panels` : ""}.` : "0 is flat. Above 0 the ends come toward the audience, below 0 they fall away; the width stays its length along the surface."));
        }
        body.push(screenShows(one, send), el("p", { class: "help" }, toTab("screens", "Crop, sections and streams on the Screens tab")));
      } else if (one.kind === "object" || one.kind === "screen") {
        const send = (changes) => change("/api/stage/object", { ids: [one.id], changes });
        body.push(el("div", { class: "sub" }, `From the MVR${one.class ? `, ${one.class}` : ""}${one.layer ? `, layer ${one.layer}` : ""}`));
        if (one.fixed) body.push(el("p", { class: "help" }, "The MVR gives several objects this same identity, so this one cannot be changed on its own."));
        else {
          const sizes = measures(one);
          body.push(sizes.length ? [el("h4", {}, `Size (${U()})`), el("div", { class: "grid3" }, sizes.map((measure) => length(measure.label, measure.value, (value) => send({ [measure.key]: value / measure.own }), measure.label, 0.001, 500)))] : null,
            position((axis, value) => send({ [axis]: value })), el("h4", {}, "Rotation (°)"), three(["X", "Y", "Z"], (label, k) => number(label, turn[k], (value) => send({ [`r${"xyz"[k]}`]: value }), `Rotation ${label}`, -360, 360)));
          if (one.moved) actions.prepend(el("button", { onclick: () => send({ reset: "place" }) }, "Reset to MVR"));
        }
        if (one.kind === "screen") body.push(screenShows(one, setter("/api/screen/set")), el("p", { class: "help" }, toTab("screens", "Crop, sections and streams on the Screens tab")));
      } else if (one.kind === "projector") {
        const send = setter("/api/projector/set"), projector = one.projector;
        body.push(text("Name", one.name, (value) => send({ name: value })), position((axis, value) => send({ [axis]: value })), el("div", { class: "grid4" }, number("Turn (°)", degrees(projector.turn), (value) => send({ turn: value }), "Turn", -360, 360), number("Tilt (°)", degrees(projector.tilt), (value) => send({ tilt: value }), "Tilt", -90, 90),
          number("Roll (°)", degrees(projector.roll), (value) => send({ roll: value }), "Roll", -180, 180), number("Throw", String(projector.throw), (value) => send({ throw: value }), "Throw ratio", 0.2, 10)), el("p", { class: "help" }, toTab("screens", "Picture, lens shift, soft edges and fitting to a screen on the Screens tab")));
      } else {
        const send = setter("/api/focus/set");
        body.push(text("Name", one.name, (value) => send({ name: value })), position((axis, value) => send({ [axis]: value })), el("p", { class: "help" }, "Fixtures are aimed at focus points on the Patch tab; the paperwork marks them."));
      }
    } else {
      const counts = {};
      for (const item of some) counts[item.kind] = (counts[item.kind] || 0) + 1;
      body.push(el("div", { class: "sub" }, Object.entries(counts).map(([kind, count]) => plural(count, TITLES[kind].toLowerCase(), kind === "object" ? "pieces of MVR scenery" : undefined).replace(/mvr/g, "MVR")).join(", ")));
      const by = ["X", "Y", "Z"].map((axis) => small(`Move by ${axis}`, "", { placeholder: "0" })), turned = small("Rotate by, degrees", "", { placeholder: "0" });
      const about = el("select", { "aria-label": "Rotate about" }, [["Z", "Z, Vertical"], ["X", "X, Across"], ["Y", "Y, Upstage"]].map(([value, label]) => el("option", { value }, label)));
      const apply = el("button", {}, "Apply");
      apply.addEventListener("click", () => { try { const m = by.map((box, k) => box.value.trim() ? readLength(box, `Move ${"XYZ"[k]}`, -500, 500) : 0), turn = turned.value.trim() ? read(turned, "Rotation", -360, 360) : 0; if (m.some(Boolean) || turn) shift(some, m, turn, pivot(), { X: [1, 0, 0], Y: [0, 1, 0], Z: UPWARD }[about.value]); } catch (error) { say(error.message, "error"); } });
      for (const box of [...by, turned]) box.addEventListener("keydown", (event) => { if (event.key === "Enter") apply.click(); });
      body.push(el("h4", {}, "Move and Rotate By"), el("div", { class: "grid4" }, by.map((box, k) => labelled(`${"XYZ"[k]} (${U()})`, box)), labelled("Rotate (°)", turned)), el("div", { class: "fields tight" }, labelled("Rotate about", about), apply));
      const fixtures = some.filter((item) => item.kind === "fixture");
      if (fixtures.length === some.length) {
        const [all, on] = runPicker("Choose a truss or pipe…");
        if (all.length) { on.addEventListener("change", () => { if (on.value !== "") hangOn(fixtures.map((item) => item.id), all[Number(on.value)]); }); body.push(labelled("Hang on, Evenly Spaced", on)); }
        body.push(el("p", { class: "help" }, toTab("patch", "Edit them together on the Patch tab")));
      }
    }
    put(inspector, el("div", { class: "card-head" }, el("div", {}, el("h3", {}, one ? nameOf(one) : `${some.length} Selected`), one ? el("span", { class: "badge" }, one.kind === "piece" ? capital((data.kinds.find((entry) => entry.kind === one.what) || { label: "Set piece" }).label) : TITLES[one.kind]) : null),
      el("button", { class: "subtle small", onclick: () => choose([], false) }, "Clear")), el("div", { class: "card-body" }, lightBlock(), body.flat(Infinity).filter(Boolean), load(), actions));
  };
  const screenShows = (item, send) => {
    const screen = item.screen, kinds = [["pattern", "Test Pattern"], ["picture", "Picture"], ["film", "Video File"], ["ndi", "NDI Stream"], ["citp", "Media Server (CITP)"], ["view", "Camera on Stage"], ["pixels", "DMX Pixels"], ["off", "Off"]];
    if ((screen.replaces || []).length) kinds.unshift(["fixtures", "Fixtures (DMX as patched)"]);
    if (screen.columns) return el("p", { class: "help" }, `Split into ${screen.columns * screen.rows} sections, each with its own picture.`);
    const out = [el("h4", {}, "Shows"), el("select", { "aria-label": `Source for ${nameOf(item)}`, class: "wide", onchange: (event) => send(event.target.value === "pixels" ? { source: "pixels", value: `1.1 ${Math.max(1, Math.min(1024, Math.round(screen.width / 100)))}x${Math.max(1, Math.min(1024, Math.round(screen.height / 100)))}` } : { source: event.target.value, value: "" }) },
      kinds.map(([key, label]) => el("option", { value: key, selected: key === screen.source }, label)))];
    if (screen.source === "picture" || screen.source === "film") out.push(el("div", { class: "fields tight" }, el("button", { title: screen.value, onclick: busy(null, async () => { const found = await api("/api/screen/choose", { json: { kind: screen.source } }); if (found.path) await send({ value: found.path }); }, said) }, screen.value ? screen.value.split(/[\\/]/).pop() : "Browse…")));
    else if (screen.source === "view") out.push(el("div", { class: "fields tight" }, cameraFields(screen, nameOf(item), data.views, (chosen) => send(chosen), items.filter((one) => one.kind === "piece" && (one.what === "person" || one.piece.walk || one.piece.tracker)).map((one) => ({ id: one.id, name: one.name })))));
    else if (isStream(screen.source)) { const names = el("datalist", { id: "stage-streams" }); findStreams(screen.source).then(() => names.replaceChildren(...(STREAMS[screen.source].found || []).map((one) => el("option", { value: one })))).catch(() => {}); out.push(names, el("input", { type: "text", class: "wide", list: "stage-streams", "aria-label": "Stream", placeholder: STREAMS[screen.source].placeholder, value: screen.value, onchange: (event) => send({ value: event.target.value.trim() }) })); }
    return out;
  };

  // Fixtures the rig file gives no position: chosen in the list, put on the stage from here.
  const drawLoose = () => {
    const uuids = data.unplaced.filter((entry) => loose.has(entry.id)).map((entry) => entry.id);
    const spacing = small("Spacing", L(Lengths.feet ? 0.6096 : 0.5)), height = small("Height", L(0)), row = el("button", {}, "Place in a Row");
    const settle = () => { loose.clear(); chosen = new Set(uuids.map((id) => `fixture|${id}`)); };
    row.addEventListener("click", () => { try { const apart = readLength(spacing, "Spacing", 0, 100), z = readLength(height, "Height", -50, 200); settle(); rowOf(uuids, apart, z); } catch (error) { say(error.message, "error"); } });
    const [all, on] = runPicker("Choose a truss or pipe…");
    on.addEventListener("change", () => { if (on.value !== "") { settle(); hangOn(uuids, all[Number(on.value)]); } });
    put(inspector, el("div", { class: "card-head" }, el("h3", {}, plural(uuids.length, "Fixture")), el("button", { class: "subtle small", onclick: () => choose([], false) }, "Clear")),
      el("div", { class: "card-body" }, el("p", { class: "help" }, "Not on stage yet: the MVR gives no position."), all.length ? labelled("Hang on, Evenly Spaced", on) : null,
        el("h4", {}, "In a Row at the Centre of the View"), el("div", { class: "grid2" }, labelled(`Spacing (${U()})`, spacing), labelled(`Height (${U()})`, height)), el("div", {}, row)));
  };

  // --------------------------------------------------------------------------- everything there is, as a list
  let filter = "", last = null, lettingGo = null;
  const find = el("input", { type: "search", class: "wide", placeholder: "Find on stage…", "aria-label": "Find on stage", autocomplete: "off" });
  find.addEventListener("input", () => { filter = find.value.trim().toLowerCase(); drawList(); });
  const rows = el("div", { class: "stage-rows" });
  put(list, el("div", { class: "stage-find" }, find), rows);
  const drawList = () => {
    if (!data) return;
    const groups = [["Fixtures", (item) => item.kind === "fixture"], ["Truss and Pipes", isRigging], ["Screens", (item) => item.kind === "screen"], ["Set Pieces", (item) => item.kind === "piece"], ["Projectors", (item) => item.kind === "projector"], ["Focus Points", (item) => item.kind === "focus"], ["MVR Scenery", (item) => item.kind === "object"]];
    const left = new Set(items), order = [], out = [];
    const matches = (words) => !filter || words.join(" ").toLowerCase().includes(filter);
    const section = (title, count, make, open) => el("details", { open: filter ? true : kept.groups[title] ?? open, ontoggle: (event) => { if (!filter) kept.groups[title] = event.target.open; } }, el("summary", {}, title, el("span", { class: "count" }, String(count))), make());
    for (const [title, is] of groups) {
      const mine = [...left].filter(is);
      mine.forEach((item) => left.delete(item));
      const found = mine.filter((item) => matches([nameOf(item), item.number || "", item.type ? typeName(item.type) : "", item.class || "", item.layer || ""]));
      if (!found.length) continue;
      found.sort((a, b) => (Number(a.number) || 1e9) - (Number(b.number) || 1e9) || nameOf(a).localeCompare(nameOf(b), undefined, { numeric: true }));
      out.push(section(title, found.length, () => found.map((item) => {
        order.push(item.key);
        const on = chosen.has(item.key);
        return el("button", { class: `stage-row${on ? " on" : ""}${item.hidden ? " dim" : ""}`, "aria-pressed": String(on), "data-key": item.key, onclick: (event) => {
          const plain = !event.shiftKey && !event.metaKey && !event.ctrlKey;
          clearTimeout(lettingGo);
          // Pressed twice: the one pressed first, as the card above may have grown or shrunk and moved the list from under the pointer.
          if (plain && event.detail > 1) { if (event.detail === 2 && byKey.has(last)) { choose([last], false); frameChosen(); } return; }
          if (event.shiftKey && last && order.includes(last)) { const [a, b] = [order.indexOf(last), order.indexOf(item.key)].sort((x, y) => x - y); choose([...new Set([...chosen, ...order.slice(a, b + 1)])], false); }
          else if (plain && on && chosen.size === 1) lettingGo = setTimeout(() => choose([], false), 280);    // pressed again: none, as on the Patch tab, unless it is pressed twice
          else choose([item.key], event.metaKey || event.ctrlKey);
          last = item.key;
        } }, item.number ? el("span", { class: "num" }, item.number) : null, el("span", { class: "grow" }, nameOf(item)), item.hidden ? el("span", { class: "faint" }, "hidden") : item.kind === "fixture" ? el("span", { class: "faint" }, typeName(item.type)) : null);
      }), title === "Fixtures"));
    }
    const lost = data.unplaced.filter((entry) => matches([entry.name, entry.number, typeName(entry.type)]));
    if (lost.length) out.push(section("Not on Stage Yet", lost.length, () => [el("button", { class: "link", onclick: () => { chosen.clear(); loose = new Set(lost.map((entry) => entry.id)); tint(); drawSide(); wake(); } }, "Select All"), ...lost.map((entry) => el("button", { class: `stage-row${loose.has(entry.id) ? " on" : ""}`, onclick: (event) => {
      chosen.clear();
      if (event.shiftKey && last) { const ids = lost.map((one) => one.id), [a, b] = [Math.max(0, ids.indexOf(last)), ids.indexOf(entry.id)].sort((x, y) => x - y); for (const id of ids.slice(a, b + 1)) loose.add(id); }
      else if (event.metaKey || event.ctrlKey) { if (!loose.delete(entry.id)) loose.add(entry.id); } else loose = new Set([entry.id]);
      last = entry.id; tint(); drawSide(); wake();
    } }, entry.number ? el("span", { class: "num" }, entry.number) : null, el("span", { class: "grow" }, entry.name), el("span", { class: "faint" }, typeName(entry.type))))], true));
    const gone = data.gone.filter((entry) => matches([entry.name || "", entry.number || ""]));
    if (gone.length) out.push(section("Removed", gone.length, () => gone.map((entry) => el("div", { class: "stage-row" }, entry.number ? el("span", { class: "num" }, entry.number) : null, el("span", { class: "grow" }, entry.name || entry.what), el("button", { class: "link", onclick: () => change("/api/stage/remove", { items: [{ kind: entry.kind, id: entry.id }], restore: true }, () => { chosen = new Set([`${entry.kind}|${entry.id}`]); }) }, "Restore"))), false));
    const top = rows.scrollTop;
    put(rows, out.length ? out : el("p", { class: "muted small-text" }, filter ? "Nothing on this stage is called that." : "Nothing on stage yet. Use Add."));
    rows.scrollTop = top;
  };

  if (failed) put(area, el("p", { class: "muted stage-failed" }, failed.message));
  panel.classList.toggle("full", kept.wide);
  const watcher = new ResizeObserver(() => { if (!framed && items.length) frameAll(); wake(); });
  watcher.observe(area);
  Object.assign(stageKept, { name, panel, refresh, look: (mode) => { if (drawer) look(mode); }, dispose: () => { disposed = true; watcher.disconnect(); document.removeEventListener("keydown", keys); document.removeEventListener("keyup", space); if (drawer) drawer.dispose(); stageKept.name = stageKept.panel = null; } });
  put(inspector, el("div", { class: "card-body" }, el("p", { class: "muted" }, "Loading stage…")));
  nav.hidden = !!failed;
  takeTool(null);
  gather(refresh());
  return panel;
}
