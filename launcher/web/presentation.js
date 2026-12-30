"use strict";
// A show's presentation: the rig in 3D, lit in its looks, seen from its stored views. One page with
// everything in it (presentation.py writes it), drawn by Stage3D.
(() => {
  const data = JSON.parse(document.getElementById("data").textContent);
  const $ = (id) => document.getElementById(id);
  const button = (label, run) => { const node = document.createElement("button"); node.textContent = label; node.addEventListener("click", run); return node; };
  const ease = (t) => t * t * (3 - 2 * t);
  const mix = (a, b, t) => a.map((part, k) => part + (b[k] - part) * t);
  const unit = (v) => { const size = Math.hypot(...v) || 1; return v.map((part) => part / size); };
  document.title = data.title;
  $("title").textContent = data.title;
  $("made").textContent = new Date(`${data.made}T12:00:00`).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });

  let drawer;
  try { drawer = new Stage3D($("scene")); } catch (error) { $("trouble").hidden = false; $("trouble").textContent = "This browser cannot draw in 3D. Open the page in a current version of Chrome, Safari, Edge or Firefox."; }

  // ------------------------------------------------------------------ the stage
  const matrixOf = (at) => [at[0], at[1], at[2], 0, at[3], at[4], at[5], 0, at[6], at[7], at[8], 0, at[9], at[10], at[11], 1];
  const multiply = (a, b) => { const out = new Array(16); for (let c = 0; c < 4; c += 1) for (let r = 0; r < 4; r += 1) out[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3]; return out; };
  const items = data.items.map((entry) => {
    const m = matrixOf(entry.at), item = { of: entry.id, m, parts: [], plain: null };
    if (entry.size && entry.curve) {
      const key = `#arc|${entry.size}|${entry.curve}`;
      if (drawer && !drawer.shapes.has(key)) drawer.setArc(key, ...entry.size, entry.curve, [0.02, 0.022, 0.028]);
      item.parts.push({ shape: key, matrix: m });
      item.screen = entry;
    } else if (entry.size) {
      item.parts.push({ shape: "#screen", matrix: multiply(m, [entry.size[0], 0, 0, 0, 0, 1, 0, 0, 0, 0, entry.size[1], 0, 0, 0, 0, 1]) });
      item.screen = entry;
    } else for (const part of entry.parts || []) if (part.shape >= 0) item.parts.push({ shape: part.shape, matrix: part.at ? multiply(m, matrixOf(part.at)) : m });
    return item;
  });
  const byFixture = new Map(items.filter((item) => item.of).map((item) => [item.of, item]));
  // The box everything stands in: what the first view and the way round it are measured by.
  const low = [Infinity, Infinity, 0], high = [-Infinity, -Infinity, 3];
  if (drawer) {
    drawer.background = [0.002, 0.0022, 0.003];
    data.shapes.forEach((shape, index) => drawer.setShape(index, shape));
    drawer.setBox("#screen", [0.02, 0.022, 0.028], [-0.5, -0.03, 0], [1, 0.06, 1]);
    for (const item of items) for (const part of item.parts) {
      const shape = drawer.shapes.get(part.shape);
      if (!shape || !shape.count) continue;
      for (let corner = 0; corner < 8; corner += 1) {
        const p = [0, 1, 2].map((k) => shape.low[k] + ((corner >> k) & 1) * shape.size[k]), m = part.matrix;
        for (let k = 0; k < 3; k += 1) { const value = m[k] * p[0] + m[4 + k] * p[1] + m[8 + k] * p[2] + m[12 + k]; low[k] = Math.min(low[k], value); high[k] = Math.max(high[k], value); }
      }
    }
    // The floor, a dark plate under all of it.
    if (low[0] > high[0]) { low.splice(0, 3, -5, -5, 0); high.splice(0, 3, 5, 5, 4); }
    drawer.setBox("#floor", [0.1, 0.1, 0.105], [low[0] - 40, low[1] - 40, -0.12], [high[0] - low[0] + 80, high[1] - low[1] + 80, 0.1]);
    items.push({ m: matrixOf([1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]), parts: [{ shape: "#floor", matrix: matrixOf([1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]) }] });
    drawer.setItems(items);
    // What screens show: their own still picture; for the rest something that says "a picture is here".
    const drawnOn = (paint, wide, high) => { const canvas = document.createElement("canvas"), size = Math.max(wide, high); canvas.width = Math.max(8, Math.round(640 * wide / size)); canvas.height = Math.max(8, Math.round(640 * high / size)); paint(canvas.getContext("2d"), canvas.width, canvas.height); return canvas; };
    const bars = (pen, w, h) => { ["#c0c0c0", "#c0c000", "#00c0c0", "#00c000", "#c000c0", "#c00000", "#0000c0"].forEach((colour, n) => { pen.fillStyle = colour; pen.fillRect(n * w / 7, 0, w / 7 + 1, h); }); };
    const motion = (pen, w, h) => {
      const back = pen.createLinearGradient(0, h, w, 0); back.addColorStop(0, "#07142e"); back.addColorStop(0.5, "#1c4f8f"); back.addColorStop(1, "#4b2a86"); pen.fillStyle = back; pen.fillRect(0, 0, w, h);
      for (let n = 0; n < 7; n += 1) { const x = w * (0.1 + 0.13 * n), glow = pen.createRadialGradient(x, h * (0.3 + 0.4 * ((n * 7) % 5) / 5), 0, x, h * 0.5, Math.max(w, h) * 0.3); glow.addColorStop(0, "rgba(120,190,255,0.35)"); glow.addColorStop(1, "rgba(120,190,255,0)"); pen.fillStyle = glow; pen.fillRect(0, 0, w, h); }
    };
    const pictures = [];
    for (const item of items) {
      if (!item.screen || ["off", "fixtures"].includes(item.screen.source)) continue;
      const part = item.screen.picture ? item.screen.part : [0, 0, 1, 1], [wide, tall] = item.screen.size, entries = [];
      if (!item.screen.curve) entries.push({ matrix: item.parts[0].matrix, part, bright: 0.85 });
      else {    // a curved wall's picture in upright strips, each on its bit of the arc
        const steps = Math.max(2, Math.ceil(Math.abs(item.screen.curve) / 5)), line = Stage3D.arc(wide, item.screen.curve, steps);
        for (let n = 0; n < steps; n += 1) {
          const a = line[n], b = line[n + 1], long = Math.hypot(b.x - a.x, b.y - a.y), u = [(b.x - a.x) / long, (b.y - a.y) / long];
          entries.push({ matrix: multiply(item.m, [u[0] * long, u[1] * long, 0, 0, -u[1], u[0], 0, 0, 0, 0, tall, 0, (a.x + b.x) / 2, (a.y + b.y) / 2, 0, 1]), part: [part[0] + (part[2] - part[0]) * n / steps, part[1], part[0] + (part[2] - part[0]) * (n + 1) / steps, part[3]], bright: 0.85 });
        }
      }
      const put = (image) => { for (const entry of entries) { entry.image = image; pictures.push(entry); } };
      if (item.screen.picture) { const image = new Image(); image.onload = () => { put(image); drawer.setPictures(pictures); wake(); }; image.src = item.screen.picture; }
      else put(drawnOn(item.screen.source === "pattern" ? bars : motion, wide, tall));
    }
    drawer.setPictures(pictures);
  }
  const middle = low.map((part, k) => (part + high[k]) / 2);

  // ------------------------------------------------------------------ the looks
  const lampsOf = (look) => { const out = new Map(), seen = {}; for (const lamp of look.lamps) { const n = seen[lamp.of] = (seen[lamp.of] || 0) + 1; out.set(`${lamp.of}/${n}`, lamp); } return out; };
  const looks = data.looks.map((look) => ({ name: look.name, lamps: lampsOf(look), poses: look.poses, glow: look.glow, exposure: Stage3D.exposureOf(look.lamps) }));
  const DARK = { lamps: new Map(), poses: {}, glow: {}, exposure: 0.001 };
  let from = DARK, to = looks[0] || DARK, turned = 1, look = -1;
  const show = () => {
    const t = ease(turned), lamps = [];
    for (const key of new Set([...from.lamps.keys(), ...to.lamps.keys()])) {
      const a = from.lamps.get(key), b = to.lamps.get(key);
      if (a && b) lamps.push({ at: mix(a.at, b.at, t), way: unit(mix(a.way, b.way, t)), radius: a.radius + (b.radius - a.radius) * t, beam: a.beam + (b.beam - a.beam) * t, field: a.field + (b.field - a.field) * t,
        candela: a.candela * from.exposure * (1 - t) + b.candela * to.exposure * t, colour: mix(a.colour, b.colour, t), far: a.far + (b.far - a.far) * t });
      else { const one = a || b; lamps.push(Object.assign({}, one, { candela: one.candela * (a ? from.exposure * (1 - t) : to.exposure * t) })); }
    }
    for (const [id, item] of byFixture) {
      const a = from.poses[id], b = to.poses[id] || a, pose = b || a;
      if (pose) pose.forEach((at, n) => {
        if (!item.parts[n + 1]) return;
        const now = a && b && a !== b && a[n] ? mix(a[n], at, t) : at;
        item.parts[n + 1].matrix = multiply(item.m, matrixOf([...unit(now.slice(0, 3)), ...unit(now.slice(3, 6)), ...unit(now.slice(6, 9)), ...now.slice(9)]));
      });
      const dim = [0, 0, 0], glow = mix(from.glow[id] || dim, to.glow[id] || dim, t);
      item.glow = glow.map((part) => Math.pow(Math.min(1, part), 0.45));
    }
    drawer.setItems(items);
    drawer.setLook(looks.length ? { lamps, exposure: 1, haze: 0.019, ambient: 0.05 } : { lamps: [], exposure: 1, haze: 0, ambient: 1.4 });
  };

  // ------------------------------------------------------------------ the camera
  const camera = drawer && drawer.view;
  const lens = () => { const shape = innerWidth / innerHeight; return shape >= 1.25 ? 58.7 * Math.PI / 180 : Math.min(1.75, 2 * Math.atan(Math.tan(35 * Math.PI / 180) / shape)); };
  const viewFrom = (view) => {    // the eye and the way it looks, as a place to look round from
    const far = Math.max(4, Math.min(90, (middle[0] - view.eye[0]) * view.way[0] + (middle[1] - view.eye[1]) * view.way[1] + (middle[2] - view.eye[2]) * view.way[2]));
    const out = view.way.map((part) => -part);
    return { centre: view.eye.map((part, k) => part + view.way[k] * far), far, yaw: Math.atan2(out[0], -out[1]) * 180 / Math.PI, pitch: Math.asin(Math.max(-1, Math.min(1, out[2]))) * 180 / Math.PI };
  };
  const round = () => { const size = Math.hypot(high[0] - low[0], (high[1] - low[1]) * 0.6, high[2] - low[2]); return { centre: [middle[0], middle[1], Math.max(1.5, high[2] * 0.42)], far: Math.max(6, size * 0.95), yaw: -18, pitch: 9 }; };
  const views = data.views.map((view) => ({ name: view.name, at: viewFrom(view) }));
  if (!views.length) {
    const front = round();
    views.push({ name: "From the House", at: Object.assign({}, front, { yaw: 0, pitch: 6 }) }, { name: "Three-Quarter", at: front }, { name: "From Above", at: Object.assign({}, front, { yaw: 20, pitch: 48, far: front.far * 1.15 }) });
  }
  let place = drawer && Object.assign({}, views[0].at), glide = null, view = 0;
  const settle = () => { drawer.lens = lens(); Object.assign(camera, { mode: "orbit", centre: place.centre, yaw: place.yaw, pitch: place.pitch, span: 2 * place.far * Math.tan(drawer.lens / 2) }); };

  // ------------------------------------------------------------------ what can be pressed
  let tour = false, tourAt = 0, waiting = false;
  const wake = () => { if (!waiting) { waiting = true; requestAnimationFrame(frame); } };
  let last = 0;
  const frame = (now) => {
    waiting = false;
    const step = Math.min(0.25, (now - last) / 1000 || 0);
    last = now;
    let busy = false;
    if (turned < 1) { turned = Math.min(1, turned + step / 1.6); show(); busy = true; }
    if (glide) {
      glide.t = Math.min(1, glide.t + step / 2.4);
      const t = ease(glide.t), a = glide.from, b = glide.to;
      place = { centre: mix(a.centre, b.centre, t), far: Math.exp(Math.log(a.far) + (Math.log(b.far) - Math.log(a.far)) * t), yaw: a.yaw + glide.round * t, pitch: a.pitch + (b.pitch - a.pitch) * t };
      if (glide.t >= 1) glide = null;
      busy = true;
    }
    if (tour) {
      place = Object.assign({}, place, { yaw: place.yaw + step * 1.6 });
      tourAt += step;
      if (tourAt > Math.max(4, data.seconds)) { tourAt = 0; if (looks.length > 1) choose((look + 1) % looks.length); if (views.length > 1) lookFrom((view + 1) % views.length); }
      busy = true;
    }
    settle();
    drawer.draw();
    if (busy) wake();
  };
  const press = (row, index) => [...$(row).querySelectorAll("button")].forEach((node, n) => { node.classList.toggle("on", n === index); node.setAttribute("aria-pressed", String(n === index)); });
  const choose = (index) => {
    if (turned < 1 || look === index) { turned = 1; show(); }
    from = look >= 0 ? looks[look] : DARK; to = looks[index]; look = index; turned = 0;
    press("looks", index);
    wake();
  };
  const lookFrom = (index) => {
    const goal = views[index].at;
    glide = { t: 0, from: place, to: goal, round: ((goal.yaw - place.yaw + 540) % 360 + 360) % 360 - 180 };
    view = index;
    press("views", index);
    wake();
  };
  const stopTour = () => { if (tour) { tour = false; tools(); } };
  const tools = () => {
    const nodes = [];
    if (drawer) nodes.push(Object.assign(button(tour ? "Stop" : "Play", () => { tour = !tour; tourAt = 0; tools(); wake(); }), { className: tour ? "on" : "" }));
    if (data.pictures.length) nodes.push(button("Pictures", () => sheet("pictures")));
    nodes.push(button("About", () => sheet("about")));
    if (document.documentElement.requestFullscreen) nodes.push(button("Full Screen", () => { if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen().catch(() => {}); }));
    $("tools").replaceChildren(...nodes);
  };
  const sheet = (what) => {
    const body = document.createElement("div"), make = (tag, text, className) => { const node = document.createElement(tag); if (text != null) node.textContent = text; if (className) node.className = className; body.append(node); return node; };
    if (what === "pictures") for (const picture of data.pictures) {
      const figure = make("figure"), image = document.createElement("img"), words = document.createElement("figcaption");
      image.src = picture.data; image.alt = picture.name || "Picture of the show"; words.textContent = picture.name;
      figure.append(image, words);
    } else {
      make("h2", data.title);
      if (data.notes) make("p", data.notes, "notes");
      if (data.types.length) {
        make("h2", `${data.types.reduce((sum, row) => sum + row[1], 0)} Fixtures`);
        const table = make("table");
        for (const [name, count] of data.types) { const row = table.insertRow(); row.insertCell().textContent = name; row.insertCell().textContent = String(count); }
      }
      make("p", "A drawing of the show for looking round it: beams are plain cones, without gobos or shadows.", "quiet");
    }
    const close = button("Close", () => { $("sheet").hidden = true; });
    close.className = "close";
    $("sheet").replaceChildren(body, close);
    $("sheet").hidden = false;
    close.focus();
  };
  tools();
  if (looks.length > 1) $("looks").append(...looks.map((one, index) => button(one.name, () => { stopTour(); choose(index); })));
  if (drawer) $("views").append(...views.map((one, index) => button(one.name, () => { stopTour(); lookFrom(index); })));

  if (!drawer) return;
  // ------------------------------------------------------------------ the pointer and the keys
  const fingers = new Map(), scene = $("scene");
  const slide = (dx, dy) => { const { right, up } = drawer.axes(), scale = camera.span / innerHeight; place = Object.assign({}, place, { centre: place.centre.map((part, k) => part - right[k] * dx * scale + up[k] * dy * scale) }); };
  const nearer = (factor) => { place = Object.assign({}, place, { far: Math.max(1.5, Math.min(150, place.far * factor)) }); };
  scene.addEventListener("contextmenu", (event) => event.preventDefault());
  scene.addEventListener("pointerdown", (event) => { scene.setPointerCapture(event.pointerId); fingers.set(event.pointerId, [event.clientX, event.clientY, event.button]); glide = null; stopTour(); });
  scene.addEventListener("pointermove", (event) => {
    const was = fingers.get(event.pointerId);
    if (!was) return;
    const dx = event.clientX - was[0], dy = event.clientY - was[1];
    if (fingers.size === 2) {    // two fingers: nearer and further, and along
      const other = [...fingers].find(([id]) => id !== event.pointerId)[1], before = Math.hypot(was[0] - other[0], was[1] - other[1]), now = Math.hypot(event.clientX - other[0], event.clientY - other[1]);
      nearer(before / Math.max(now, 10)); slide(dx / 2, dy / 2);
    } else if (was[2] === 0 && !event.shiftKey) place = Object.assign({}, place, { yaw: place.yaw - dx * 0.28, pitch: Math.max(-4, Math.min(88, place.pitch + dy * 0.28)) });
    else slide(dx, dy);
    fingers.set(event.pointerId, [event.clientX, event.clientY, was[2]]);
    press("views", -1);
    wake();
  });
  for (const kind of ["pointerup", "pointercancel"]) scene.addEventListener(kind, (event) => fingers.delete(event.pointerId));
  scene.addEventListener("wheel", (event) => { event.preventDefault(); glide = null; stopTour(); nearer(Math.exp((event.deltaMode ? event.deltaY * 18 : event.deltaY) * 0.0014)); press("views", -1); wake(); }, { passive: false });
  addEventListener("keydown", (event) => {
    if (event.key === "Escape") { $("sheet").hidden = true; return; }
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (/^[1-9]$/.test(event.key) && views[event.key - 1]) { stopTour(); lookFrom(event.key - 1); }
    if (event.key === "ArrowRight" && looks.length) { stopTour(); choose((look + 1) % looks.length); }
    if (event.key === "ArrowLeft" && looks.length) { stopTour(); choose((look + looks.length - 1) % looks.length); }
  });
  addEventListener("resize", wake);
  drawer.onrestored = () => { show(); wake(); };
  press("views", 0);
  if (looks.length) choose(0); else show();
  wake();
})();
