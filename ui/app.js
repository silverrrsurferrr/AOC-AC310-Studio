"use strict";
/* AC310 Studio UI */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const h = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const icon = (id) => `<svg><use href="#i-${id}"/></svg>`;
let API = null;
const S = { info: null, cfg: null, device: null, status: {}, page: "live", compare: false, grid: "off", split: 50 };

const base = () => `http://127.0.0.1:${S.info.port}/${S.info.key}`;   // the preview's private address
function prof() { return S.cfg.profiles.find(p => p.name === S.cfg.active); }

// ------------------------------------------------------------------ toast
let toastT = 0;
function toast(text, action, fn) {
  $("#toasttext").innerHTML = esc(text) + (action ? ` <a id="toastact">${esc(action)}</a>` : "");
  if (action) $("#toastact").onclick = fn;
  $("#toast").classList.add("show");
  clearTimeout(toastT);
  toastT = setTimeout(() => $("#toast").classList.remove("show"), action ? 5200 : 2600);
}

// ------------------------------------------------------------------ slider component
function slider({ min, max, step = 1, value, def, onInput, onChange }) {
  const el = h(`<div class="slider"><div class="track"></div><div class="fill"></div>${def != null ? '<div class="def"></div>' : ""}<div class="knob"></div></div>`);
  const fill = $(".fill", el), knob = $(".knob", el), dmark = $(".def", el);
  let v = value, lastSent = 0, pending = null;
  const pct = (x) => (x - min) / (max - min) * 100;
  const zero = Math.min(Math.max(min < 0 && max > 0 ? 0 : min, min), max);
  const draw = () => {
    const p = pct(v), z = pct(zero);
    knob.style.left = p + "%";
    fill.style.left = Math.min(p, z) + "%";
    fill.style.width = Math.abs(p - z) + "%";
    if (dmark) dmark.style.left = pct(def) + "%";
  };
  const snap = (x) => Math.min(max, Math.max(min, Math.round((x - min) / step) * step + min));
  const send = () => {
    const now = performance.now();
    if (now - lastSent > 70) { lastSent = now; onInput && onInput(v); pending = null; }
    else if (!pending) pending = setTimeout(() => { pending = null; lastSent = performance.now(); onInput && onInput(v); }, 80);
  };
  const fromEvent = (e) => { const r = el.getBoundingClientRect(); return snap(min + (e.clientX - r.left) / r.width * (max - min)); };
  el.addEventListener("pointerdown", (e) => {
    el.setPointerCapture(e.pointerId); el.classList.add("drag");
    const nv = fromEvent(e); if (nv !== v) { v = nv; draw(); send(); el.dispatchEvent(new CustomEvent("val", { detail: v })); }
  });
  el.addEventListener("pointermove", (e) => {
    if (!el.classList.contains("drag")) return;
    const nv = fromEvent(e); if (nv !== v) { v = nv; draw(); send(); el.dispatchEvent(new CustomEvent("val", { detail: v })); }
  });
  const end = () => { if (!el.classList.contains("drag")) return; el.classList.remove("drag"); clearTimeout(pending); pending = null; onInput && onInput(v); onChange && onChange(v); };
  el.addEventListener("pointerup", end); el.addEventListener("pointercancel", end);
  el.addEventListener("dblclick", () => { if (def != null) { v = def; draw(); onInput && onInput(v); onChange && onChange(v); el.dispatchEvent(new CustomEvent("val", { detail: v })); } });
  el.tabIndex = 0;
  el.addEventListener("keydown", (e) => {
    const d = (e.key === "ArrowRight" || e.key === "ArrowUp") ? step : (e.key === "ArrowLeft" || e.key === "ArrowDown") ? -step : 0;
    if (!d) return; e.preventDefault(); v = snap(v + d * (e.shiftKey ? 5 : 1)); draw(); onInput && onInput(v); el.dispatchEvent(new CustomEvent("val", { detail: v }));
  });
  el.set = (x) => { v = x; draw(); };
  draw();
  return el;
}

function sw(on, onToggle) {
  const b = h(`<button class="switch ${on ? "on" : ""}"></button>`);
  b.onclick = () => { b.classList.toggle("on"); onToggle(b.classList.contains("on")); };
  b.set = (x) => b.classList.toggle("on", !!x);
  return b;
}

/* A labelled slider row. opts: label, hint, min, max, step, value, def, fmt, ends, onInput, onChange, auto{on, onToggle, label} */
function row(o) {
  const fmt = o.fmt || (x => x);
  const r = h(`<div class="row"><div class="top"><label>${esc(o.label)}</label><span class="val"></span>
    <button class="reset" title="Reset to default">${icon("reset")}</button></div>${o.hint ? `<div class="hint">${esc(o.hint)}</div>` : ""}</div>`);
  const val = $(".val", r), reset = $(".reset", r);
  const s = slider({ ...o, onInput: (v) => { val.textContent = fmt(v); upd(v); o.onInput && o.onInput(v); } });
  const upd = (v) => reset.classList.toggle("show", o.def != null && v !== o.def);
  s.addEventListener("val", e => { val.textContent = fmt(e.detail); upd(e.detail); });
  r.appendChild(s);
  if (o.ends) r.appendChild(h(`<div class="ends"><span>${esc(o.ends[0])}</span><span>${esc(o.ends[1])}</span></div>`));
  val.textContent = fmt(o.value); upd(o.value);
  reset.onclick = () => { s.set(o.def); val.textContent = fmt(o.def); upd(o.def); o.onInput && o.onInput(o.def); o.onChange && o.onChange(o.def); };
  if (o.auto) {
    const lab = h(`<span class="mini">${esc(o.auto.label || "Auto")}</span>`);
    const t = sw(o.auto.on, (on) => { r.classList.toggle("disabled", on); o.auto.onToggle(on, s); });
    lab.appendChild(t); $(".top", r).insertBefore(lab, val);
    r.classList.toggle("disabled", o.auto.on);
  }
  r.slider = s;
  return r;
}

function toggleRow(label, hint, on, fn) {
  const r = h(`<div class="row"><div class="top" style="margin:0"><label>${esc(label)}${hint ? `<div class="hint" style="margin:3px 0 0;font-weight:400">${esc(hint)}</div>` : ""}</label></div></div>`);
  $(".top", r).appendChild(sw(on, fn));
  return r;
}

const callout = (html, warn) => h(`<div class="callout ${warn ? "warn" : ""}">${icon("info")}<div>${html}</div></div>`);

// ------------------------------------------------------------------ hardware labels
const HW = {
  exposure: { fmt: v => { const s = Math.pow(2, v); return s >= 1 ? `${s.toFixed(0)} s` : `1/${Math.round(1 / s)} s`; }, hint: "Shutter time. Shorter = less motion blur; longer = brighter in dim rooms" },
  gain: { hint: "Sensor amplification. Raises brightness in low light at the cost of grain" },
  brightness: { hint: "Overall image level" },
  contrast: { hint: "Separation between darks and lights" },
  saturation: { hint: "Colour intensity" },
  sharpness: { hint: "Edge enhancement done inside the camera" },
  white_balance: { fmt: v => `Preset ${v}`, hint: "Colour temperature. Auto follows the room's light" },
  hue: {}, gamma: {}, backlight: { hint: "Lifts faces against bright windows" }, powerline: {}, zoom: {}, focus: {}, pan: {}, tilt: {},
};
const HW_ORDER = { light: ["exposure", "gain", "brightness", "backlight", "powerline", "iris"], color: ["white_balance", "saturation", "hue"], image: ["contrast", "sharpness", "gamma"], frame: ["zoom", "focus", "pan", "tilt", "roll"] };

function hwRow(key) {
  const c = S.device.caps[key];
  const meta = HW[key] || {};
  const saved = prof().hardware[key];
  return row({
    label: c.label, hint: meta.hint, min: c.min, max: c.max, step: c.step, value: c.value, def: c.default, fmt: meta.fmt,
    onInput: (v) => { c.value = v; API.set_hw(key, v, false); },
    auto: c.can_auto ? { on: c.auto, label: "Auto", onToggle: (on) => { c.auto = on; API.set_hw(key, c.value, on); } } : null,
  });
}

// ------------------------------------------------------------------ pages
// ------------------------------------------------------------------ v1.1 creative helpers
const pm = (v) => (v > 0 ? "+" : "") + v;
const deepAssign = (d, s) => { for (const k in s) { if (s[k] && typeof s[k] === "object" && !Array.isArray(s[k]) && d[k] && typeof d[k] === "object") deepAssign(d[k], s[k]); else d[k] = s[k]; } return d; };

function setSection(section, values) {
  deepAssign(prof()[section], values);
  return API.set_section(section, values);
}

function seg(options, value, fn) {
  const s = h(`<div class="seg"></div>`);
  for (const [v, label] of options) {
    const b = h(`<button class="${v === value ? "on" : ""}">${esc(label)}</button>`);
    b.onclick = () => { $$("button", s).forEach(x => x.classList.remove("on")); b.classList.add("on"); fn(v); };
    s.append(b);
  }
  return s;
}

function selectRow(label, hint, options, value, fn) {
  const r = h(`<div class="row"><div class="top" style="margin:0"><label>${esc(label)}${hint ? `<div class="hint" style="margin:3px 0 0;font-weight:400">${esc(hint)}</div>` : ""}</label></div></div>`);
  const sel = h(`<select class="dd">${options.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("")}</select>`);
  sel.value = value; sel.onchange = () => fn(sel.value);
  $(".top", r).append(sel);
  return r;
}

