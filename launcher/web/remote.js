// The control panel of the show that is open, on a phone or tablet (launcher/remote.py serves it).
const $ = (id) => document.getElementById(id);
let shown = "";          // the controls on the page now, so that it is only built again when they change
let holding = null;      // the fader a finger is on: it is not moved from outside meanwhile
let timer = null;

function el(tag, attributes, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes || {})) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== undefined && value !== false) node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

async function ask(path, body) {
  const answer = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json", "X-Openviz": "1" }, body: JSON.stringify(body) } : {});
  const said = await answer.json().catch(() => ({}));
  if (!answer.ok) throw Object.assign(new Error(said.error || "Openviz did not answer."), { code: said.code, status: answer.status });
  return said;
}

let saidTimer = null;
function say(text) {
  clearTimeout(saidTimer);
  $("said").textContent = text;
  $("said").hidden = !text;
  if (text) saidTimer = setTimeout(() => say(""), 5000);
}

function needCode(message) {
  $("panel").hidden = true;
  if ($("enter").hidden) { $("enter").hidden = false; $("code").value = ""; $("code").focus(); }
  $("show").textContent = "Openviz";
  $("link").textContent = "";
  if (message) say(message);
}

async function press(id, level) {
  try { show(await ask("/press", level === undefined ? { id } : { id, level })); if (navigator.vibrate) navigator.vibrate(8); }
  catch (error) { if (error.code === "passcode") needCode(); else say(error.message); }
}

function fader(control) {
  const output = el("output", {}, "");
  const slide = el("input", { type: "range", min: "0", max: "100", step: "1", "aria-label": control.label });
  let last = 0, waiting = null;
  const send = () => { last = Date.now(); waiting = null; press(control.id, Number(slide.value) / 100); };
  slide.addEventListener("input", () => {
    holding = control.id;
    output.textContent = `${slide.value}%`;
    if (waiting) return;
    waiting = setTimeout(send, Math.max(0, 100 - (Date.now() - last)));    // ten times a second is as smooth as it is seen
  });
  slide.addEventListener("change", () => { clearTimeout(waiting); send(); setTimeout(() => { holding = null; }, 400); });
  const node = el("div", { class: `control fader ${control.colour}` }, el("div", { class: "head" }, el("span", {}, control.label), output), slide);
  node.follow = (level) => { if (holding !== control.id) { slide.value = Math.round((level || 0) * 100); output.textContent = `${slide.value}%`; } };
  return node;
}

function button(control) {
  const node = el("button", { class: `control ${control.colour}`, onclick: () => press(control.id) }, control.label);
  node.follow = (on) => { node.classList.toggle("on", on === true); node.setAttribute("aria-pressed", String(on === true)); };
  return node;
}

function show(panel) {
  $("enter").hidden = true;
  $("panel").hidden = false;
  $("show").textContent = panel.show || "No Show Open";
  $("link").textContent = panel.show && !panel.watching ? "Not being watched" : "";
  const now = JSON.stringify([panel.show, panel.controls.map((control) => [control.id, control.kind, control.label, control.colour])]);
  if (now !== shown) {
    shown = now;
    $("panel").replaceChildren(...(panel.controls.length ? panel.controls.map((control) => {
      const node = control.kind === "fader" ? fader(control) : button(control);
      node.dataset.id = control.id;
      return node;
    }) : [el("p", { class: "empty" }, panel.show ? "This show has no controls yet. Add them in Openviz, on the show's Control tab." : "Open a show in Openviz with Watch Live, and its controls appear here.")]));
  }
  for (const control of panel.controls) {
    const node = $("panel").querySelector(`[data-id="${control.id}"]`);
    if (node && node.follow) node.follow(control.state);
  }
}

async function look() {
  clearTimeout(timer);
  let wait = 1000;
  try { show(await ask("/panel")); }
  catch (error) {
    if (error.code === "passcode") { needCode(); wait = 0; }
    else { $("link").textContent = "Openviz is not answering"; wait = 3000; }
  }
  if (wait && !document.hidden) timer = setTimeout(look, wait);
}

$("enter").addEventListener("submit", async (event) => {
  event.preventDefault();
  try { await ask("/enter", { code: $("code").value.trim() }); say(""); shown = ""; $("code").blur(); look(); }
  catch (error) { say(error.message); $("code").select(); }
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) look(); });
look();