const SWATCHES = ["#1f2a30", "#0d0f12", "#f2f2f2", "#2ee59d", "#3d7bff", "#8b5cf6", "#ff5d8f", "#ffb547", "#00b140"];
function colorRow(label, value, fn, swatches = SWATCHES) {
  const r = h(`<div class="row"><div class="top" style="margin:0 0 2px"><label>${esc(label)}</label></div><div class="colors"></div></div>`);
  const c = $(".colors", r);
  const mark = (v) => $$("i", c).forEach(i => i.classList.toggle("on", i.dataset.c.toLowerCase() === String(v).toLowerCase()));
  for (const s of swatches) { const i = h(`<i data-c="${s}" style="background:${s}"></i>`); i.onclick = () => { mark(s); inp.value = s; fn(s); }; c.append(i); }
  const inp = h(`<input type="color" title="Any colour">`); inp.value = value || "#000000";
  inp.oninput = () => { mark(inp.value); fn(inp.value); };
  c.append(inp); mark(value);
  return r;
}

function textRow(label, value, placeholder, fn) {
  const r = h(`<div class="row"><div class="top" style="margin:0"><label>${esc(label)}</label></div><input class="field" maxlength="60"></div>`);
  const inp = $("input", r); inp.value = value || ""; inp.placeholder = placeholder || "";
  let t = 0; inp.oninput = () => { clearTimeout(t); t = setTimeout(() => fn(inp.value), 250); };
  return r;
}

function footer(p, ...btns) { const f = $(".pf", p); f.append(...btns); }
function resetBtn(section, label) {
  const r = h(`<button class="btn small ghost">${icon("reset")}${esc(label)}</button>`);
  r.onclick = async () => { prof()[section] = await API.reset_section(section); render(); toast("Reset"); };
  return r;
}

async function loadThumbs(kind, force) {
  S.thumbs = S.thumbs || {};
  if (S.thumbs[kind] && !force) return S.thumbs[kind];
  for (let i = 0; i < 20; i++) {          // the first camera frame may not be there yet
    let r = null;
    try { r = await API.thumbs(kind); } catch (e) { r = null; }
    if (r && Object.keys(r).length) { S.thumbs[kind] = r; break; }
    await new Promise(res => setTimeout(res, 1000));
  }
  return S.thumbs[kind] || {};
}

function panelHead(p, title, sub, chip) {
  p.innerHTML = `<div class="ph"><h2>${title} ${chip || ""}</h2><p>${sub}</p></div><div class="pb"></div><div class="pf"></div>`;
  return $(".pb", p);
}

// ------------------------------------------------------------------ Looks
function lookGallery(compact) {
  const cur = prof().tone.look || "Natural";
  const g = h(`<div class="gallery ${compact ? "three" : ""}"></div>`);
  const looks = S.info.library.looks.slice(0, compact ? 9 : 999);
  for (const L of looks) {
    const t = h(`<div class="tile shimmer ${L.name === cur ? "on" : ""}" data-n="${esc(L.name)}"><span>${esc(L.name)}</span></div>`);
    t.onclick = async () => {
      prof().tone = await API.apply_look(L.name);
      $$(".tile", g).forEach(x => x.classList.toggle("on", x === t));
      if (!compact && S.page === "look") render();
      toast(`Look: ${L.name}`);
    };
    g.append(t);
  }
  loadThumbs("looks").then(th => $$(".tile", g).forEach(t => { const src = th[t.dataset.n]; if (src) { t.classList.remove("shimmer"); t.prepend(h(`<img src="${src}">`)); } }));
  return g;
}

function lookPanel(p) {
  const T = prof().tone;
  const b = panelHead(p, "Looks", "27 colour grades, previewed on your own picture. Fine-tune any of them below.", '<span class="chip blue">Software</span>');
  b.append(lookGallery(false));
  const tone = (label, key, o = {}) => row({ label, min: o.min ?? -100, max: o.max ?? 100, value: T[key] ?? 0, def: o.def ?? 0, fmt: o.fmt || pm, hint: o.hint, ends: o.ends, onInput: v => setSection("tone", { [key]: v }) });
  b.append(h(`<div class="group">Light</div>`));
  b.append(tone("Exposure", "exposure"), tone("Contrast", "contrast"), tone("Highlights", "highlights", { hint: "Pull back bright windows and lamps" }),
    tone("Shadows", "gamma", { hint: "Lift dark areas" }), tone("Fade", "fade", { min: 0, fmt: v => v + "%", hint: "Matte, film-like blacks" }));
  b.append(h(`<div class="group">Colour</div>`));
  b.append(tone("Warmth", "warmth", { ends: ["Cool", "Warm"] }), tone("Tint", "tint", { ends: ["Green", "Magenta"] }), tone("Saturation", "saturation"), tone("Vibrance", "vibrance", { hint: "Boosts muted colours, protects skin tones" }));
  b.append(h(`<div class="group">Split toning</div>`));
  const hue = (v) => `<i style="display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;background:hsl(${v} 80% 55%)"></i>${v}°`;
  const hueRow = (label, key) => { const r = row({ label, min: 0, max: 359, value: T[key] ?? 0, def: key === "split_shadow" ? 200 : 40, fmt: v => v + "°", onInput: v => setSection("tone", { [key]: v }) }); return r; };
  b.append(tone("Amount", "split_amount", { min: 0, fmt: v => v + "%" }), hueRow("Shadow colour", "split_shadow"), hueRow("Highlight colour", "split_high"));
  b.append(h(`<div class="group">Finish</div>`));
  b.append(tone("Sharpen", "sharpen", { min: 0, fmt: v => v + "%" }), tone("Film grain", "grain", { min: 0, fmt: v => v + "%" }),
    tone("Vignette", "vignette", { ends: ["Dark corners", "Brighter corners"], hint: "Right evens out the wide lens's darker corners" }),
    tone("Sepia", "sepia", { min: 0, fmt: v => v + "%" }), tone("Infrared", "infrared", { min: 0, fmt: v => v + "%" }));
  const rf = h(`<button class="btn small ghost">${icon("reset")}Refresh previews</button>`);
  rf.onclick = async () => { await loadThumbs("looks", true); render(); };
  footer(p, resetBtn("tone", "Reset look"), rf);
}

// ------------------------------------------------------------------ Effects
function effectsPanel(p) {
  const E = prof().effect;
  const b = panelHead(p, "Effects", "Stylise your whole picture. Works everywhere the corrected camera goes.", '<span class="chip blue">Software</span>');
  b.append(row({ label: "Strength", min: 0, max: 100, value: E.amount, def: 100, fmt: v => v + "%", ends: ["Subtle", "Full"], onInput: v => setSection("effect", { amount: v }) }));
  const g = h(`<div class="gallery"></div>`);
  for (const fx of S.info.library.effects) {
    const t = h(`<div class="tile shimmer ${fx.id === E.name ? "on" : ""}" data-n="${fx.id}"><span>${esc(fx.name)}</span></div>`);
    t.onclick = async () => { await setSection("effect", { name: fx.id }); $$(".tile", g).forEach(x => x.classList.toggle("on", x === t)); toast(fx.id === "none" ? "Effect off" : `Effect: ${fx.name}`); };
    g.append(t);
  }
  loadThumbs("effects").then(th => $$(".tile", g).forEach(t => { const src = th[t.dataset.n]; if (src) { t.classList.remove("shimmer"); t.prepend(h(`<img src="${src}">`)); } }));
  b.append(g);
  b.append(callout("Effects stack with your <b>look</b>, <b>background</b> and <b>face</b> settings, so a cartoon with a blurred background just works."));
  const rf = h(`<button class="btn small ghost">${icon("reset")}Refresh previews</button>`);
  rf.onclick = async () => { await loadThumbs("effects", true); render(); };
  footer(p, resetBtn("effect", "Turn off"), rf);
}

// ------------------------------------------------------------------ Background
function bgPanel(p) {
  const B = prof().background;
  const b = panelHead(p, "Background", "Blur or replace what's behind you, with AI or a real green screen.", B.source === "chroma" ? '<span class="chip blue">Green screen</span>' : '<span class="chip">AI</span>');
  const modes = [["off", "Off"], ["blur", "Blur"], ["image", "Image"], ["video", "Video"], ["color", "Colour"]];
  const more = [["dim", "Dim"], ["colorpop", "Colour pop"], ["pixel", "Pixelate"], ["green", "Green"], ["blue", "Blue"]];
  b.append(seg(modes, B.mode, async (m) => { await setSection("background", { mode: m }); render(); }));
  b.append(seg(more, B.mode, async (m) => { await setSection("background", { mode: m }); render(); }));
  if (B.mode === "blur") b.append(row({ label: "Blur", min: 5, max: 100, value: B.blur, def: 60, fmt: v => v + "%", ends: ["Soft", "Heavy"], onInput: v => setSection("background", { blur: v }) }));
  if (B.mode === "color") b.append(colorRow("Colour", B.color, v => setSection("background", { color: v })));
  if (B.mode === "image" || B.mode === "video") {
    b.append(h(`<div class="group">${B.mode === "image" ? "Pictures" : "Videos"}</div>`));
    const g = h(`<div class="gallery three"></div>`);
    const items = S.info.library.backgrounds.filter(x => B.mode === "image" ? x.kind === "image" : x.kind === "video");
    for (const it of items) {
      const sel = B.mode === "image" ? B.image === it.id : B.video === it.id;
      const t = h(`<div class="tile ${sel ? "on" : ""}"><img src="${base()}${it.thumb}"><span>${esc(it.name)}</span>${it.custom ? `<button class="x" title="Remove">${icon("trash")}</button>` : ""}</div>`);
      t.onclick = async (e) => {
        if (e.target.closest(".x")) { e.stopPropagation(); const r = await API.delete_background(it.id); S.info.library = r.library; prof().background = r.background; render(); return; }
        await setSection("background", B.mode === "image" ? { image: it.id } : { video: it.id });
        $$(".tile", g).forEach(x => x.classList.toggle("on", x === t));
      };
      g.append(t);
    }
    const add = h(`<div class="tile add"><div>${icon("upload")}Add your own</div></div>`);
    add.onclick = async () => { const r = await API.import_background(); if (r && r.error) toast(r.error); else if (r) { S.info.library = r.library; prof().background = r.background; render(); toast("Background added"); } };
    g.append(add);
    b.append(g);
    if (B.mode === "video" && !items.length) b.append(callout("Add an MP4, MOV or WebM. It loops silently behind you."));
  }
  if (B.mode !== "off") {
    b.append(h(`<div class="group">Cut-out</div>`));
    b.append(seg([["ai", "AI (no green screen)"], ["chroma", "Real green screen"]], B.source, async (v) => { await setSection("background", { source: v }); render(); }));
    if (B.source === "chroma") {
      b.append(colorRow("Screen colour", B.key_color, v => setSection("background", { key_color: v }), ["#00b140", "#00ff00", "#0047bb", "#2b6cff"]));
      b.append(row({ label: "Similarity", hint: "Raise until the whole screen disappears", min: 1, max: 100, value: B.similarity, def: 40, fmt: v => v + "%", onInput: v => setSection("background", { similarity: v }) }));
      b.append(row({ label: "Smoothness", min: 0, max: 100, value: B.smoothness, def: 25, fmt: v => v + "%", onInput: v => setSection("background", { smoothness: v }) }));
      b.append(row({ label: "Spill removal", hint: "Removes the green glow on hair and shoulders", min: 0, max: 100, value: B.spill, def: 60, fmt: v => v + "%", onInput: v => setSection("background", { spill: v }) }));
    } else {
      b.append(row({ label: "Edge softness", min: 0, max: 100, value: B.feather, def: 35, fmt: v => v + "%", onInput: v => setSection("background", { feather: v }) }));
      b.append(row({ label: "Edge position", hint: "Shrink if background peeks through, grow if hair gets cut", min: -50, max: 50, value: B.edge, def: 0, fmt: pm, ends: ["Shrink", "Grow"], onInput: v => setSection("background", { edge: v }) }));
      const st = S.status.stats || {};
      if (st.matte_error) b.append(callout(`The AI cut-out isn't working, so the whole picture is blurred. <b>${esc(st.matte_error)}</b>`, true));
      else if (st.matte_ms) b.append(h(`<div class="perf"><span>AI on ${esc(st.matte_device)} · ${st.matte_ms.toFixed(0)} ms</span></div>`));
    }
  }
  footer(p, resetBtn("background", "Reset background"));
}

// ------------------------------------------------------------------ Face & masks
function facePanel(p) {
  const F = prof().face;
  const b = panelHead(p, "Face & masks", "Auto framing that follows you, AR masks, touch-ups and privacy.", '<span class="chip">AI</span>');
  b.append(h(`<div class="group">Auto framing</div>`));
  b.append(toggleRow("Follow my face", "Smoothly zooms and pans to keep you centred, like a camera operator", F.track, async (on) => { await setSection("face", { track: on }); render(); }));
  if (F.track) {
    b.append(seg([["close", "Close-up"], ["head", "Head"], ["upper", "Upper body"], ["wide", "Wide"]], F.track_zoom, v => setSection("face", { track_zoom: v })));
    b.append(row({ label: "Speed", min: 0, max: 100, value: F.track_speed, def: 50, fmt: v => v + "%", ends: ["Calm", "Snappy"], onInput: v => setSection("face", { track_speed: v }) }));
    b.append(toggleRow("Fit everyone in", "With several people, frame the whole group", F.track_group, on => setSection("face", { track_group: on })));
  }
  b.append(h(`<div class="group">Masks</div>`));
  const lib = S.info.library.masks;
  const g = h(`<div class="gallery three"></div>`);
  const none = h(`<div class="tile masks contain ${!F.mask ? "on" : ""}"><span>None</span></div>`);
  none.onclick = async () => { await setSection("face", { mask: null }); render(); };
  g.append(none);
  for (const m of lib) {
    const t = h(`<div class="tile masks contain ${F.mask === m.id ? "on" : ""}"><img src="${base()}${m.thumb}"><span>${esc(m.name)}</span>${m.custom ? `<button class="x" title="Delete">${icon("trash")}</button>` : ""}</div>`);
    t.onclick = async (e) => {
      if (e.target.closest(".x")) { e.stopPropagation(); confirmBox(`Delete “${m.name}”?`, "Your own mask is removed from AC310 Studio.", "Delete", async () => { S.info.library = await API.delete_mask(m.id); if (F.mask === m.id) prof().face.mask = null; render(); }); return; }
      await setSection("face", { mask: m.id }); render();
    };
    g.append(t);
  }
  const add = h(`<div class="tile add"><div>${icon("upload")}Your own</div></div>`);
  add.onclick = async () => { const r = await API.import_mask(false); if (r && r.error) toast(r.error); else if (r) { S.info.library = r.library; prof().face.mask = r.id; render(); toast("Mask added. Fine-tune where it sits below"); } };
  g.append(add);
  b.append(g);
  const custom = lib.find(m => m.custom && m.id === F.mask);
  if (custom) {
    const part = custom.def.parts[0];
    b.append(h(`<div class="group">Fit “${esc(custom.name)}”</div>`));
    const upd = (k, v) => { part[k] = v; API.update_mask(custom.id, { [k]: v }); };
    b.append(seg([["eyes", "Eyes"], ["top", "Top of head"], ["nose", "Nose"], ["mouth", "Mouth"], ["chin", "Chin"], ["face", "Whole face"]], part.anchor, v => upd("anchor", v)));
    b.append(row({ label: "Size", min: 0.5, max: 8, step: 0.1, value: part.width, def: 2.4, fmt: v => v.toFixed(1) + "×", onInput: v => upd("width", v) }));
    b.append(row({ label: "Left / right", min: -2, max: 2, step: 0.05, value: part.dx, def: 0, fmt: v => v.toFixed(2), onInput: v => upd("dx", v) }));
    b.append(row({ label: "Up / down", min: -3, max: 3, step: 0.05, value: part.dy, def: 0, fmt: v => v.toFixed(2), onInput: v => upd("dy", v) }));
    b.append(row({ label: "Rotate", min: -45, max: 45, step: 1, value: part.rotate || 0, def: 0, fmt: v => v + "°", onInput: v => upd("rotate", v) }));
  } else if (F.mask) {
    b.append(toggleRow("Everyone in the picture", "Off puts the mask on the biggest face only", F.mask_all, on => setSection("face", { mask_all: on })));
  }
  b.append(callout("<b>Your own masks:</b> any PNG with a transparent background works best: glasses, hats, logos. A plain white background is removed automatically."));
  b.append(h(`<div class="group">Touch-up</div>`));
  b.append(row({ label: "Smooth skin", min: 0, max: 100, value: F.beauty, def: 0, fmt: v => v + "%", onInput: v => setSection("face", { beauty: v }) }));
  b.append(row({ label: "Face light", hint: "A soft key light on your face, like a ring light", min: 0, max: 100, value: F.light, def: 0, fmt: v => v + "%", onInput: v => setSection("face", { light: v }) }));
  b.append(row({ label: "Spotlight", hint: "Darkens everything except you", min: 0, max: 100, value: F.spotlight, def: 0, fmt: v => v + "%", onInput: v => setSection("face", { spotlight: v }) }));
  b.append(h(`<div class="group">Privacy</div>`));
  b.append(seg([["off", "Off"], ["blur", "Blur faces"], ["pixelate", "Pixelate faces"]], F.anonymize, v => setSection("face", { anonymize: v })));
  const st = S.status.stats || {};
  if (st.faces !== undefined) b.append(h(`<div class="perf"><span>${st.faces} face${st.faces === 1 ? "" : "s"} found</span>${st.face_ms ? `<span>${st.face_ms.toFixed(0)} ms</span>` : ""}</div>`));
  footer(p, resetBtn("face", "Reset face"));
}

// ------------------------------------------------------------------ Overlays
function overlayPanel(p) {
  const O = prof().overlay;
  const b = panelHead(p, "Overlays", "Name tags, a clock, your logo and frames: broadcast polish for every call.", "");
  b.append(colorRow("Accent colour", O.accent, v => setSection("overlay", { accent: v }), ["#2ee59d", "#3d7bff", "#8b5cf6", "#ff5d8f", "#ffb547", "#ff5468", "#f2f2f2"]));
  b.append(h(`<div class="group">Name tag</div>`));
  const LT = O.lower_third;
  b.append(toggleRow("Show name tag", "A lower-third with your name and role", LT.enabled, async on => { await setSection("overlay", { lower_third: { enabled: on } }); render(); }));
  if (LT.enabled) {
    b.append(textRow("Name", LT.name, "Your name", v => setSection("overlay", { lower_third: { name: v } })));
    b.append(textRow("Title", LT.title, "Role, company or pronouns", v => setSection("overlay", { lower_third: { title: v } })));
    b.append(seg([["modern", "Modern"], ["bold", "Bold"], ["neon", "Neon"], ["minimal", "Minimal"]], LT.style, v => setSection("overlay", { lower_third: { style: v } })));
    b.append(seg([["left", "Left"], ["center", "Centre"]], LT.position, v => setSection("overlay", { lower_third: { position: v } })));
  }
  b.append(h(`<div class="group">Clock</div>`));
  const C = O.clock;
  b.append(toggleRow("Show clock", null, C.enabled, async on => { await setSection("overlay", { clock: { enabled: on } }); render(); }));
  if (C.enabled) {
    b.append(seg([["top-left", "Top left"], ["top-right", "Top right"], ["bottom-right", "Bottom right"]], C.position, v => setSection("overlay", { clock: { position: v } })));
    b.append(toggleRow("24-hour", null, C.h24, on => setSection("overlay", { clock: { h24: on } })));
    b.append(toggleRow("Show date", null, C.date, on => setSection("overlay", { clock: { date: on } })));
  }
  b.append(h(`<div class="group">Logo</div>`));
  const LG = O.logo;
  const lr = toggleRow("Show logo", LG.path ? LG.path.split(/[\\/]/).pop() : "Pick a PNG, ideally with transparency", LG.enabled, async on => { if (on && !LG.path) { const r = await API.pick_logo(); if (r) prof().overlay = r; } else await setSection("overlay", { logo: { enabled: on } }); render(); });
  b.append(lr);
  if (LG.enabled) {
    const pick = h(`<button class="btn small ghost" style="margin-top:4px">${icon("upload")}Choose another image</button>`);
    pick.onclick = async () => { const r = await API.pick_logo(); if (r) { prof().overlay = r; render(); } };
    b.append(pick);
    b.append(seg([["top-left", "Top left"], ["top-right", "Top right"], ["bottom-left", "Bottom left"], ["bottom-right", "Bottom right"]], LG.position, v => setSection("overlay", { logo: { position: v } })));
    b.append(row({ label: "Size", min: 4, max: 40, value: LG.size, def: 14, fmt: v => v + "%", onInput: v => setSection("overlay", { logo: { size: v } }) }));
    b.append(row({ label: "Opacity", min: 10, max: 100, value: LG.opacity, def: 85, fmt: v => v + "%", onInput: v => setSection("overlay", { logo: { opacity: v } }) }));
  }
  b.append(h(`<div class="group">Frame</div>`));
  const BD = O.border;
  b.append(seg([["none", "None"], ["rounded", "Rounded"], ["neon", "Neon"], ["film", "Film"], ["vignette", "Soft"], ["polaroid", "Polaroid"]], BD.style, async v => { await setSection("overlay", { border: { style: v } }); render(); }));
  if (BD.style === "polaroid") b.append(textRow("Caption", BD.caption, "Written under the photo", v => setSection("overlay", { border: { caption: v } })));
  b.append(h(`<div class="group">Be right back</div>`));
  b.append(textRow("Pause message", S.cfg.pause_text, "Be right back", v => { S.cfg.pause_text = v; API.set_pause(S.cfg.paused, v); }));
  b.append(callout("Press <b>B</b> or the <b>Be right back</b> button to freeze your camera behind this card, in every app at once."));
  footer(p, resetBtn("overlay", "Reset overlays"));
}

const PAGES = {
  live: {
    title: "Live view", sub: "Your AC310, de-fisheyed and tuned in real time",
    panel(p) {
      const L = prof().lens;
      p.innerHTML = `<div class="ph"><h2>Quick controls</h2><p>The essentials. Every page has the full set.</p></div><div class="pb"></div><div class="pf"></div>`;
      const b = $(".pb", p);
      b.append(h(`<div class="group">Lens</div>`));
      b.append(toggleRow("Remove fisheye", "Straightens the bent lines at the edges", L.enabled, (on) => setSection("lens", { enabled: on })));
      b.append(row({ label: "Correction", min: 0, max: 100, value: L.strength, def: 85, fmt: v => v + "%", ends: ["Fisheye", "Straight"], onInput: v => setSection("lens", { strength: v }) }));
      b.append(row({ label: "Field of view", min: 0, max: 100, value: L.fill, def: 100, fmt: v => v === 100 ? "Fill" : v + "%", ends: ["Widest", "Fill frame"], onInput: v => setSection("lens", { fill: v }) }));
      if (S.device) {
        b.append(h(`<div class="group">Light</div>`));
        for (const k of ["exposure", "brightness"]) if (S.device.caps[k]) b.append(hwRow(k));
      }
      b.append(h(`<div class="group">Look</div>`));
      b.append(lookGallery(true));
      const f = $(".pf", p);
      const r1 = h(`<button class="btn small ghost">${icon("lens")}Calibrate lens</button>`); r1.onclick = openCalibration;
      const r2 = h(`<button class="btn small ghost">${icon("vcam")}Use in other apps</button>`); r2.onclick = () => go("vcam");
      f.append(r1, r2);
    },
  },
  image: {
    title: "Image", sub: "Hardware settings stored in the camera itself: every app sees them",
    panel(p) {
      p.innerHTML = `<div class="ph"><h2>Camera settings <span class="chip">Hardware</span></h2><p>Applied by the AC310's own processor.</p></div><div class="pb"></div><div class="pf"></div>`;
      const b = $(".pb", p);
      if (!S.device) { b.append(callout("The camera isn't connected. Plug it in and its settings appear here.", true)); return; }
      const names = { light: "Light", color: "Colour", image: "Detail", frame: "Optics" };
      for (const grp of ["light", "color", "image", "frame"]) {
        const keys = HW_ORDER[grp].filter(k => S.device.caps[k]);
        if (!keys.length) continue;
        b.append(h(`<div class="group">${names[grp]}</div>`));
        for (const k of keys) b.append(hwRow(k));
      }
      b.append(callout("<b>Carries over to every app.</b> These live in the camera, so Zoom, Teams, Discord and OBS all get them, even when AC310 Studio is closed."));
      const f = $(".pf", p);
      const r = h(`<button class="btn small ghost">${icon("reset")}Reset all</button>`);
      r.onclick = async () => { S.device = await API.reset_hw(null); render(); toast("Camera settings reset to factory defaults"); };
      const d = h(`<button class="btn small ghost">Driver dialog</button>`); d.onclick = () => API.driver_dialog();
      f.append(r, d);
    },
  },
  lens: {
    title: "Lens correction", sub: "Remove the AC310's fisheye barrel distortion",
    panel(p) {
      const L = prof().lens;
      p.innerHTML = `<div class="ph"><h2>Fisheye removal ${L.calibrated ? '<span class="chip">Calibrated</span>' : '<span class="chip blue">AC310 profile</span>'}</h2><p>Drag Before / after on the preview to compare.</p></div><div class="pb"></div><div class="pf"></div>`;
      const b = $(".pb", p);
      b.append(toggleRow("Correction", "Off shows the raw lens", L.enabled, (on) => setSection("lens", { enabled: on })));
      b.append(h(`<div class="group">Geometry</div>`));
      b.append(row({ label: "Strength", hint: L.calibrated ? "100% = exactly as measured by calibration" : "How straight the lines become", min: 0, max: 100, value: L.strength, def: L.calibrated ? 100 : 85, fmt: v => v + "%", ends: ["Fisheye", "Straight"], onInput: v => setSection("lens", { strength: v }) }));
      if (!L.calibrated) b.append(row({ label: "Lens angle", hint: "Match it to the lens. Straight door frames mean it's right", min: 90, max: 160, value: L.fov, def: 125, fmt: v => v + "°", ends: ["90°", "160°"], onInput: v => setSection("lens", { fov: v }) }));
      b.append(row({ label: "Field of view", hint: "Fill crops the curved edges away; Widest keeps every pixel", min: 0, max: 100, value: L.fill, def: 100, fmt: v => v === 100 ? "Fill" : v + "%", ends: ["Widest", "Fill frame"], onInput: v => setSection("lens", { fill: v }) }));
      b.append(h(`<div class="group">Optical centre</div>`));
      b.append(row({ label: "Horizontal", min: -60, max: 60, value: L.center_x, def: 0, fmt: v => (v > 0 ? "+" : "") + v, onInput: v => setSection("lens", { center_x: v }) }));
      b.append(row({ label: "Vertical", min: -60, max: 60, value: L.center_y, def: 0, fmt: v => (v > 0 ? "+" : "") + v, onInput: v => setSection("lens", { center_y: v }) }));
      b.append(h(`<div class="group">Precision</div>`));
      const cal = h(`<div class="row"><div class="top" style="margin-bottom:6px"><label>${icon("target").replace("<svg", '<svg style="width:16px;height:16px;vertical-align:-3px;margin-right:8px;color:var(--accent)"')}Measure your exact lens</label></div>
        <div class="hint" style="margin:0 0 12px">${L.calibrated ? `Calibrated at ${L.calibrated.w}×${L.calibrated.h}, error ${L.calibrated.rms.toFixed(2)} px.` : "Hold a checkerboard up to the camera for about 30 seconds. Gives a per-lens, laboratory-grade correction."}</div>
        <div style="display:flex;gap:8px"></div></div>`);
      const bb = $("div[style*='display:flex']", cal);
      const c1 = h(`<button class="btn small">${L.calibrated ? "Recalibrate" : "Start calibration"}</button>`); c1.onclick = openCalibration;
      bb.append(c1);
      if (L.calibrated) { const c2 = h(`<button class="btn small ghost">Use AC310 profile</button>`); c2.onclick = async () => { await API.calib_clear(); prof().lens.calibrated = null; render(); }; bb.append(c2); }
      b.append(cal);
      const f = $(".pf", p);
      const r = h(`<button class="btn small ghost">${icon("reset")}Reset lens</button>`);
      r.onclick = async () => { prof().lens = await API.reset_section("lens"); render(); };
      const g = h(`<button class="btn small ghost">${icon("grid")}Line grid</button>`); g.onclick = () => setGrid(S.grid === "lines" ? "off" : "lines");
      f.append(r, g);
    },
  },
  framing: {
    title: "Framing", sub: "Digital zoom, pan and straighten: re-frame without moving the camera",
    panel(p) {
      const F = prof().framing;
      p.innerHTML = `<div class="ph"><h2>Digital framing</h2><p>Done with the lens correction in one pass, so it costs nothing extra.</p></div><div class="pb"></div><div class="pf"></div>`;
      const b = $(".pb", p);
      b.append(row({ label: "Zoom", min: 100, max: 300, step: 1, value: F.zoom, def: 100, fmt: v => (v / 100).toFixed(2) + "×", onInput: v => setSection("framing", { zoom: v }) }));
      b.append(row({ label: "Pan", hint: "Needs zoom, or Field of view below Fill", min: -100, max: 100, value: F.pan, def: 0, fmt: v => (v > 0 ? "→ " : v < 0 ? "← " : "") + Math.abs(v), onInput: v => setSection("framing", { pan: v }) }));
      b.append(row({ label: "Tilt", min: -100, max: 100, value: F.tilt, def: 0, fmt: v => (v > 0 ? "↓ " : v < 0 ? "↑ " : "") + Math.abs(v), onInput: v => setSection("framing", { tilt: v }) }));
      b.append(row({ label: "Straighten", hint: "Level a camera that sits crooked on the monitor", min: -15, max: 15, step: 0.5, value: F.rotate, def: 0, fmt: v => (v > 0 ? "+" : "") + v.toFixed(1) + "°", onInput: v => setSection("framing", { rotate: v }) }));
      b.append(h(`<div class="group">Orientation</div>`));
      b.append(toggleRow("Mirror", "Flip left ↔ right, like looking in a mirror", F.mirror, (on) => { setSection("framing", { mirror: on }); $("#tMirror").classList.toggle("on", on); }));
      b.append(toggleRow("Upside down", "For a camera mounted upside down", F.flip, (on) => setSection("framing", { flip: on })));
      b.append(callout("Framing reaches other apps through the <b>Corrected camera</b>."));
      const f = $(".pf", p);
      const r = h(`<button class="btn small ghost">${icon("reset")}Reset framing</button>`);
      r.onclick = async () => { prof().framing = await API.reset_section("framing"); render(); };
      f.append(r);
    },
  },
  look: { title: "Looks", sub: "Colour grades, previewed live on your own picture", panel: lookPanel },
  effects: { title: "Effects", sub: "Cartoon, comic, VHS, thermal, kaleidoscope and more, live", panel: effectsPanel },
  background: { title: "Background", sub: "Blur, replace or key out your background, no green screen needed", panel: bgPanel },
  face: { title: "Face & masks", sub: "Auto framing that follows you, AR masks and touch-ups", panel: facePanel },
  overlays: { title: "Overlays", sub: "Name tag, clock, logo, frames and a “Be right back” card", panel: overlayPanel },
  vcam: { title: "Corrected camera", sub: "Your corrected, styled picture as a camera in Zoom, Teams, Discord, Meet, OBS…", page: renderVcam },
  profiles: { title: "Profiles", sub: "Complete setups: camera settings, lens, framing and look, switched in one click", page: renderProfiles },
  settings: { title: "Settings", sub: "Startup, background behaviour, capture quality", page: renderSettings },
};
const ORDER = ["live", "image", "lens", "framing", "look", "effects", "background", "face", "overlays", "vcam", "profiles", "settings"];

// ------------------------------------------------------------------ full pages
function renderVcam(pg) {
  const V = S.cfg.vcam, on = V.enabled, st = S.status, cam = S.info.camera || {};
  pg.innerHTML = "";
  const nativeReady = cam.installed && V.native;
  const camName = nativeReady ? "AC310 Studio Camera" : "OBS Virtual Camera";
  const hero = h(`<div class="card hero ${on ? "on" : ""}">
    <div class="big">${icon("vcam")}</div>
    <div style="flex:1;position:relative">
      <h2>${on ? "Corrected camera is on" : "Corrected camera is off"}</h2>
      <p>${on ? `In your video app, choose <b style="color:#fff">${camName}</b> as the camera. It shows the AC310 with the fisheye removed, plus your look, effects, background, mask and overlays, exactly like the preview here.`
        : "Turn it on to send everything you set up here to other apps. Your hardware settings (exposure, colour…) already reach every app without it."}</p>
      <div style="display:flex;gap:10px;align-items:center"></div>
    </div></div>`);
  const btn = h(`<button class="btn ${on ? "" : "primary"}">${on ? "Turn off" : "Turn on corrected camera"}</button>`);
  btn.onclick = toggleVcam;
  $("div[style*='display:flex']", hero).append(btn);
  pg.append(hero);
  const g = h(`<div class="grid2" style="margin-top:20px"></div>`);

  // the built-in camera
  const n = h(`<div class="card section"><h3>AC310 Studio Camera <span class="chip">Built in</span></h3>
    <p>AC310 Studio's own camera. Works in every app, including the Windows Camera app and the new Teams. OBS isn't needed.</p>
    <div class="stat"><div><small>Driver</small><b style="color:${cam.installed ? "var(--accent)" : "var(--sub)"}">${!cam.supported ? "Needs Windows 11" : cam.installed ? (cam.needs_update ? "Update ready" : "Installed") : "Not installed"}</b></div>
      <div><small>In use by an app</small><b>${st.stats && st.stats.consumer ? st.stats.consumer.join("×") : "No"}</b></div></div>
    <div class="line" style="margin-top:12px"><div class="l"><b>Send to AC310 Studio Camera</b><span>Starts by itself whenever an app opens the camera</span></div></div>
    <div class="subrow"></div></div>`);
  $(".line", n).append(sw(V.native, async v => { S.cfg.vcam = await API.set_vcam_targets(v, null); renderVcam(pg); }));
  const sr = $(".subrow", n);
  if (cam.supported && (!cam.installed || cam.needs_update)) {
    const ib = h(`<button class="btn small primary">${icon("download")}${cam.installed ? "Update camera driver" : "Install AC310 Studio Camera"}</button>`);
    ib.onclick = async () => {
      ib.disabled = true; ib.textContent = "Waiting for Windows…";
      const r = await API.cam_install();
      S.info.camera = r.state || S.info.camera;
      toast(r.ok ? "AC310 Studio Camera installed: pick it in any app" : (r.error || "Not installed"));
      renderVcam(pg);
    };
    sr.append(ib);
  } else if (cam.installed) {
    const ub = h(`<button class="btn small ghost danger">Uninstall</button>`);
    ub.onclick = () => confirmBox("Remove AC310 Studio Camera?", "Apps won't see it any more. You can reinstall it here at any time.", "Remove", async () => { const r = await API.cam_uninstall(); S.info.camera = r.state; renderVcam(pg); });
    sr.append(ub);
  }
  if (cam.supported && !cam.installed) n.append(callout("Installing asks Windows for permission once (an admin prompt). It adds a small camera driver; nothing runs until an app opens the camera."));
  g.append(n);

  // status
  const a = h(`<div class="card section"><h3>Output</h3><p>What your apps are getting right now.</p>
    <div class="stat"><div><small>State</small><b style="color:${on ? (st.vcam ? "var(--accent)" : "var(--warn)") : "var(--sub)"}">${on ? (st.vcam ? "Streaming" : "Ready") : "Off"}</b></div>
    <div><small>Rate</small><b>${on && st.vcam ? (st.vcam_fps || 0).toFixed(0) + " fps" : "—"}</b></div><div><small>Effects</small><b>${st.stats && st.stats.render_ms ? st.stats.render_ms.toFixed(0) + " ms" : "—"}</b></div></div>
    ${st.vcam_error ? `<div class="callout warn" style="margin-top:14px">${icon("info")}<div>${esc(st.vcam_error)}</div></div>` : ""}
    ${!cam.installed && S.info.vcam_installed ? `<div class="callout" style="margin-top:14px">${icon("info")}<div>Until AC310 Studio Camera is installed, the picture goes to <b>OBS Virtual Camera</b> instead.</div></div>` : ""}
  </div>`);
  if (S.info.vcam_installed) {
    const adv = h(`<details class="adv"><summary>OBS Studio (optional)</summary>
      <div class="line"><div class="l"><b>Also send to OBS Virtual Camera</b><span>Only needed for OBS scenes or apps that can't see AC310 Studio Camera</span></div></div>
      <div class="line"><div class="l"><b>OBS output size</b><span>The size OBS Virtual Camera sends</span></div></div>
      <div class="line"><div class="l"><b>Keep it running when this window is closed</b><span>AC310 Studio Camera always starts on demand by itself</span></div></div></details>`);
    adv.open = !!V.obs;
    const lines = $$(".line", adv);
    lines[0].append(sw(V.obs, async v => { S.cfg.vcam = await API.set_vcam_targets(null, v); }));
    const sel = h(`<select class="dd"><option value="1280x720x30">1280 × 720 · 30 fps</option><option value="1920x1080x30">1920 × 1080 · 30 fps</option></select>`);
    sel.value = `${V.width}x${V.height}x${V.fps}`;
    sel.onchange = async () => { const [w, hh, f] = sel.value.split("x"); S.cfg.vcam = await API.set_vcam_format(+w, +hh, +f); toast("Output format changed"); };
    lines[1].append(sel);
    lines[2].append(sw(V.keep_running, (v) => { S.cfg.vcam.keep_running = v; API.set_setting("vcam_keep_running", v); }));
    a.append(adv);
  }
  g.append(a);
  const b = h(`<div class="card section" style="grid-column:1/-1"><h3>How to use it</h3><p>Once, in each app.</p>
    <ol class="steps"><li>Turn the corrected camera on (here or from the tray icon).</li><li>Open your video app's camera / video settings.</li><li>Pick <b>${camName}</b> instead of “webcam AC310”.</li></ol>
    <div class="apps"><span>Zoom</span><span>Microsoft Teams</span><span>Discord</span><span>Google Meet</span><span>Windows Camera</span><span>Slack</span><span>Chrome / Edge</span></div>
    <div class="callout" style="margin-top:16px">${icon("info")}<div>With the window closed, the tray icon starts the corrected picture by itself as soon as an app opens AC310 Studio Camera, and stops it again afterwards.</div></div></div>`);
  g.append(b);
  pg.append(g);
}

function swatchFor(p) {
  const th = S.thumbs && S.thumbs.looks && S.thumbs.looks[p.tone.look || "Natural"];
  if (th) return `center/cover url(${th})`;
  let hsh = 0; for (const c of p.name) hsh = (hsh * 31 + c.charCodeAt(0)) % 360;
  const t = p.tone, w = t.warmth || 0, v = t.vibrance || 0;
  const hue1 = (hsh + 180 - w) % 360, hue2 = (hsh + 20 + w * .3) % 360, s = Math.max(5, 45 + v * .4);
  return `linear-gradient(135deg,hsl(${hue1} ${s}% ${18 + (t.exposure || 0) * .08}%),hsl(${hue2} ${s}% ${48 + (t.exposure || 0) * .1}%))`;
}

function renderProfiles(pg) {
  pg.innerHTML = "";
  const grid = h(`<div class="grid3"></div>`);
  for (const p of S.cfg.profiles) {
    const on = p.name === S.cfg.active;
    const hwn = Object.keys(p.hardware || {}).length;
    const c = h(`<div class="card pcard ${on ? "on" : ""}">
      <div class="sw" style="background:${swatchFor(p)}"></div>
      <h4>${esc(p.name)} ${on ? '<span class="chip">Active</span>' : ""}</h4>
      <div class="meta">Lens ${p.lens.enabled ? p.lens.strength + "%" : "off"}${p.lens.calibrated ? " · calibrated" : ""} · ${p.framing.zoom > 100 ? (p.framing.zoom / 100).toFixed(2) + "× zoom · " : ""}${hwn ? hwn + " camera settings" : "camera defaults"}</div>
      <div class="acts"><button data-a="rename">Rename</button><button data-a="dup">Duplicate</button><button data-a="export">Export</button><button data-a="del">Delete</button></div></div>`);
    c.onclick = async (e) => {
      const a = e.target.dataset.a;
      if (!a) { if (!on) await selectProfile(p.name); return; }
      e.stopPropagation();
      if (a === "rename") ask("Rename profile", p.name, async (n) => { const r = await API.rename_profile(p.name, n); if (r) { S.cfg = r; render(); } });
      if (a === "dup") { await selectProfile(p.name); const r = await API.new_profile(p.name + " copy", true); apply(r); toast("Profile duplicated"); }
      if (a === "export") { if (await API.export_profile(p.name)) toast("Profile exported"); }
      if (a === "del") confirmBox(`Delete “${p.name}”?`, "This can't be undone.", "Delete", async () => { const r = await API.delete_profile(p.name); if (r) apply(r); else toast("Keep at least one profile"); });
    };
    grid.append(c);
  }
  const add = h(`<div class="card pcard add"><div>${icon("plus")}<div style="font-weight:600;color:#fff">New profile</div><div style="font-size:12.5px;margin-top:4px">Saves everything as it is right now</div></div></div>`);
  add.onclick = () => ask("New profile", "My setup", async (n) => { apply(await API.new_profile(n, true)); toast(`Profile “${n}” created`); });
  grid.append(add);
  pg.append(grid);
  const imp = h(`<div style="margin-top:18px;display:flex;gap:10px"><button class="btn small ghost">Import profile…</button></div>`);
  $("button", imp).onclick = async () => { const r = await API.import_profile(); if (r && r.error) toast(r.error); else if (r) { apply(r); toast("Profile imported"); } };
  pg.append(imp);
}

function renderSettings(pg) {
  const c = S.cfg;
  pg.innerHTML = "";
  const g = h(`<div class="grid2"></div>`);
  const a = h(`<div class="card section"><h3>Background</h3><p>What stays running when the window is closed. The window itself always exits completely.</p>
    <div class="choice"><div data-v="tray"><b>Tray helper <em>~3 MB</em></b><span>Re-applies your profile when the camera is plugged in or the PC wakes. Quick profile switching from the tray.</span></div>
    <div data-v="none"><b>Nothing <em>0 MB</em></b><span>Settings are applied at sign-in, then it exits. The camera remembers them until it's unplugged.</span></div></div>
    <div class="line"><div class="l"><b>Start with Windows</b><span>Applies your profile at sign-in</span></div></div></div>`);
  $$(".choice > div", a).forEach(d => {
    d.classList.toggle("on", d.dataset.v === c.background);
    d.onclick = async () => { $$(".choice > div", a).forEach(x => x.classList.remove("on")); d.classList.add("on"); S.cfg = await API.set_setting("background", d.dataset.v); toast(d.dataset.v === "tray" ? "Tray helper on" : "No background process"); };
  });
  $(".line", a).append(sw(c.start_with_windows, async (v) => { S.cfg = await API.set_setting("start_with_windows", v); }));
  const b = h(`<div class="card section"><h3>Capture</h3><p>The resolution AC310 Studio reads from the camera.</p>
    <div class="line"><div class="l"><b>Quality</b><span>1440p is the sensor's real maximum. Its “4K” mode is upscaled and drops to 20 fps.</span></div></div>
    <div class="line"><div class="l"><b>Captures folder</b><span>${esc(S.info.captures)}</span></div></div></div>`);
  const q = h(`<select class="dd"><option value="2560x1440x30">1440p · 30 fps (best)</option><option value="1920x1080x30">1080p · 30 fps</option><option value="1280x720x30">720p · 30 fps (lightest)</option><option value="3840x2160x30">2160p · 20 fps (upscaled)</option></select>`);
  q.value = `${c.capture.width}x${c.capture.height}x${c.capture.fps}`;
  q.onchange = async () => { const [w, hh, f] = q.value.split("x"); S.cfg.capture = await API.set_capture(+w, +hh, +f); toast("Capture quality changed"); };
  $$(".line", b)[0].append(q);
  const of = h(`<button class="btn small ghost">${icon("folder")}Open</button>`); of.onclick = () => API.open_captures();
  $$(".line", b)[1].append(of);
  const d = S.device;
  const cdev = h(`<div class="card section"><h3>Camera</h3><p>What Windows reports.</p>
    <div class="line"><div class="l"><b>${esc(d ? d.name : "Not connected")}</b><span style="word-break:break-all">${esc(d ? d.path : "Plug in the AC310")}</span></div></div>
    <div class="line"><div class="l"><b>Hardware controls</b><span>${d ? Object.values(d.caps).map(x => x.label).join(", ") : "—"}</span></div></div>
    <div class="line"><div class="l"><b>Driver property sheet</b><span>The camera driver's own dialog</span></div></div></div>`);
  const dd = h(`<button class="btn small ghost">Open</button>`); dd.onclick = () => API.driver_dialog();
  $$(".line", cdev)[2].append(dd);
  const e = h(`<div class="card section"><h3>About</h3><p>${esc(S.info.app)} ${esc(S.info.version)} for the AOC AC310 webcam.</p>
    <div class="line"><div class="l"><b>Restore this profile to defaults</b><span>Camera settings, lens, framing and look</span></div></div>
    <div class="line"><div class="l"><b>Quit completely</b><span>Closes the window, the tray helper and the corrected camera</span></div></div></div>`);
  const fr = h(`<button class="btn small ghost danger">Restore</button>`);
  fr.onclick = () => confirmBox("Restore defaults?", `Resets “${c.active}” and the camera to factory settings.`, "Restore", async () => { apply(await API.factory_reset()); toast("Defaults restored"); });
  const qa = h(`<button class="btn small ghost danger">Quit</button>`); qa.onclick = () => API.quit_all();
  $$(".line", e)[0].append(fr); $$(".line", e)[1].append(qa);
  const u = h(`<div class="card section"><h3>Updates</h3><p>New versions come from this app's GitHub releases and are checked against GitHub's checksum before installing.</p>
    <div class="stat"><div><small>This version</small><b>${esc(S.info.version)}</b></div><div><small>Latest</small><b id="ulatest">…</b></div></div>
    <div id="ustate"></div>
    <div class="line" style="margin-top:12px"><div class="l"><b>Check for updates automatically</b><span>One small request to GitHub when the window opens</span></div></div>
    <div class="line"><div class="l"><b>Install updates automatically</b><span>Downloads and restarts the app by itself when a new version is out</span></div></div>
    <div class="subrow"></div></div>`);
  const ul = $$(".line", u);
  API.update_state().then(us => {
    ul[0].append(sw(us.auto_check, v => API.set_update_opt("auto_check", v)));
    ul[1].append(sw(us.auto_install, v => API.set_update_opt("auto_install", v)));
    drawUpdate(u, us);
    if (!us.checked && us.auto_check) API.update_check().then(r => drawUpdate(u, r));
  });
  g.append(a, b, cdev, u, e);
  pg.append(g);
}

function drawUpdate(card, us) {
  if (!card.isConnected && S.page !== "settings") return;
  $("#ulatest", card).textContent = us.latest || (us.status === "checking" ? "Checking…" : "—");
  const st = $("#ustate", card), sr = $(".subrow", card);
  const msg = { uptodate: "You're on the latest version.", available: `Version ${us.latest} is available.`, downloading: "Downloading the update…", installing: "Installing: the app restarts in a moment.", error: us.error, checking: "Checking GitHub…" }[us.status];
  st.innerHTML = msg ? `<div class="callout ${us.status === "error" ? "warn" : ""}" style="margin-bottom:0">${icon("info")}<div>${esc(msg)}${us.status === "downloading" ? `<div class="bar"><i style="width:${(us.progress * 100).toFixed(0)}%"></i></div>` : ""}</div></div>` : "";
  if (us.status === "available" && us.notes) st.append(h(`<div class="notes">${esc(us.notes)}</div>`));
  sr.innerHTML = "";
  const chk = h(`<button class="btn small ghost">${icon("reset")}Check now</button>`);
  chk.onclick = async () => { drawUpdate(card, { ...us, status: "checking" }); drawUpdate(card, await API.update_check()); };
  const inst = h(`<button class="btn small primary">${icon("download")}Update now</button>`);
  inst.onclick = () => startUpdate(card);
  if (us.status === "available") sr.append(us.can_install ? inst : h(`<button class="btn small primary">Open download page</button>`));
  if (us.status === "available" && !us.can_install) sr.lastChild.onclick = () => API.open_url(us.page);
  if (!["downloading", "installing", "checking"].includes(us.status)) sr.append(chk);
}

let updT = 0;
async function startUpdate(card) {
  await API.update_install();
  clearInterval(updT);
  updT = setInterval(async () => {
    const us = await API.update_state();
    if (card && card.isConnected) drawUpdate(card, us);
    else if (us.status === "downloading") toast(`Downloading update… ${(us.progress * 100).toFixed(0)}%`);
    if (us.status === "error") { clearInterval(updT); toast(us.error); }
  }, 500);
}
window.autoUpdate = () => { toast("Installing the new version of AC310 Studio…"); startUpdate(null); };

// ------------------------------------------------------------------ dialogs
function modal(html, cls = "") {
  const d = $("#dialog"); d.className = "dialog " + cls; d.innerHTML = html;
  $("#modal").classList.add("show");
  return d;
}
function closeModal() { $("#modal").classList.remove("show"); }
function ask(title, value, fn) {
  const d = modal(`<div class="dh"><h2>${esc(title)}</h2></div><div class="db"><input type="text" maxlength="40"></div>
    <div class="df"><button class="btn small ghost" data-x>Cancel</button><button class="btn small primary" data-ok>Save</button></div>`, "sm");
  const inp = $("input", d); inp.value = value; setTimeout(() => { inp.focus(); inp.select(); }, 30);
  const ok = () => { const v = inp.value.trim(); if (v) { closeModal(); fn(v); } };
  $("[data-ok]", d).onclick = ok; $("[data-x]", d).onclick = closeModal;
  inp.onkeydown = (e) => { if (e.key === "Enter") ok(); if (e.key === "Escape") closeModal(); };
}
function confirmBox(title, text, okText, fn) {
  const d = modal(`<div class="dh"><h2>${esc(title)}</h2><p>${esc(text)}</p></div><div class="df"><button class="btn small ghost" data-x>Cancel</button><button class="btn small primary" data-ok>${esc(okText)}</button></div>`, "sm");
  $("[data-ok]", d).onclick = () => { closeModal(); fn(); }; $("[data-x]", d).onclick = closeModal;
}

// calibration wizard
let calT = 0;
async function openCalibration() {
  await API.calib_start();
  const C = 2 * Math.PI * 64;
  const d = modal(`<div class="dh"><h2>Lens calibration</h2><p>Show a checkerboard to the camera: on a tablet or phone at full brightness, or printed. Move it around the whole picture, including the corners.</p></div>
    <div class="db"><div class="calview"><div class="frame" style="aspect-ratio:16/9"><img src="${base()}/raw" style="position:absolute;inset:0;width:100%;height:100%;object-fit:contain"><canvas class="overlay" id="calcv"></canvas></div>
    <div><div class="progress"><svg viewBox="0 0 150 150"><circle cx="75" cy="75" r="64" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="10"/>
      <circle id="calring" cx="75" cy="75" r="64" fill="none" stroke="url(#lg)" stroke-width="10" stroke-linecap="round" stroke-dasharray="${C}" stroke-dashoffset="${C}" style="transition:stroke-dashoffset .5s"/></svg>
      <div class="num"><div><span id="calnum">0</span><small id="calof">of 14 views</small></div></div></div>
      <div class="callout" id="calmsg" style="margin:0">${icon("info")}<div>Hold the checkerboard up to the camera</div></div>
      <button class="btn small ghost" id="calboard" style="margin-top:12px;width:100%;justify-content:center">${icon("target")}Show checkerboard</button></div></div></div>
    <div class="df"><button class="btn small ghost" data-x>Cancel</button><button class="btn small primary" data-ok disabled style="opacity:.4">Apply calibration</button></div>`);
  $("#calboard").onclick = () => API.checkerboard();
  $("[data-x]", d).onclick = () => { clearInterval(calT); API.calib_cancel(); closeModal(); };
  const okb = $("[data-ok]", d);
  okb.onclick = async () => { clearInterval(calT); const l = await API.calib_apply(); if (l) { prof().lens = l; closeModal(); render(); toast("Lens calibrated: your exact lens is now corrected"); } };
  clearInterval(calT);
  calT = setInterval(async () => {
    const st = (await API.status()).calib;
    if (!st || !$("#calcv")) return;
    $("#calnum").textContent = st.count; $("#calof").textContent = `of ${st.needed} views`;
    $("#calring").style.strokeDashoffset = C * (1 - Math.min(1, st.count / st.needed));
    $("#calmsg div").textContent = st.message;
    const cv = $("#calcv"), r = cv.getBoundingClientRect(); cv.width = r.width; cv.height = r.height;
    const x = cv.getContext("2d");
    for (const [cx, cy] of st.coverage) { x.fillStyle = "rgba(46,229,157,.18)"; x.beginPath(); x.arc(cx * cv.width, cy * cv.height, 26, 0, 7); x.fill(); }
    if (st.corners) { x.fillStyle = st.found ? "#2ee59d" : "#ffb547"; for (const [px, py] of st.corners) { x.beginPath(); x.arc(px * cv.width, py * cv.height, 3, 0, 7); x.fill(); } }
    if (st.done) { okb.disabled = false; okb.style.opacity = 1; }
  }, 300);
}

// ------------------------------------------------------------------ stage
function setGrid(mode) {
  S.grid = mode; $("#tGrid").classList.toggle("on", mode !== "off");
  $("#tGrid span").textContent = mode === "lines" ? "Line grid" : "Grid";
  drawOverlay();
}
function drawOverlay() {
  const cv = $("#overlay"), r = cv.getBoundingClientRect();
  cv.width = r.width * devicePixelRatio; cv.height = r.height * devicePixelRatio;
  const x = cv.getContext("2d"); x.clearRect(0, 0, cv.width, cv.height);
  if (S.grid === "off") return;
  x.lineWidth = devicePixelRatio;
  const n = S.grid === "lines" ? [12, 7] : [3, 3];
  x.strokeStyle = S.grid === "lines" ? "rgba(46,229,157,.45)" : "rgba(255,255,255,.35)";
  for (let i = 1; i < n[0]; i++) { const px = Math.round(cv.width * i / n[0]) + .5; x.beginPath(); x.moveTo(px, 0); x.lineTo(px, cv.height); x.stroke(); }
  for (let i = 1; i < n[1]; i++) { const py = Math.round(cv.height * i / n[1]) + .5; x.beginPath(); x.moveTo(0, py); x.lineTo(cv.width, py); x.stroke(); }
}
function setCompare(on) {
  S.compare = on; $("#stage").classList.toggle("compare", on); $("#tCompare").classList.toggle("on", on);
  $("#raw").src = on ? `${base()}/raw` : "";
}
function initStage() {
  $("#live").src = `${base()}/live`;
  const frame = $("#frame");
  const setSplit = (e) => { const r = frame.getBoundingClientRect(); S.split = Math.max(0, Math.min(100, (e.clientX - r.left) / r.width * 100)); frame.style.setProperty("--split", S.split + "%"); };
  $("#splitter").addEventListener("pointerdown", (e) => { $("#splitter").setPointerCapture(e.pointerId); setSplit(e); $("#splitter").onpointermove = setSplit; });
  $("#splitter").addEventListener("pointerup", () => { $("#splitter").onpointermove = null; });
  frame.addEventListener("pointerdown", (e) => { if (S.compare && e.target === $("#live") || e.target === $("#raw")) setSplit(e); });
  $("#tCompare").onclick = () => setCompare(!S.compare);
  $("#tGrid").onclick = () => setGrid(S.grid === "off" ? "thirds" : S.grid === "thirds" ? "lines" : "off");
  $("#tMirror").onclick = async () => { const v = !prof().framing.mirror; await setSection("framing", { mirror: v }); $("#tMirror").classList.toggle("on", v); if (S.page === "framing") render(); };
  $("#tSnap").onclick = snapshot;
  $("#tPause").onclick = togglePause;
  $("#tRec").onclick = async () => { const r = await API.toggle_record(); if (r.error) toast(r.error); else if (!r.recording) toast("Video saved", "Show", () => API.open_captures(r.path)); };
  $("#tFolder").onclick = () => API.open_captures();
  $("#tFull").onclick = () => document.fullscreenElement ? document.exitFullscreen() : $("#viewport").requestFullscreen();
  new ResizeObserver(fitFrame).observe($("#viewport"));
}
function fitFrame() {
  const vp = $("#viewport"), fr = $("#frame"), sz = S.status.size || [16, 9];
  const ar = (sz[0] && sz[1]) ? sz[0] / sz[1] : 16 / 9;
  const W = vp.clientWidth, H = vp.clientHeight;
  let w = W, hh = W / ar; if (hh > H) { hh = H; w = H * ar; }
  fr.style.width = w + "px"; fr.style.height = hh + "px"; fr.style.aspectRatio = "auto";
  drawOverlay();
}
async function togglePause() {
  const r = await API.set_pause(!S.cfg.paused);
  S.cfg.paused = r.paused;
  $("#tPause").classList.toggle("paused", r.paused);
  toast(r.paused ? `Paused: everyone sees “${r.pause_text}”` : "Camera back on");
}
async function snapshot() {
  const p = await API.snapshot();
  const f = $("#flash"); f.classList.remove("go"); void f.offsetWidth; f.classList.add("go");
  if (p) toast("Snapshot saved", "Show", () => API.open_captures(p)); else toast("No video yet");
}

// ------------------------------------------------------------------ status
let lastSize = "";
async function poll() {
  try {
    const st = await API.status();
    S.status = st;
    if (st.active !== S.cfg.active) {   // changed from the tray
      S.cfg.active = st.active; const r = await API.select_profile(st.active, false); if (r) apply(r, true);
    }
    if (st.vcam_enabled !== S.cfg.vcam.enabled && !S.vcamBusy) { S.cfg.vcam.enabled = st.vcam_enabled; render(); }   // switched from the tray
    if (st.device_rev !== S.devRev) {   // plugged in again: show the settings it has now
      const first = S.devRev === undefined; S.devRev = st.device_rev;
      if (!first || st.device_rev) { S.device = await API.device(); if (S.page !== "vcam") render(); }
    }
    $("#dark").classList.toggle("show", !!st.dark && !st.paused);
    const chip = $("#livechip");
    chip.className = "livechip" + (st.paused ? " paused" : st.vcam ? " vcam" : st.camera === "live" ? " live" : "");
    S.cfg.paused = st.paused;
    $("#tPause").classList.toggle("paused", !!st.paused);
    $("#tPause span").textContent = st.paused ? "Resume camera" : "Be right back";
    chip.querySelector("span").textContent = st.paused ? "PAUSED · BE RIGHT BACK" : st.camera === "live" ? (st.vcam ? `LIVE · VIRTUAL CAM · ${Math.round(st.fps)} FPS` : `LIVE · ${Math.round(st.fps)} FPS`)
      : st.camera === "busy" ? "CAMERA IN USE" : st.camera === "missing" ? "NO CAMERA" : "CONNECTING";
    const conn = $("#pconn");
    conn.className = "pill " + (st.camera === "live" ? "ok" : st.camera === "busy" ? "warn" : st.camera === "missing" ? "bad" : "");
    $("b", conn).textContent = { live: "Connected", busy: "In use", missing: "Not found", starting: "Connecting" }[st.camera] || "Connecting";
    const res = $("#pres"); res.className = "pill " + (st.vcam ? "ok" : "");
    $("b", res).textContent = st.size && st.size[1] ? `${st.size[1]}p` + (st.vcam ? " · Virtual" : "") : "—";
    $("#led").style.fill = $("#ledglow").style.fill = st.camera === "live" ? "#2ee59d" : st.camera === "busy" ? "#ffb547" : "#ff5468";
    $("#vbadge").classList.toggle("hidden", !st.vcam);
    $("#tRec").classList.toggle("on", st.recording);
    $("#tRec span").textContent = st.recording ? fmtTime(st.rec_seconds) : "Record";
    const L = prof().lens;
    $("#hud").innerHTML = st.camera === "live" ? `<span>${st.size[0]}×${st.size[1]}</span><span>${st.fps.toFixed(0)} fps</span>${L.enabled ? `<span class="acc">FISHEYE ${L.strength}%</span>` : ""}` : "";
    const empty = $("#empty");
    empty.classList.toggle("show", st.camera !== "live");
    if (st.camera !== "live") {
      $("#ering").classList.toggle("stop", st.camera !== "starting");
      $("#etitle").textContent = st.camera === "busy" ? "Another app is using the camera" : st.camera === "missing" ? "The AC310 isn't connected" : "Starting the camera…";
      $("#etext").textContent = st.camera === "busy" ? "Close it to see the preview here. Tip: turn on Corrected camera and pick “AC310 Studio Camera” in that app, then both can run at once."
        : st.camera === "missing" ? "Plug it into a USB port. It's picked up automatically." : "";
    }
    if (String(st.size) !== lastSize) { lastSize = String(st.size); fitFrame(); }
    if (S.page === "vcam" && (st.vcam !== S._lastV || Math.round(st.vcam_fps) !== S._lastF)) { S._lastV = st.vcam; S._lastF = Math.round(st.vcam_fps); renderVcam($("#page")); }
    $("#devsub").textContent = S.device ? (st.camera === "live" ? `USB video · ${st.size[0]}×${st.size[1]} · ${Math.round(st.fps)} fps` : "USB video") : "Looking for the camera…";
  } catch (e) { /* window closing */ }
}
const fmtTime = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

// ------------------------------------------------------------------ navigation & header
function go(page) {
  S.page = page;
  $$("#nav a").forEach(a => a.classList.toggle("on", a.dataset.p === page));
  render();
}
function render() {
  const P = PAGES[S.page];
  $("#title").textContent = P.title; $("#subtitle").textContent = P.sub;
  $("#profname").textContent = S.cfg.active;
  const full = !!P.page;
  $("#stage").classList.toggle("hidden", full); $("#panel").classList.toggle("hidden", full); $("#page").classList.toggle("hidden", !full);
  if (full) { P.page($("#page")); $("#page").classList.remove("fadein"); void $("#page").offsetWidth; $("#page").classList.add("fadein"); }
  else { const pn = $("#panel"); P.panel(pn); pn.classList.remove("fadein"); void pn.offsetWidth; pn.classList.add("fadein"); fitFrame(); }
  const pb = $("#primary"), on = S.cfg.vcam.enabled;
  pb.innerHTML = `${icon("vcam")}${on ? "Corrected camera on" : "Corrected camera"}`;
  pb.className = "btn " + (on ? "" : "primary");
  $("#tMirror").classList.toggle("on", !!prof().framing.mirror);
}
async function toggleVcam() {
  const want = !S.cfg.vcam.enabled;
  S.vcamBusy = true;
  let r;
  try { r = await API.set_vcam(want); S.cfg.vcam.enabled = want && r.ok; } finally { S.vcamBusy = false; }
  if (!r.ok && want) toast(r.error || "Couldn't start the corrected camera");
  else toast(want ? `Corrected camera on: choose “${S.info.camera && S.info.camera.installed && S.cfg.vcam.native ? "AC310 Studio Camera" : "OBS Virtual Camera"}” in your app` : "Corrected camera off");
  render();
}
function apply(r, quiet) {
  if (!r) return;
  S.cfg = r.cfg || r; if (r.device !== undefined) S.device = r.device;
  render();
  if (!quiet) $("#profname").textContent = S.cfg.active;
}
async function selectProfile(name) {
  apply(await API.select_profile(name));
  toast(`Profile: ${name}`);
}
function buildProfileMenu() {
  const m = $("#profmenu"); m.innerHTML = "";
  for (const p of S.cfg.profiles) {
    const it = h(`<div class="${p.name === S.cfg.active ? "on" : ""}">${esc(p.name)}</div>`);
    it.onclick = (e) => { e.stopPropagation(); m.classList.remove("open"); if (p.name !== S.cfg.active) selectProfile(p.name); };
    m.append(it);
  }
  m.append(h("<hr>"));
  const n = h(`<div>New profile…</div>`); n.onclick = (e) => { e.stopPropagation(); m.classList.remove("open"); ask("New profile", "My setup", async (v) => { apply(await API.new_profile(v, true)); toast(`Profile “${v}” created`); }); };
  const mg = h(`<div>Manage profiles</div>`); mg.onclick = (e) => { e.stopPropagation(); m.classList.remove("open"); go("profiles"); };
  m.append(n, mg);
}

// ------------------------------------------------------------------ boot
async function boot() {
  API = window.pywebview.api;
  const info = await API.init();
  S.info = info; S.cfg = info.cfg; S.device = info.device;
  // window chrome
  $("#drag").addEventListener("mousedown", (e) => { if (e.button === 0 && e.detail === 1) API.win_drag(); });
  $("#drag").addEventListener("dblclick", () => API.win_max());
  $("#wmin").onclick = () => API.win_min();
  $("#wmax").onclick = () => API.win_max();
  $("#wclose").onclick = () => API.win_close();
  $$("#nav a").forEach(a => a.onclick = () => go(a.dataset.p));
  $$("#nav a").forEach(a => { a.title = (a.querySelector("svg")?.nextSibling?.textContent || a.textContent).trim(); });   // names for the icon-only menu in narrow windows
  $("#profsel").onclick = () => { buildProfileMenu(); $("#profmenu").classList.toggle("open"); };
  document.addEventListener("click", (e) => { if (!$("#profsel").contains(e.target)) $("#profmenu").classList.remove("open"); });
  $("#primary").onclick = toggleVcam;
  $("#modal").addEventListener("mousedown", (e) => { if (e.target.id === "modal") { clearInterval(calT); API.calib_cancel(); closeModal(); } });
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || (e.key === " " && e.target.closest("button"))) return;
    if (e.ctrlKey && /^[1-9]$/.test(e.key)) { e.preventDefault(); go(ORDER[+e.key - 1]); return; }
    if (e.ctrlKey || e.altKey) return;
    const k = e.key.toLowerCase();
    if (k === "c") setCompare(!S.compare);
    else if (k === "g") $("#tGrid").click();
    else if (k === "b") togglePause();
    else if (e.key === " " && !e.target.closest(".slider")) { e.preventDefault(); snapshot(); }
    else if (e.key === "Escape") closeModal();
  });
  document.addEventListener("contextmenu", e => e.preventDefault());
  initStage();
  go(PAGES[info.start_page] ? info.start_page : "live");
  setGrid(/lines/.test(info.start_view) ? "lines" : /thirds/.test(info.start_view) ? "thirds" : "off");
  if (/compare/.test(info.start_view)) setCompare(true);
  poll(); setInterval(poll, 600);
  if (info.updated) toast(`Updated to AC310 Studio ${info.version}`);
  loadThumbs("looks");
}
window.addEventListener("pywebviewready", boot);
