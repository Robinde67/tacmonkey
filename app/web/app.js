/* TACMonkey 2.0 window: every page draws from api.py (window.pywebview.api, or web_bridge.py's
   /api/<method> in a plain browser). poll() a few times a second brings log lines, status and the
   queue's progress; a page is redrawn when its data changes, never per log line. */
"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const num = n => n == null ? "–" : Number(n).toLocaleString("en");
const clock = s => { s = Math.max(0, s | 0); const h = s / 3600 | 0, m = (s / 60 | 0) % 60, x = s % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0"); };
const bare = s => String(s ?? "").replace(/^\d\d:\d\d:\d\d /, "").trim();   // the farms put their own time first
const perHour = r => r.elapsed >= 60 && r.runs ? (r.runs * 3600 / r.elapsed).toFixed(1) : "–";
const hm = t => { const d = new Date(t * 1000), p = n => String(n).padStart(2, "0"); return p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds()); };
const hotkeys = () => (S.poll.keys || ["F8", "F9"]);
const ACT = {}, CHG = {};   // more pages' clicks and changes (editor.js: Customize and Dev)

async function call(name, ...args) {
  try {
    if (window.pywebview && window.pywebview.api && window.pywebview.api[name])
      return await window.pywebview.api[name](...args);
    const r = await fetch("/api/" + name, {method: "POST", body: JSON.stringify(args)});
    const j = await r.json();
    if (j && j.error) throw new Error(j.error);
    return j;
  } catch (e) { toast("Something went wrong: " + e.message); console.error(name, e); return null; }
}

// 2.5.3: Settings is the gear at the top left (Leaves and Buttons are its tabs), Ex Genesis is on
// the Box events page, and VCR is gone
const PAGES = [["today", "My Day"], ["scripts", "Scripts"], ["box", "Box events"], ["shops", "Shops"], ["dev", "Dev"]];
const SET_TABS = [["general", "General"], ["leaves", "Leaves"], ["buttons", "Buttons"], ["health", "Health"]];
const OLD_PAGES = {ex: "box", leaves: "settings", buttons: "settings", vcr: null};   // saved by 2.5.2 and before
const S = {page: "scripts", seq: 0, poll: {state: "idle"}, data: {}, pics: null, search: "", shopSearch: "", shopShow: "all",
  info: {}, setTab: "general", busyLoad: false, boxEv: null, boxHid: false, boxGen: false, ren: null, go: null};

/* ---------- small pieces ---------- */
const dayName = () => { const n = (S.data.today && S.data.today.name) || S.info.day || "My day"; return n === "My day" ? "My Day" : n; };
const tg = (act, on, label, extra = "") => `<button class="opt" data-act="${act}" ${extra}><span class="tg" role="switch" aria-checked="${!!on}"></span>${label}</button>`;
const runsStep = v => { const b = (d, t) => `<button data-act="runs" data-d="${d}" aria-label="${d > 0 ? d + " more" : -d + " fewer"}">${t}</button>`;
  return `<span class="step">${b(-5, "−5")}${b(-1, "−1")}<input data-in="runs" inputmode="numeric" value="${v || "∞"}" aria-label="Runs">${b(1, "+1")}${b(5, "+5")}</span>`; };
const stepper = (act, v, blank = "") => `<span class="step"><button data-act="${act}" data-d="-1" aria-label="Less">−</button><input data-in="${act}" inputmode="numeric" value="${v == null || v === "" ? blank : esc(v)}" aria-label="Value"><button data-act="${act}" data-d="1" aria-label="More">+</button></span>`;
function row(o) {
  // a div even when clickable: rows can hold their own buttons (Retry, ↑ ↓)
  return `<div class="row ${o.act ? "click" : ""} ${o.cls || ""}" ${o.act ? `role="button" tabindex="0" data-act="${o.act}" data-k="${esc(o.k)}"` : ""}${o.full ? ` title="${esc(o.full)}"` : ""}>` +
    `<span class="pos">${o.pos}</span><i class="bar" style="background:var(--${o.c || "off"})"></i>` +
    `<div style="min-width:0"><div class="t">${o.t}</div><div class="d"${o.tip ? ` title="${esc(o.tip)}"` : ""}>${o.d || ""}</div></div>` +
    `<div class="tm">${o.extra || ""}${o.tm != null || o.sm ? `<span class="stack">${o.tm ?? ""}${o.sm ? `<small>${o.sm}</small>` : ""}</span>` : ""}</div></div>`;
}
function msgs(list, title) {
  const m = (list || []).map(e => `<div class="msg ${e.tag || ""}"><time>${hm(e.t)}</time><span>${esc(bare(e.text))}</span></div>`).join("");
  return `<section class="rc"><h2>${title || "Messages"}</h2><div class="scroll" id="msgs">${m || '<div class="empty">Nothing yet this session.</div>'}</div></section>`;
}
function badge() {
  const st = S.poll.state;
  return st === "live" ? '<span class="badge live">LIVE</span>' : st === "paused" ? '<span class="badge paused">PAUSED</span>'
    : st === "stopping" ? '<span class="badge stopped">STOPPING</span>' : '<span class="badge">READY</span>';
}
const busy = () => S.poll.state !== "idle";
/* this run's shards (box events, Genesis, Ex), from the farm's status line: every one shows,
   where the foot line cuts them off */
function haul() {
  const st = S.poll.status || "", m = /(Elemental s|S)hards this run: (.*)$/.exec(st);
  if (m) S.haul = {job: S.poll.job, head: st.slice(0, m.index).replace(/[\s·-]+$/, ""), list: m[2] === "none" ? [] : m[2].split(", ")};
  const h = S.haul, mine = busy() && (S.poll.kind === S.page || (S.page === "box" && ["box", "ex"].includes(S.poll.kind)));
  if (!h || !mine || h.job !== S.poll.job) return '<div id="haul" hidden></div>';
  const chips = h.list.map(x => { const k = /^(.*) x(\d+)$/.exec(x); return `<span class="sh">${esc(k ? k[1] : x)}${k ? `<b>×${k[2]}</b>` : ""}</span>`; }).join("");
  return `<section class="haul" id="haul"><div class="th">Shards this run<span>${esc(h.head)}</span></div><div class="shs">${chips || '<span class="empty">None yet</span>'}</div></section>`;
}
function toast(t) { const e = $("#toast"); e.textContent = t; e.classList.add("show"); clearTimeout(e._t); e._t = setTimeout(() => e.classList.remove("show"), 2800); }
const DROP = '<svg viewBox="0 0 24 24"><path d="M12 3c3.2 4.2 6 7.3 6 11a6 6 0 0 1-12 0c0-3.7 2.8-6.8 6-11z"/></svg>';
// a page's start button sits in the top bar, next to Pause and Stop (paintTop draws it)
const goBtn = (act, label, extra = "") => { const k = /data-k="([^"]*)"/.exec(extra);
  S.go = {act, label, k: k ? k[1] : "", off: /\bdisabled\b/.test(extra)}; return ""; };

/* ---------- loading ---------- */
const LOAD = {today: async () => { const v = await call("today"); if (v && S.dly) S.data.daily = await LOAD.daily(); return v; }, scripts: k => call("scripts", k || null), box: async () => { const v = await call("box_view"); if (v) v.ex = await call("ex_view"); return v; },
  daily: async () => { const v = await call("daily_view"); if (v && S.picker) v.picker = await call("daily_picker", S.picker.bid); return v; }, shops: k => call("shops_view", k || null, S.shopShow),
  settings: async () => { const v = await call("settings_view"); if (v && S.setTab === "buttons") v.btn = await call("buttons_view"); if (v && S.setTab === "health") v.health = await call("health"); return v; }};   // + customize, dev: editor.js

async function load(page = S.page, arg) {
  S.busyLoad = true;
  const d = await LOAD[page](arg);
  S.busyLoad = false;
  if (d) { S.data[page] = d; if (page === S.page) draw(); }
}
async function go(page) {
  S.page = page; call("set_page", page);
  draw();   // the old data at once, then the fresh
  await load(page);
}

/* ---------- drawing ---------- */
function draw() {
  $("#nav").innerHTML = PAGES.filter(([k]) => k !== "dev" || S.info.dev)
    .map(([k, n]) => `<button data-page="${k}" ${k === S.page || (k === "scripts" && S.page === "customize") ? 'aria-current="page"' : ""}>${k === "today" ? esc(dayName()) : n}</button>`).join("");
  S.page === "settings" ? $("#gear").setAttribute("aria-current", "page") : $("#gear").removeAttribute("aria-current");
  const d = S.data[S.page];
  const keep = [...document.querySelectorAll("#page .scroll, #page .units")].map(e => e.scrollTop);
  const focus = document.activeElement && document.activeElement.id;
  const at = (S.page === "box" || S.bxs) && document.activeElement && document.activeElement.closest("#page [data-act]");
  const back = at && `#page [data-act="${at.dataset.act}"]` + ["k", "ev"].map(n => at.dataset[n] != null ? `[data-${n}="${CSS.escape(at.dataset[n])}"]` : "").join("");
  const nth = back ? [...document.querySelectorAll(back)].indexOf(at) : 0;   // the same button can be in the list and on the page
  S.go = null;
  $("#page").innerHTML = d ? R[S.page](d) : "";
  document.querySelectorAll("#page .scroll, #page .units").forEach((e, i) => { if (keep[i]) e.scrollTop = keep[i]; });
  if (["search", "shopsearch", "ren", "dpq", "bshq", "bxname"].includes(focus)) { const s = $("#" + focus); if (s) { s.focus(); s.setSelectionRange(s.value.length, s.value.length); } }
  if (back) document.querySelectorAll(back)[nth]?.focus({preventScroll: true});
  paintTop();
}
function paintTop() {
  const p = S.poll, st = p.state;
  const pb = $("#pause"), sb = $("#stop");
  // 2.5.3: Start and Pause are one button - the page's start while nothing runs, Pause /
  // Continue while something does (whichever page it was started from); Stop stays apart
  pb.hidden = st === "idle";
  pb.disabled = st === "stopping";
  sb.disabled = st === "idle";
  const [kp, ks] = hotkeys();
  pb.innerHTML = st === "paused" ? `Continue <kbd>${kp}</kbd>` : `Pause <kbd>${kp}</kbd>`;
  sb.innerHTML = `Stop <kbd>${ks}</kbd>`;
  pb.classList.toggle("on", st === "paused");
  const gb = $("#go"), g = S.go;
  gb.hidden = !g || st !== "idle";
  if (g) { gb.textContent = g.label.replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"');
    gb.dataset.act = g.act; gb.dataset.k = g.k; gb.title = gb.textContent; gb.disabled = busy() || g.off; }
  const u = p.update, ub = $("#upd");
  if (ub) {
    ub.hidden = !u || S.updLater === (u && u.version);
    if (u) {
      ub.disabled = !!u.busy;
      ub.textContent = u.busy ? `Downloading ${u.pct || 0}%` : u.ready ? `Install ${u.version}` : `Update to ${u.version}`;
    }
  }
  const f = p.foot || {};
  const what = p.job ? `<b>${esc(p.job)}</b>${p.status ? " · " + esc(p.status) : ""}` : "Nothing running";
  const full = p.job ? p.job + (p.status ? " · " + p.status : "") : "";
  $("#foot").innerHTML = `<span><b>${f.done || 0}</b> done</span><span><b>${f.out || 0}</b> stopped</span>` +
    `<span><b>${f.run || 0}</b> running</span><span><b>${Math.max(0, f.later || 0)}</b> to go</span>` +
    `<span class="st" title="${esc(full)}">${what}</span><span class="sp"></span><span>TACMonkey ${esc(S.info.version || "")} · mod ${esc(S.info.mod || "")}</span>` +
    `<button id="openlog">Open log</button>`;
}

const R = {};

/* 2.5: a task's time limit (the routine leaves a task after it): a clock beside ↑ ↓, a menu */
const LIMITS = [15, 30, 60, 90, 120, 180, 240];
const mins = m => m < 60 ? m + " min" : (m / 60) + " h";
function limBtn(t) {
  return `<button data-act="qlim" data-k="${esc(t.id)}" aria-label="Time limit for ${esc(t.title)}" title="Time limit: ${mins(t.mins)}${t.own_mins ? "" : " (default)"}">⏱</button>`;
}
function limMenu(btn, id) {
  const t = S.data.today.tasks.find(t => t.id === id);
  const r = btn.getBoundingClientRect(), app = $("#app").getBoundingClientRect();
  const mark = on => on ? " ✓" : "";
  const items = [`<button data-lim="${esc(id)}|0">Default (${mins(t.own_mins ? (t.kind === "script" && !t.runs ? 60 : 180) : t.mins)})${mark(!t.own_mins)}</button>`]
    .concat(LIMITS.map(m => `<button data-lim="${esc(id)}|${m}">Stop after ${mins(m)}${mark(t.own_mins && t.mins === m)}</button>`));
  $(".menu")?.remove();
  const m = document.createElement("div");
  m.className = "menu"; m.innerHTML = items.join("");
  m.style.left = (r.left - app.left) + "px"; m.style.top = (r.bottom - app.top + 4) + "px";
  $("#app").appendChild(m);
}

/* My Day (2.5): the day's routine as the tower */
R.today = d => {
  const tasks = d.tasks, on = tasks.filter(t => t.on);
  const run = tasks.find(t => t.st === "run");
  let n = 0;
  const tower = tasks.map(t => {
    const ticked = t.on || t.st !== "off";
    const pos = t.st === "out" ? "OUT" : ticked ? ++n : "–";
    const c = t.part ? "yel" : {done: "grn", out: "red", run: "yel", stopped: "red"}[t.st] || "off";
    const tm = t.st === "out" ? null : t.took != null ? clock(t.took) : t.st === "later" ? "" : "";
    const sm = t.st === "out" ? "" : t.start || (t.on ? "queued" : "off");
    const pausedThis = S.poll.state === "paused" && t.kind === "chore" && S.poll.active_chore && S.poll.active_chore.cid === t.chore;
    const extra = t.st === "out" ? `<button class="btn sm red" data-act="retry" data-k="${t.id}" ${busy() ? "disabled" : ""}>Retry</button>`
      : pausedThis ? `<button class="btn sm go" data-act="chins" data-k="${esc(t.chore)}" title="Record new steps to insert before or after step ${S.poll.active_chore.step + 1}">+ Record steps</button>`
      : d.running ? "" : `${t.kind === "chore" ? choreBtns(t) : ""}${oneBtn(t)}<span class="mv">${t.kind === "chore" ? `<button data-act="chsteps" data-k="${esc(t.chore)}" aria-label="Steps of ${esc(t.title)}" title="Its steps">≡</button>` : t.events ? `<button data-act="bxset" data-k="${esc(t.id)}" aria-label="Events of ${esc(t.title)}" title="Its events">≡</button>` : ""}${limBtn(t)}<button data-act="up" data-k="${t.id}" aria-label="Move up">↑</button><button data-act="down" data-k="${t.id}" aria-label="Move down">↓</button>${t.kind === "script" || t.kind === "chore" || t.events ? `<button data-act="rm" data-k="${t.id}" aria-label="Remove from My Day">×</button>` : ""}</span>`;
    return row({act: d.running ? null : t.kind === "daily" ? "qdaily" : "qtick", k: t.id, pos, t: esc(t.title), tip: t.st === "out" || t.st === "stopped" || t.part ? t.note : "",
      d: esc(t.st === "out" || t.st === "stopped" || t.part ? t.note || t.detail : t.detail + (t.own_mins && !(t.kind === "script" && !t.runs) ? ` · stops after ${t.mins} min` : "")),
      tm, sm, c, extra, cls: (t.st === "run" ? "run " : "") + (t.st === "out" ? "out " : "") + (!ticked ? "skip" : "")});
  }).join("");
  const i = run ? on.indexOf(run) : -1;
  const el = S.poll.task ? S.poll.task.elapsed : 0;
  let hero;
  if (run) hero = `<div class="hero"><div class="lbl">${badge()}${d.running ? `Task ${i + 1} of ${on.length}` : "On its own"} · ${esc(d.name)}</div><h1>${esc(run.title)}</h1>` +
    `<div class="clock"><b id="elapsed">${clock(el)}</b><span>${S.poll.state === "paused" ? "paused (F8)<br>press it again to go on" : S.poll.state === "stopping" ? "stopping at the next safe point<br>the rest of the queue waits" : esc(S.poll.status || "starting") + "<br>" + esc(run.detail)}</span></div></div>`;
  else if (S.poll.state !== "idle") hero = `<div class="hero"><div class="lbl">${badge()}${esc(S.poll.kind || "")}</div><h1>${esc(S.poll.job || "")}</h1>` +
    `<div class="clock"><b id="elapsed">${clock(S.poll.elapsed)}</b><span>${esc(S.poll.status || "running")}<br>started from its own page</span></div></div>`;
  else {
    const fin = d.started && tasks.some(t => t.st === "done" || t.st === "out");
    hero = `<div class="hero"><div class="lbl">${badge()}${fin ? "Finished today's run" : "Set the day up once, then one button"}</div>` +
      `<div class="acts">${goBtn("qstart", "Run my day", on.length ? "" : "disabled")}${d.report ? `<button class="btn sm" data-act="qreport" title="${esc(d.report.summary)}">Last report · ${esc(d.report.day)}</button>` : ""}</div><h1>${esc(d.name)}</h1>` +
      `<div class="clock"><b>${on.length}</b><span>task${on.length === 1 ? "" : "s"} ticked, run top to bottom<br>click a row to tick it · a stuck task is left and the rest go on</span></div></div>`;
  }
  const lv = d.leaves || {};
  const gauges = `<div class="gauges"><div class="g"><b>${esc(d.reset)}</b><span>Until daily reset (00:00 GMT)</span></div>` +
    `<div class="g"><b>×${lv.per || 7}</b><span>Alchemy Drops a refill</span></div>` +
    `<div class="g"><b>${lv.most ? lv.most : "No limit"}</b><span>Leaves a session</span></div>` +
    `<div class="g"><span>When it's all done</span><select class="inp" data-in="qend" ${d.running ? "disabled" : ""}>${Object.entries(d.ends).map(([k, v]) => `<option value="${k}" ${k === d.end ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></div></div>`;
  const later = (run ? on.slice(i + 1) : on).filter(t => t.st === "later").slice(0, 2);
  const nx = later.length ? `<div class="nx">${later.map((t, k) => `<div class="lbl" ${k ? 'style="margin-top:10px"' : ""}>${k ? "Then" : run ? "Next" : "First"} · task ${on.indexOf(t) + 1}</div><b>${esc(t.title)}</b><span>${esc(t.detail)}</span>`).join("")}</div>` : "";
  return `<main><section class="tower"><div class="th"><span class="dn">${esc(d.name)}${d.running ? "" : `<button class="lnk" data-act="qren" aria-label="Rename ${esc(d.name)}" title="Rename">✎</button>`}</span><span>${d.started ? "started " + d.started : "not started today"}</span></div><div class="scroll">${tower}</div>` +
    `<div class="flag"><span>Then: ${esc(d.ends[d.end])}</span>${d.running ? "" : '<button class="btn sm" data-act="addtask">Add a task</button>'}</div></section>` +
    `<section class="col">${hero}${gauges}${nx}</section>${msgs(d.messages)}</main>` + choreOv(d) + (S.bxs ? boxSetOv(S.bxs) : "") + (S.rep && d.report ? reportOv(d.report) : "") +
    (S.dly && S.data.daily ? dailyOv(S.data.daily, tasks.find(t => t.id === S.dly)) + (S.picker && S.data.daily.picker ? picker(S.data.daily.picker) : "") : "");
};

/* 3.1.3: a set of box events, a My Day task of its own */
function boxSetOv(v) {
  let g = "", list = "";
  const lock = S.data.today.running ? "disabled" : "";
  for (const e of v.events) {
    if (e.group !== g) { g = e.group; list += `<div class="grp"><span>${esc(g)}</span></div>`; }
    list += row({act: lock ? null : "bxtick", k: e.eid, pos: e.in ? "✓" : "–", t: esc(e.name), d: e.other ? "also in " + esc(e.other) : "",
      tm: e.on ? e.stages : "", sm: e.on ? `stage${e.stages === 1 ? "" : "s"}` : "not ticked on Box events", c: e.in ? "yel" : "off", cls: e.in ? "" : "skip"});
  }
  const n = v.events.filter(e => e.in).length;
  return `<div class="ovl" data-act="bxbg"><div class="pk bxs" role="dialog" aria-modal="true" aria-label="Events of ${esc(v.name)}"><div class="pkh"><h2>${esc(v.name)}</h2><span>${plural(n, "event")}</span></div>` +
    `<div class="shf"><label>Name <input class="inp" id="bxname" data-in="bxname" value="${esc(v.typed ?? v.name)}" maxlength="40" autocomplete="off" style="flex:1" ${lock}></label></div>` +
    `<div class="pkbody" style="grid-template-columns:minmax(0,1fr)"><div class="pkr scroll">${list || '<div class="empty">No box events live.</div>'}</div></div>` +
    `<div class="pkf"><span class="mut">Each event runs as set up on Box events. Those in a set leave the "Box events" task.</span><span class="sp"></span><button class="btn go" data-act="bxclose">Done</button></div></div></div>`;
}
async function bxName() {   // no redraw: the change comes with the press on something else
  const v = S.bxs;
  if (v && v.typed != null && v.typed !== v.name) { const n = await call("box_set_name", v.id, v.typed); if (n) { v.name = n.name; const h = $(".bxs h2"); if (h) h.textContent = n.name; } }
  if (v) delete v.typed;
}
CHG.bxname = bxName;
document.addEventListener("input", e => { if (e.target.id === "bxname" && S.bxs) S.bxs.typed = e.target.value; });
async function bxClose() { await bxName(); S.bxs = null; S.data.today = await call("today"); draw(); }
ACT.bxset = async (a, k, d, e) => { e.stopPropagation(); S.bxs = await call("box_set_view", k); draw(); };
ACT.bxtick = async (a, k) => { const e = S.bxs.events.find(e => e.eid === k), v = await call("box_set_put", S.bxs.id, k, !e.in); if (v && S.bxs) S.bxs = {...v, typed: S.bxs.typed}; draw(); };
ACT.bxclose = bxClose;
ACT.bxbg = (a, k, d, e) => { if (e.target === a) bxClose(); };
document.addEventListener("keydown", e => { if (e.key === "Escape" && S.bxs && !$(".menu") && !$(".ask")) bxClose(); });

/* 2.5.1: a task on its own (you're there: no time limit, not unattended) */
function oneBtn(t) {
  // 2.6: always there - an untried chore plays as a Try (it asks before each press)
  const untried = t.kind === "chore" && !(S.data.today.chores.find(c => c.id === t.chore) || {}).tried;
  const tip = untried ? "Try it: asks before each press" : "Run only this task";
  return `<span class="one"><button data-act="qone" data-k="${esc(t.id)}" aria-label="${untried ? "Try" : "Run only"} ${esc(t.title)}" title="${tip}" ${busy() ? "disabled" : ""}>▶</button></span>`;
}
ACT.qone = async (a, k, d, e) => { e.stopPropagation(); const t = d.tasks.find(t => t.id === k);
  if (await call("queue_run_one", k)) toast("Started: " + t.title); else toast("Something is running already"); poll(); };
ACT.qren = async (a, k, d) => { const v = await ask({title: "Rename", text: "Its name on the tab and on this page. Leave it empty for My day.", input: d.name, ok: "Rename"});
  if (v === null || v === undefined) return; S.data.today = await call("queue_rename", v); S.info.day = S.data.today.name; draw(); };
ACT.qdaily = (a, k) => { S.dly = k; load(); };
ACT.dlyclose = () => { S.dly = null; S.picker = null; draw(); };
ACT.dlybg = (a, k, d, e) => { if (e.target === a) ACT.dlyclose(); };
ACT.dlyon = async (a, k) => { const cur = a.querySelector(".tg").getAttribute("aria-checked") === "true"; S.data.today = await call("queue_set", k, "on", !cur); draw(); };

/* The end report (2.5): what My Day did, task by task */
function reportOv(rp) {
  const c = {done: "grn", out: "red", stopped: "red", later: "off"};
  const rows = rp.tasks.map(t => `<li><i style="background:var(--${c[t.st] || "off"})"></i><div class="rpt"><b>${esc(t.title)}</b>` +
    `<small>${esc(t.st === "later" ? "not reached" : cap(t.why_text) + (t.note && !/^(done|finished)\.?$/i.test(t.note) ? ": " + t.note : ""))}</small></div>` +
    `<span class="rptm">${esc(t.start)}${t.took ? ` · ${esc(t.took)}` : ""}${t.runs ? ` · ${t.runs} runs` : ""}</span></li>`).join("");
  return `<div class="ovl" data-act="rpbg"><div class="pk chd" role="dialog" aria-modal="true" aria-label="${esc(rp.name)} report">` +
    `<div class="pkh"><h2>${esc(rp.name)}</h2><span>${esc(rp.day)} · ${esc(rp.started)} to ${esc(rp.ended)} · ${esc(rp.took)}</span></div>` +
    `<div class="chbody scroll"><div class="rps">${esc(rp.summary)}</div><ul class="rpl">${rows}</ul></div>` +
    `<div class="pkf"><button class="btn" data-act="rpfolder">Reports folder</button><span class="sp"></span><button class="btn" data-act="rpclose">Close</button></div></div></div>`;
}
ACT.qreport = () => { S.rep = true; draw(); };
ACT.rpclose = () => { S.rep = false; draw(); };
ACT.rpbg = (a, k, d, e) => { if (e.target === a) { S.rep = false; draw(); } };
ACT.rpfolder = () => call("open_reports");

/* Chores (2.5): recorded from your own presses in the game, played by My Day */
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;
function choreBtns(t) {
  const c = S.data.today.chores.find(c => c.id === t.chore);
  if (!c) return "";
  return c.tried ? "" : `<span class="chb"><button class="btn sm go" data-act="chtry" data-k="${esc(c.id)}" ${busy() ? "disabled" : ""}>Try</button></span>`;
}
function choreOv(d) {
  const wrap = (label, head, sub, body, foot, tool = "") => `<div class="ovl"><div class="pk chd" role="dialog" aria-modal="true" aria-label="${label}">` +
    `<div class="pkh"><h2>${head}</h2>${tool}<span>${sub}</span></div><div class="chbody scroll">${body}</div><div class="pkf">${foot}</div></div></div>`;
  if (d.ask && d.ask_choices) return wrap("A step didn't work", "A step didn't work", "you're here, so it asks what to do",
    `<div class="chq sm">${esc(cap(d.ask))}</div>`,
    `<button class="btn" data-act="chpick" data-k="stop">Stop</button><span class="sp"></span><button class="btn" data-act="chpick" data-k="skip">Skip it</button><button class="btn go" data-act="chpick" data-k="retry">Retry</button>`);
  if (d.ask) return wrap("Trying a chore", "Trying a chore", "it asks before every press, this one time",
    `<div class="lbl">Next press</div><div class="chq">${esc(cap(d.ask))}</div>`,
    `<button class="btn" data-act="chno">Stop</button><button class="btn go" data-act="chyes">Press it</button>`);
  const r = d.rec;
  if (r) {
    const left = r.skipped.length ? `<div class="chs">Left out: ${r.skipped.map(esc).join(" · ")}</div>` : "";
    const rows = r.steps.length ? `<ol class="chl ed">${r.steps.map((st, i) => stepRow(st, i, r.steps.length, "rec")).join("")}</ol>` : "";
    if (r.live) return wrap("Recording a chore", r.into ? "Recording more" : "Recording a chore", r.into ? `play the new steps in the game: they go on the end of ${esc(r.into)}` : "play it in the game now: each press shows up here",
      (rows || `<div class="che">${/^going/.test(S.poll.status || "") ? "Taking the game to the home screen first: wait for it." : r.here ? "No presses yet. Start the chore on the screen the game is on." : "No presses yet. The game is on the home screen: start the chore there."}</div>`) + left,
      `<button class="btn" data-act="chundo" ${r.steps.length ? "" : "disabled"} title="Take back the last step">Undo</button><span class="sp"></span><button class="btn stop" data-act="chstop">Stop recording</button>`);
    const n = r.steps.length, got = n ? `${n} step${n === 1 ? "" : "s"} recorded` : "nothing was recorded";
    if (r.into && r.at != null) {
      const sn = r.at + 1, label = r.at_name ? `step ${sn} (${esc(r.at_name)})` : `step ${sn}`;
      return wrap("Insert the new steps", "Insert the new steps", got + ` · paused at ${label} of ${esc(r.into)}`,
        rows + left, `<button class="btn" data-act="chdiscard">Discard</button>` +
        `<button class="btn" data-act="chsave" data-w="before" title="Insert before ${label}" ${n ? "" : "disabled"}>Before step ${sn}</button>` +
        `<button class="btn go" data-act="chsave" data-w="after" title="Insert after ${label}" ${n ? "" : "disabled"}>After step ${sn}</button>`);
    }
    if (r.into) return wrap("Add the new steps", "Add the new steps", got + ` · they go on the end of ${esc(r.into)}`,
      rows + left, `<button class="btn" data-act="chdiscard">Discard</button><button class="btn go" data-act="chsave" ${n ? "" : "disabled"}>Add to ${esc(r.into)}</button>`);
    return wrap("Save the chore", "Save the chore", got,
      rows + left + (n ? `<label class="chn">Name<input class="inp" id="chname" maxlength="40" placeholder="e.g. Claim gifts" value="${esc(S.chname || "")}"></label>` : ""),
      `<button class="btn" data-act="chdiscard">Discard</button><button class="btn go" data-act="chsave" ${n ? "" : "disabled"}>Save to My Day</button>`);
  }
  const s = S.chst;
  if (s) {
    const n = s.steps.length;
    return wrap(esc(s.name), esc(s.name), s.here ? (s.tried ? "" : "not tried yet · ") + `starts where you are${s.from ? `: open ${esc(s.from)} first` : ""}` : s.tried ? "My Day plays it · a change to a step means trying it again" : "not tried yet: My Day skips it until you press Try",
      `<div class="cho chst"><span>Starts from</span><span class="seg">${[["home", "Home screen"], ["here", "Where you are"]].map(([v, l]) => `<button data-act="chstart" data-k="${v}" aria-pressed="${(v === "here") === !!s.here}" ${busy() ? "disabled" : ""}>${l}</button>`).join("")}</span></div>` +
      `<ol class="chl ed">${s.steps.map((st, i) => stepRow(st, i, n, "saved")).join("")}</ol>`,
      `<button class="btn red" data-act="chdel" data-k="${esc(s.id)}">Delete</button><button class="btn" data-act="chexp" data-k="${esc(s.id)}">Export…</button><span class="sp"></span>` +
      `<button class="btn" data-act="chmore" ${busy() ? "disabled" : ""}>Record more</button>` + (s.tried ? "" : `<button class="btn go" data-act="chtry" data-k="${esc(s.id)}" ${busy() ? "disabled" : ""}>Try</button>`) +
      `<button class="btn" data-act="chclose">Close</button>`,
      `<button class="btn sm" data-act="chren" aria-label="Rename ${esc(s.name)}" title="Rename" ${busy() ? "disabled" : ""}>✎</button>`);
  }
  return "";
}

/* 2.6: one step of a chore - while recording (src "rec": by its note number) or saved (by its place) */
function stepRow(st, i, n, src) {
  const saved = src === "saved", lock = saved && busy() ? "disabled" : "";
  const key = saved ? i : st.n, open = S.chopen && S.chopen.src === src && S.chopen.key === key;
  const warn = st.spends && !st.allow;
  const btns = `<button data-act="chlab" data-i="${i}" data-src="${src}" aria-label="Rename step ${i + 1}" title="Rename" ${lock}>✎</button>` +
    `<button data-act="chopt" data-i="${i}" data-src="${src}" aria-label="Settings of step ${i + 1}" aria-expanded="${!!open}" title="How it's found, if it fails …" ${lock}>⚙</button>` +
    (saved ? `<button data-act="chmv" data-i="${i}" data-d="-1" aria-label="Move step ${i + 1} up" ${i && !busy() ? "" : "disabled"}>↑</button>` +
      `<button data-act="chmv" data-i="${i}" data-d="1" aria-label="Move step ${i + 1} down" ${i < n - 1 && !busy() ? "" : "disabled"}>↓</button>` : "") +
    `<button data-act="chrm" data-i="${i}" data-src="${src}" aria-label="Remove step ${i + 1}" ${(n > 1 || !saved) && !lock ? "" : "disabled"}>×</button>`;
  return `<li class="${open ? "open" : ""}"><div class="chr"><b class="n">${i + 1}.</b><span class="cht"><span class="${st.own ? "own" : ""}">${esc(cap(st.text))}</span>` +
    (st.opts ? `<small class="${warn ? "warn" : ""}">${esc(st.opts)}</small>` : "") + `</span><span class="mv">${btns}</span></div>` +
    (open ? stepOpts(st, i, src) : "") + `</li>`;
}
function stepOpts(st, i, src) {
  const seg = (k, cur, opts) => `<span class="seg">${opts.map(([v, l]) => `<button data-act="chset" data-i="${i}" data-src="${src}" data-key="${k}" data-v="${esc(String(v))}" aria-pressed="${String(cur) === String(v)}">${l}</button>`).join("")}</span>`;
  const row = (label, ctl) => `<div class="cho"><span>${label}</span>${ctl}</div>`;
  const press = st.do === "press" || st.do === "hold";
  let out = "";
  if (press && st.can.find) out += row("Found by", seg("find", st.find, [["auto", "Auto"], ["text", "Its text"]].concat(st.can.id ? [["id", "Row id"]] : [], st.can.spot ? [["spot", "Its place"]] : [])));
  if (st.can.pick) out += row("Which row", seg("pick", st.pick, [["", "This one"], ["first", "First free"], ["last", "Last free"]]));
  out += row("Wait first", `<span><input class="inp amt rn" data-in="chwait" data-i="${i}" data-src="${src}" inputmode="decimal" value="${st.delay || ""}" placeholder="0" aria-label="Seconds to wait before step ${i + 1}"> s</span>`);
  out += row("Only if it shows", `<button class="tg" role="switch" aria-checked="${st.optional}" aria-label="Only if it shows" data-act="chset" data-i="${i}" data-src="${src}" data-key="optional" data-v="${st.optional ? "" : "1"}"></button>`);
  if (st.can.repeat) out += row("Again while it's there", seg("repeat", st.repeat, [[0, "Once"], [5, "Up to 5"], [20, "Up to 20"], [50, "Up to 50"]]));
  out += row("If it fails", seg("fail", st.fail, [["stop", "Stop"], ["skip", "Skip it"], ["retry", "Retry"]]));
  if (st.can.retreat) {
    const cur = st.retreat_items || [];
    const chips = cur.map(x => `<span class="sh" style="font-size:12px;padding:1px 6px">${esc(x)} <button type="button" style="background:none;border:0;color:var(--mut);font-weight:700;padding-left:4px" data-act="chretreatrm" data-i="${i}" data-src="${src}" data-v="${esc(x)}" aria-label="Remove ${esc(x)}">×</button></span>`).join("");
    out += row("Retreat until drops", `<span style="display:inline-flex;flex-wrap:wrap;gap:4px;align-items:center;justify-content:flex-end">${chips}<button class="btn sm" data-act="chretreatpick" data-i="${i}" data-src="${src}">Pick…</button></span>`);
  }
  if (st.spends) out += row("Spending", st.allow ? `<button class="btn sm" data-act="challow" data-i="${i}" data-src="${src}" data-v="">Don't allow</button>`
    : `<button class="btn sm go" data-act="challow" data-i="${i}" data-src="${src}" data-v="1">Allow it…</button>`);
  return `<div class="chopts">${out}</div>`;
}
ACT.chrec = async (a, k) => { S.chname = ""; S.chst = null; const r = await call("chore_record", null, k === "here"); if (r && r.error) return toast(r.error); if (r) { S.data.today = r; draw(); } poll(); };
ACT.chstop = async () => { S.data.today = await call("chore_record_stop"); draw(); poll(); };
ACT.chins = async (a, k) => {
  const step = S.poll.active_chore ? S.poll.active_chore.step : 0;
  S.chname = ""; S.chst = null;
  const r = await call("chore_record", k, true, step);
  if (r && r.error) return toast(r.error);
  if (r) { S.data.today = r; draw(); }
  poll();
};
ACT.chsave = async (a) => { const n = ($("#chname")?.value || "").trim(), where = a?.dataset?.w || "after";
  const wasInsert = S.data.today.rec && S.data.today.rec.at != null;
  if (!n && !S.data.today.rec.into) { $("#chname")?.focus(); return toast("Give it a name first"); }
  const r = await call("chore_save", n, where); if (!r) return; if (r.error) return toast(r.error);
  S.data.today = r; S.chname = ""; if (r.chore && !wasInsert) S.chst = r.chore; draw();
  toast(wasInsert ? `Inserted ${where} paused step: press Continue to resume` : r.chore ? `Added to ${r.chore.name}: press Try once to check it` : `Saved ${n}: press Try once to check it`); };
ACT.chdiscard = async () => { S.data.today = await call("chore_discard"); S.chname = ""; draw(); };
ACT.chtry = async (a, k) => { S.chst = null; const r = await call("chore_try", k); if (r && r.error) return toast(r.error); if (r) S.data.today = r; poll(); };
ACT.chyes = async () => { await call("chore_answer", true); };
ACT.chpick = async (a, k) => { await call("chore_answer", k); };
ACT.chundo = async () => { const r = await call("chore_rec_edit", "undo"); if (!r) return; if (r.error) return toast(r.error); S.data.today = r; draw(); };
const recStep = i => S.data.today.rec.steps[i];
async function recEdit(op, n, v, key) {
  const r = await call("chore_rec_edit", op, n, v, key); if (!r) return;
  if (r.error) return toast(r.error);
  S.data.today = r; draw();
}
ACT.chopt = a => { const i = +a.dataset.i, src = a.dataset.src, key = src === "rec" ? recStep(i).n : i;
  S.chopen = S.chopen && S.chopen.src === src && S.chopen.key === key ? null : {src, key}; draw(); };
const optVal = (key, v) => key === "optional" ? !!v : key === "repeat" ? +v : v;
ACT.chset = a => { const i = +a.dataset.i, key = a.dataset.key, v = optVal(key, a.dataset.v);
  if (a.dataset.src === "rec") recEdit("set", recStep(i).n, v, key); else chEdit("set", i, v, key); };
ACT.challow = async a => { const i = +a.dataset.i, src = a.dataset.src, st = src === "rec" ? recStep(i) : S.chst.steps[i];
  if (a.dataset.v && !await ask({title: "Allow it to spend", text: `${cap(st.text)} could spend something. Allowed, My Day presses it on its own. It reads the popup first and never spends gems, but it can't always tell what something costs: only allow what you'd buy every day.`, ok: "Allow it", danger: true})) return;
  if (src === "rec") recEdit("set", st.n, !!a.dataset.v, "allow"); else chEdit("set", i, !!a.dataset.v, "allow"); };
ACT.chno = async () => { await call("chore_answer", false); };
ACT.chsteps = async (a, k, d, e) => { e.stopPropagation(); const r = await call("chore_steps", k); if (!r) return; if (r.error) return toast(r.error); S.chst = r; draw(); };
ACT.chclose = () => { S.chst = null; S.chopen = null; draw(); };
async function chEdit(op, i, v, key) {
  const r = await call("chore_edit", S.chst.id, op, i, v, key); if (!r) return;
  if (r.error) return toast(r.error);
  S.chst = r.chore; S.data.today = r.today; draw();
}
ACT.chren = async () => { const v = await ask({title: "Rename the chore", input: S.chst.name, ok: "Rename"}); if (v && v.trim()) chEdit("rename", null, v); };
ACT.chlab = async a => { const i = +a.dataset.i, rec = a.dataset.src === "rec", st = rec ? recStep(i) : S.chst.steps[i];
  const v = await ask({title: `Name step ${i + 1}`, text: "In your own words, e.g. Quests. Leave it empty to go back to the button's name.", input: st.own ? st.text.replace(/^(press|answer|hold) /, "") : "", hint: st.text, ok: "Save"});
  if (v === null || v === undefined) return;
  if (rec) recEdit("label", st.n, v); else chEdit("label", i, v); };
ACT.chstart = (a, k) => { if ((k === "here") !== !!S.chst.here) chEdit("start", null, k); };
ACT.chmv = a => chEdit("move", +a.dataset.i, +a.dataset.d);
ACT.chrm = async a => { const i = +a.dataset.i;
  if (a.dataset.src === "rec") return recEdit("remove", recStep(i).n);
  if (await ask({title: "Remove a step", text: `Remove step ${i + 1}, ${cap(S.chst.steps[i].text)}? It will need a Try again.`, ok: "Remove", danger: true})) chEdit("remove", i); };
ACT.chmore = async () => { const id = S.chst.id; S.chst = null; const r = await call("chore_record", id); if (r && r.error) return toast(r.error); if (r) { S.data.today = r; draw(); } poll(); };
ACT.chdel = async (a, k) => { if (!await ask({title: "Delete a chore", text: `Delete ${S.chst.name}? Its recording is removed and it leaves My Day.`, ok: "Delete", danger: true})) return;
  S.data.today = await call("chore_delete", k); S.chst = null; draw(); toast("Deleted"); };
document.addEventListener("input", e => { if (e.target.id === "chname") S.chname = e.target.value; });
ACT.chexp = async (a, k) => { const r = await call("chore_export", k); if (!r || r.cancel) return; if (r.error) return toast(r.error); toast(`Saved ${r.file}: send it to a friend`); };
ACT.chimp = async () => { $(".menu")?.remove(); const r = await call("chore_import"); if (!r || r.cancel) return; if (r.error) return toast(r.error);
  S.data.today = r; draw(); toast(`Imported ${r.imported.name}: press Try once to check it`); };

/* Scripts */
R.scripts = d => {
  const cur = d.cur, sc = d.scripts.find(s => s.name === cur) || {};
  const tower = d.scripts.map((s, k) => row({act: "script", k: s.name, pos: k + 1, t: esc(s.name),
    d: s.steps + " step" + (s.steps === 1 ? "" : "s") + (s.goal ? " · goal " + esc(s.goal) : ""), c: s.name === cur ? "pur" : "off", cls: s.name === cur ? "sel" : ""})).join("");
  const bts = d.buttons.map((b, k) => `<div class="bt"><i style="background:var(--${b.counts ? "pur" : "off"})"></i><div class="pic">${b.pic ? `<img src="${b.pic}" alt="">` : DROP}</div>` +
    `<div class="c"><b>${k + 1}<em>${esc(b.name)}</em></b><small>${esc(b.from)}${b.counts ? " · counts runs" : ""}${b.opts.includes("spot") ? " · spot first" : ""}</small></div></div>`).join("");
  const lock = busy() ? "disabled" : "";
  const glock = busy() && S.poll.state !== "paused" ? "disabled" : "";   // 2.8: its number can change while the script is paused
  const goals = d.goals.map(g => `<div class="gl"><span class="gp">${g.pic ? `<img src="${g.pic}" alt="">` : ""}</span>` +
    `<div class="gn"><b>${esc(g.name || "(a picture)")}</b><small class="${g.reached ? "done" : ""}">${esc(g.owned_text == null ? "read on the first results screen" : g.owned_text + (g.reached ? " · reached" : "") + (g.more_text ? " · " + g.more_text : ""))}</small>` +
    `<div class="fuel"><i style="width:${(g.share || 0) * 100}%;background:var(--${g.reached ? "grn" : "pur"})"></i></div></div>` +
    `<span class="gs">Stop at<span class="step"><button data-act="gstep" data-k="${esc(g.id)}" data-d="-1" aria-label="Less" ${glock}>−</button><input data-in="goal" data-k="${esc(g.id)}" inputmode="numeric" value="${g.count || ""}" placeholder="–" aria-label="Stop at" ${glock}><button data-act="gstep" data-k="${esc(g.id)}" data-d="1" aria-label="More" ${glock}>+</button></span></span>` +
    `<button class="x" data-act="grm" data-k="${esc(g.id)}" aria-label="Remove ${esc(g.name || "this goal")}" ${lock}>×</button></div>`).join("");
  const mine = S.poll.kind === "script" && S.poll.job === "Script: " + cur;
  // Time and Runs / hour: live while it runs, the last session's after
  const st = mine ? {runs: S.poll.runs, elapsed: S.poll.elapsed} : S.lastRun && S.lastRun.job === "Script: " + cur ? S.lastRun : null;
  const stats = `<div class="ms"><b id="stime">${st ? clock(st.elapsed) : "–"}</b><small>Time</small></div><div class="ms"><b id="sph">${st ? perHour(st) : "–"}</b><small>Runs / hour</small></div>`;
  return `<main><section class="tower"><div class="th">Your scripts<span>${d.scripts.length} scripts</span></div><div class="scroll">${tower}</div>` +
    `<div class="tbtn"><button class="btn" data-act="customize">Customize</button><button class="btn" data-act="folder" data-k="${esc(cur)}">Open folder</button><button class="btn more" data-act="smenu" aria-label="New, import or delete a script" title="New, import or delete a script">⋯</button></div></section>` +
    `<section class="col"><div class="hero"><div class="lbl">${mine ? badge() : '<span class="badge">SCRIPT ' + (d.scripts.findIndex(s => s.name === cur) + 1) + "</span>"}${sc.steps} steps · checked from the top, every pass</div>` +
    `<h1>${esc(cur)}</h1><div class="clock"><b ${mine ? 'id="runs"' : ""}>${mine ? S.poll.runs : d.runs || "∞"}</b><span>${mine ? "runs this session<br>" + esc(S.poll.status || "") : d.runs ? "runs asked for the next start<br>it stops by itself after them" : "no run limit<br>it runs until you stop it (F9)"}</span>${stats}</div></div>` +
    `<div class="bts">${bts || '<div class="empty">No buttons picked yet: open Customize.</div>'}</div>` +
    `<div class="key"><span>Pressed in this order, first found wins</span><span><i style="background:var(--pur)"></i>This button counts a run</span></div>` +
    `<section class="panel goals"><div class="th">Item goals<span class="gb">` +
    `<button class="btn sm" data-act="gpick" ${lock} title="Read the drops on the results screen showing now (needs the mod)">Pick from results</button>` +
    `<button class="btn sm" data-act="gpic" ${lock} title="A goal from the item's picture, for playing without the mod">Picture…</button>` +
    `<button class="btn sm" data-act="gmove" ${lock || (d.goals.length ? "" : "disabled")}>Copy / move…</button></span></div>` +
    `<div class="scroll">${goals || '<div class="empty">No item goals. Open a results screen in the game and press Pick from results: the script stops once you own the number you set.</div>'}</div></section><div class="grow"></div>` +
    `<div class="ctl">Runs ${runsStep(d.runs)}<span>0 or blank: until you stop it</span>${tg("set", d.act_switch, "Go to the next act", 'data-k="act_switch"')}` +
    `<span class="way" title="At the daily reset or after a lost connection the game goes back to its title screen. A chore that walks from the home screen to this script's quest lets it carry on.">If thrown out <select class="inp" data-in="sway" aria-label="If the game goes back to its title screen" ${lock}><option value="">go home and stop</option>${d.ways.map(w => `<option value="${esc(w.id)}" ${w.id === d.way ? "selected" : ""} ${w.tried ? "" : "disabled"}>play ${esc(w.name)}${w.tried ? "" : " (not tried yet)"}</option>`).join("")}</select></span><span class="sp"></span>` +
    `<button class="btn" data-act="checkbtn" ${lock} title="Score every button picture on the game's screen now (into the messages)">Check buttons</button>` +
    `<button class="btn" data-act="qscript">Add to queue</button>${goBtn("runscript", "Run " + esc(cur))}</div></section>${msgs(d.messages)}</main>`;
};

/* Box events (3.1): every event is set up on its own. Left: the events in the order they're farmed;
   right: the one that's open - the units wanted from it, its shared stages, what a run will do. */
const orList = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " or " + a[a.length - 1];
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const wantText = e => { const w = e.want.concat(e.ex ? ["EX stages"] : []); return w.length > 3 ? w.slice(0, 2).join(", ") + " + " + (w.length - 2) : w.join(", "); };
const isShared = s => s.want.length > 0 && s.others > 0;
const wayText = e => e.chapters || !e.stages.some(isShared) ? "" : e.way === "retreat" ? "retreat" : e.way === "leave" ? "shared left out" : "";
const boxPic = (code, none = "") => code && S.pics && S.pics[code] ? `<img src="${S.pics[code]}" alt="">` : `<span class="noimg">${none}</span>`;
const svg = (d, look) => `<svg class="ico ${look || ""}" viewBox="0 0 16 16" aria-hidden="true">${d}</svg>`;
const ICO = {pen: svg('<path d="M3 13l.7-3L10.900 2.800a1.200 1.200 0 0 1 1.700 0l.6.6a1.200 1.200 0 0 1 0 1.700L6 12.300z"/>'), star: svg('<path d="M8 1.900l1.900 3.900 4.200.6-3.050 3 .72 4.250L8 11.650l-3.770 2 .72-4.250-3.050-3 4.200-.6z"/>'),
  more: svg('<circle cx="3" cy="8" r="1.300"/><circle cx="8" cy="8" r="1.300"/><circle cx="13" cy="8" r="1.300"/>', "fill"), grip: svg('<circle cx="6" cy="4" r="1.200"/><circle cx="10" cy="4" r="1.200"/><circle cx="6" cy="8" r="1.200"/><circle cx="10" cy="8" r="1.200"/><circle cx="6" cy="12" r="1.200"/><circle cx="10" cy="12" r="1.200"/>', "fill"),
  down: svg('<path d="M4 6l4 4 4-4"/>', "chev")};
// "Scan teams": reads every team's name off the team screen that's open in the game
const teamBtn = (look = "") => `<button class="btn ${look}" data-act="tscan" title="Open a team screen in the game first (tap any stage). Reads the names of all your teams for these menus; your team isn't changed." ${busy() ? "disabled" : ""}>Scan teams</button>`;
const teamSel = (d, cur, same) => `<select class="inp" data-in="bteam" aria-label="Team for Genesis Hard" ${busy() ? "disabled" : ""}><option value="">${esc(same)}</option>${d.parties.concat(cur && !d.parties.includes(cur) ? [cur] : []).map(p => `<option value="${esc(p)}" ${p === cur ? "selected" : ""}>${esc(p)}</option>`).join("")}</select>`;
// every entry that can be open: the events, Genesis Hard and its chapters
const boxAll = d => d.events.flatMap(e => [e, ...(e.chapters || [])]);
const openEv = d => boxAll(d).find(e => e.eid === S.boxEv) || d.events.find(e => e.farmed) || d.events[0];
const chShort = e => e.name.split(":")[0];   // "Chapter 8, Part 2"

R.box = d => {
  if (d.ex) S.exv = d.ex; else d.ex = S.exv;   // a tick answers without it: Ex Genesis went away until the next load
  goBtn("run", "Start box farm", 'data-k="box"');
  const ex = S.boxEv === "ex" && d.ex, e = openEv(d);
  if (!ex && e) S.boxEv = e.eid;   // stays open, whatever its ticks do to the order
  return `<main>${boxList(d, ex ? "ex" : e && e.eid)}<section class="col scroll evc p-${d.pics || "big"}">${farmBar(d)}${boxOpts(d)}${haul()}${ex ? exPanel(d) : e ? (e.chapters ? genesisPanel : eventPanel)(d, e) : '<div class="empty">No box events live.</div>'}</section>${msgs(d.messages)}</main>` + (S.bsh ? shardsPop() : "");
};

function boxList(d, open) {
  const q = S.search.trim().toLowerCase(), lock = busy() ? "disabled" : "", has = t => t.toLowerCase().includes(q);
  const anyFav = d.events.some(e => e.fav && !e.hidden);
  let n = 0, out = "", hid = "", nh = 0, grp = null;
  for (const e of d.events) {
    const run = e.farmed && ++n;
    nh += e.hidden;
    const mine = !e.chapters ? [] : [e.name, "genesis"].some(has) ? e.chapters : e.chapters.filter(c => has(c.name) || c.units.some(u => has(u.unit)));
    if (q && !mine.length && ![e.name, e.game_name, ...e.units.map(u => u.unit)].some(has)) continue;
    if (anyFav && !e.hidden && grp !== e.fav) { grp = e.fav; out += `<div class="grp"><span>${grp ? "Favourites" : "Events"}</span>${grp ? "<span>farmed first</span>" : ""}</div>`; }
    const none = !e.want.length && !e.ex, way = wayText(e);
    const what = e.new ? "not set up yet" : none ? (e.picked ? `${plural(e.picked, "stage")} you picked` : "no unit wanted") : wantText(e) + (e.on ? (e.state ? " · " + e.state : way ? " · " + way : "") : " · off");
    const news = e.chapters ? e.chapters.filter(c => c.new).length : e.new, folded = !(S.boxGen || q);
    let one = `<div class="row click ${run ? "" : "skip"} ${open === e.eid ? "sel" : ""}" role="button" tabindex="0" data-act="bopen" data-k="${esc(e.eid)}" ${e.hidden || q || lock ? "" : 'draggable="true"'} title="${esc(e.name)}\n${esc(e.group)}">` +
      `<span class="pos"><span class="n">${run || ""}</span><span class="grip" title="Drag to reorder">${ICO.grip}</span></span>` +
      `<div style="min-width:0"><div class="t">${esc(e.name)}</div><div class="d">${esc(what)}</div></div>` +
      `<div class="tm">${e.chapters ? `<button class="chfold" data-act="bgen" aria-expanded="${!folded}" aria-label="Chapters" title="${folded ? "Show" : "Fold"} the chapters">${ICO.down}</button>` : ""}${news ? '<span class="newc">New</span>' : !run ? "" : `<span class="stack ${e.todo ? "" : "ok"}">${e.todo ? e.todo + " left" : "Done"}</span>`}` +
      `<button class="ck" role="checkbox" aria-checked="${e.on}" data-act="bev" data-k="${esc(e.eid)}" aria-label="Farm ${esc(e.name)}" title="${e.on ? "Leave it out of the run" : "Farm it"}" ${lock}></button></div></div>`;
    if (e.chapters && !folded) one += mine.map(c => `<div class="row click chap ${c.farmed ? "" : "skip"} ${open === c.eid ? "sel" : ""}" role="button" tabindex="0" data-act="bopen" data-k="${esc(c.eid)}" title="${esc(c.name)}"><span class="pos"></span>` +
      `<div style="min-width:0"><div class="t">${esc(chShort(c))}</div><div class="d">${esc(c.on ? "All stages" + (wayText(c) ? " · " + wayText(c) : "") : c.new ? "not set up yet" : c.want.length ? wantText(c) + (wayText(c) ? " · " + wayText(c) : "") : c.picked ? `${plural(c.picked, "stage")} you picked` : "no unit wanted")}</div></div>` +
      `<div class="tm">${c.new ? '<span class="newc">New</span>' : !c.farmed ? "" : `<span class="stack ${c.todo ? "" : "ok"}">${c.todo ? c.todo + " left" : "Done"}</span>`}` +
      `<button class="ck" role="checkbox" aria-checked="${c.on}" data-act="bev" data-k="${esc(c.eid)}" aria-label="Farm all stages of ${esc(c.name)}" title="${c.on ? "Stop farming all stages" : "Farm all stages"}" ${lock}></button></div></div>`).join("");
    if (e.hidden && !q) hid += one; else out += one;
  }
  if (nh && !q) out += `<button class="fold" data-act="bhid" aria-expanded="${!!S.boxHid}">${ICO.down} Hidden events (${nh}), not farmed</button>` + (S.boxHid ? hid : "");
  out += exRow(d.ex, q, open);
  // a unit that's searched for can be ticked in every event at once
  const units = {};
  if (q) for (const e of boxAll(d)) for (const u of e.units) if (has(u.unit)) units[u.unit] = u;
  const starts = u => u.unit.toLowerCase().startsWith(q);
  const hits = Object.values(units).sort((a, b) => starts(b) - starts(a)).slice(0, 2).map(u => { const more = u.wanted_in < u.events;
    return `<div class="hit">${boxPic(u.pic)}<b>${esc(u.unit)}</b><small>${u.wanted_in ? `wanted in ${u.wanted_in} of ${plural(u.events, u.word)}` : `drops in ${plural(u.events, u.word)}`}</small>` +
      `<button class="btn sm" data-act="bevery" data-k="${esc(u.unit)}" data-v="${more ? 1 : ""}" ${lock}>${more ? "Tick" : "Untick"} ${u.events > 1 ? `in all ${u.events}` : "it"}</button></div>`; }).join("");
  return `<section class="tower bx"><div class="th">Clear order<select class="inp sm" data-in="bsort" aria-label="Clear order" title="The events are farmed in this order, favourites first" ${lock}>${d.sorts.map(([k, t]) => `<option value="${k}" ${k === d.sort ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></div>` +
    `<div class="find"><input class="inp" id="search" placeholder="Find an event or unit" aria-label="Find an event or unit" autocomplete="off" value="${esc(S.search)}"></div>${hits}<div class="scroll" id="bxlist">${out || '<div class="empty">Nothing matches.</div>'}</div>` +
    `<div class="flag"><button class="btn sm" data-act="boxrefresh">Check for new events</button></div></section>`;
}

// what counts for the whole farm, over the open event: what's left, and its tools
const farmBar = d => `<div class="fbar"><span><b>${d.left}</b> stage${d.left === 1 ? "" : "s"} left in ${plural(d.running, "event")}<i>resets in ${esc(d.reset)}</i></span>${d.archive ? `<span class="ulk" title="Event Archives unlocks the farm used today. The free ones count as used up once the game asks for an Archive Access.">Unlocks today: <b>${d.unlocks.free}</b> of ${d.unlocks.free_most} free${d.unlocks.most || d.unlocks.spent ? `, <b>${d.unlocks.spent}</b> of ${d.unlocks.most} Archive Access` : ""}</span>` : ""}<span class="tools">` +
  `<button data-act="bshards" title="The shards today's box farm got, by event and Genesis chapter">Shards today${d.shards_today ? " · " + d.shards_today : ""}</button>` +
  `<button data-act="qadd" data-k="${S.boxEv === "ex" ? "ex" : "box"}">Add to queue</button>` +
  `<button data-act="bopt" aria-expanded="${!!S.boxOpt}" aria-controls="bopts">Options${ICO.down}</button></span></div>`;
function boxOpts(d) {
  if (!S.boxOpt) return "";
  const lock = busy() ? "disabled" : "";
  return `<section class="opts" id="bopts" aria-label="Options for every event">` +
    tg("set", d.play, "Play stages on auto (no skip tickets)", `data-k="box_play" ${lock} title="Each box event and Genesis stage is played on auto, as many times as attempts are left today. A lost battle stops the farm. EX stages are always skip-ticketed."`) +
    `<div class="fld"><span>Party on auto</span>${partySel(d, d.party)}${teamBtn("sm")}</div>` +
    `<div class="fld"><span>Retreats at most</span><input class="inp amt" data-in="retreat_most" inputmode="numeric" value="${d.retreat_most}" aria-label="Retreats a run" title="After this many retreats the battle is played out, whatever drops" ${lock}><span>a run</span></div>` +
    `<div class="fld"><span>Archive Access to spend</span><input class="inp amt" data-in="archive_access" inputmode="numeric" value="${d.unlocks.most}" aria-label="Archive Access to spend a day" title="Once the day's ${d.unlocks.free_most} free unlocks are used, a locked event is opened with 1 Archive Access, for events with Unlock it when it's locked on. 0: never. Gems are never spent." ${lock}><span>a day</span></div>` +
    `<div class="fld"><span>Pictures</span><span class="seg">${[["big", "Big"], ["small", "Small"], ["off", "Off"]].map(([v, l]) => `<button data-act="upics" data-k="${v}" aria-pressed="${(d.pics || "big") === v}">${l}</button>`).join("")}</span></div></section>`;
}

// under the event's name, only when something needs saying: the list and the stages say the rest
function boxNote(e) {
  if (!e.want.length && !e.ex && !e.picked) return "Tick the units you want from it.";
  if (e.chapter && e.on && !e.farmed) return "Genesis Hard is hidden or switched off in the list, so it isn't farmed.";
  return e.hidden ? "Hidden, so it isn't farmed." : e.on ? "" : "Left out of the run.";
}
// what a run does with one stage: [words, style, tooltip]. Nothing for one without a wanted unit
function stageDo(d, e, s) {
  if (!s.on) return [s.picked ? "Left out by you" : s.want.length ? "Left out, it's shared" : "", ""];
  if (!s.left) return ["Done today", "ok"];
  if (!e.farmed) return ["", ""];
  if (!s.ex && isShared(s) && e.way === "retreat") return ["Retreat", "", `Until ${orList(s.want)} drops`];
  return [d.play && !s.ex ? "Play on auto" : "Skip tickets", ""];
}

// an entry's name with its buttons, a note when something needs saying, and its own switches
function evHead(d, e, note, set = "") {
  const lock = busy() ? "disabled" : "";
  const name = S.ren != null ? `<input class="inp ren" id="ren" value="${esc(S.ren)}" aria-label="Your name for this event" placeholder="${esc(e.game_name)}" maxlength="60" autocomplete="off">` : `<h1 title="${esc(e.game_name)}">${esc(e.name)}</h1>`;
  if (e.kind === "archive") set += `<span class="fld">${tg("bunlock", e.unlock, "Unlock it when it's locked", `${lock} title="In the Event Archives an unlock lasts 24 hours. The day's 3 free ones go first, then the Archive Access you allow in Options; they go to the events that ask, in clear order."`)}` +
    `${e.state || e.line ? `<span class="unl">${esc([e.state && e.state[0].toUpperCase() + e.state.slice(1), e.line ? `no. ${e.line} in line, ${plural(d.unlocks.left, "unlock")} left today` : ""].filter(Boolean).join(" · "))}</span>` : ""}</span>`;
  else if (e.state) set += `<span class="unl">${esc(e.state[0].toUpperCase() + e.state.slice(1))}</span>`;
  return `<header class="evh"><div class="nm">${name}<span class="ic">` +
    `<button data-act="bren" aria-label="Rename this event" title="Your own name for it">${ICO.pen}</button>` +
    `<button class="${e.fav ? "on" : ""}" data-act="bfav" aria-pressed="${e.fav}" aria-label="Favourite" title="${e.fav ? "Take it out of Favourites" : "Add to Favourites: farmed first"}" ${lock}>${ICO.star}</button>` +
    `<button data-act="bmore" aria-label="More for this event" title="More" ${lock}>${ICO.more}</button></span></div>${note ? `<p>${esc(note)}</p>` : ""}${set ? `<div class="set">${set}</div>` : ""}</header>`;
}

const unitTile = (u, off, solo = false) => solo
  ? `<div class="w ${(u.lit ?? u.on) ? "" : "off"}" aria-label="${esc(u.unit)}" ${off}>${boxPic(u.pic)}<b title="${esc(u.unit)}">${esc(u.unit)}</b>`
  : `<div class="w ${(u.lit ?? u.on) ? "" : "off"}" role="checkbox" tabindex="0" aria-checked="${u.on}" aria-label="${esc(u.unit)}" aria-disabled="${busy()}" data-act="bwant" data-k="${esc(u.unit)}" ${off}>${boxPic(u.pic)}<b title="${esc(u.unit)}">${esc(u.unit)}</b>`;
const wayNames = w => w.length > 2 ? "a wanted unit" : orList(w);

/* Genesis Hard: every chapter on one page, simply; a chapter's name opens its own page */
function genesisPanel(d, e) {
  const lock = busy() ? "disabled" : "", none = !e.chapters.some(c => c.active);
  const note = none ? "Tick a chapter to farm all its stages, or tick the units you want." : e.hidden ? "Hidden, so it isn't farmed." : e.on ? "" : "Switched off: the chapters keep their ticks.";
  return `<article class="ev">` + evHead(d, e, note, `<span class="fld">Team on auto ${teamSel(d, e.party, "Same as all: " + d.party)}${teamBtn("sm")}</span>`) +
    `<section class="gchs">` + e.chapters.map(c => { const shared = c.stages.some(isShared);
      return `<div class="ch" data-ch="${esc(c.eid)}"><button class="ck" role="checkbox" aria-checked="${c.on}" data-act="bev" data-k="${esc(c.eid)}" aria-label="Farm all stages of ${esc(c.name)}" title="${c.on ? "Stop farming all stages" : "Farm all stages"}" ${lock}></button>` +
        `<div class="cn"><button class="lnk" data-act="bopen" data-k="${esc(c.eid)}" title="Open this chapter: its stages one by one">${esc(chShort(c))}</button>${c.new ? '<span class="newc">New</span>' : ""}<small>${esc(c.name.slice(chShort(c).length + 2))}</small></div>` +
        `<div class="cu">${c.units.map(u => unitTile(u, `data-ev="${esc(c.eid)}"`, u.solo) + (u.solo ? "" : `<span class="ck"></span>`) + `</div>`).join("")}${shared ? `<select class="inp" data-in="bchway" data-k="${esc(c.eid)}" aria-label="Shared stages of ${esc(chShort(c))}" title="Stages that also drop units you don't want" ${lock}>${[["farm", "Shared: farm them"], ["leave", "Shared: leave out"], ["retreat", "Shared: retreat"]].map(([k, t]) => `<option value="${k}" ${k === c.way ? "selected" : ""}>${t}</option>`).join("")}</select>` : ""}</div>` +
        `<span class="cl ${c.farmed && !c.todo ? "ok" : ""}">${!c.farmed ? "" : c.todo ? c.todo + " left" : "Done"}</span></div>`; }).join("") + `</section></article>`;
}

function eventPanel(d, e) {
  const G = e.chapter, lock = busy() ? "disabled" : "", w = e.want, note = boxNote(e);
  let h = `<article class="ev">` + (G ? `<header class="evh"><button class="lnk mut" data-act="bopen" data-k="genesis">‹ All chapters</button><div class="nm"><h1>${esc(e.name)}</h1></div>${note ? `<p>${esc(note)}</p>` : ""}</header>` : evHead(d, e, note));
  // the units
  h += `<section><header><h2>Wanted from this ${G ? "chapter" : "event"}</h2>${G && e.units.length <= 1 ? "" : `<span class="lks">${w.length === e.units.length ? "" : `<button class="lnk mut" data-act="bwantall" data-v="1" ${lock}>Tick all</button>`}${w.length ? `<button class="lnk mut" data-act="bwantall" data-v="" ${lock}>Clear</button>` : ""}</span>`}</header><div class="want">` +
    e.units.map(u => unitTile(u, "", G && u.solo) +
      `<small>${u.main ? "Main · " : ""}${esc(u.where || plural(u.stages, "stage"))}</small>` + (G && u.solo ? "" : `<span class="ck"></span>`) +
      (u.on && u.events > 1 ? `<button class="lnk mut ev" data-act="bevery" data-k="${esc(u.unit)}" data-v="${u.wanted_in < u.events ? 1 : ""}" ${lock}>${u.wanted_in < u.events ? "Tick" : "Untick"} in all ${plural(u.events, u.word)}</button>` : "") + `</div>`).join("") +
    (e.ex_stages ? `<div class="w ${e.ex ? "" : "off"}" role="checkbox" tabindex="0" aria-checked="${e.ex}" aria-label="EX stages" aria-disabled="${busy()}" data-act="bex">${boxPic("", "EX")}<b>EX stages</b><small>${plural(e.ex_stages, "stage")}</small><span class="ck"></span></div>` : "") +
    (e.units.length || e.ex_stages ? "" : '<div class="empty">No soul shards drop here.</div>') + `</div></section>`;
  // its units' stages that drop others too
  const ofMine = e.stages.filter(s => s.want.length), shared = ofMine.filter(isShared);
  if (shared.length) {
    const nm = wayNames(w), solo = ofMine.length - shared.length;
    const why = {farm: "Some shards will go to units you don't want.",
      leave: solo ? `Leaves ${plural(solo, "stage")} where only wanted units drop.` : "Every stage of your units is shared, so none of them is farmed.",
      retreat: `A battle without ${nm} is left at once: 10% of its AP, no attempt used.`}[e.way];
    h += `<section><header><h2>Stages shared with other units</h2></header><div class="way3"><div class="seg" role="radiogroup" aria-label="Stages shared with other units">` +
      [["farm", "Farm them"], ["leave", "Leave them out"], ["retreat", `Retreat until ${nm} drops`]].map(([k, t]) => `<button role="radio" aria-checked="${e.way === k}" data-act="bway" data-k="${k}" ${lock}>${esc(t)}</button>`).join("") +
      `</div><p class="${e.way === "leave" && !solo ? "warn" : ""}">${esc(why)}</p></div></section>`;
  }
  // stage by stage (EX stages once their tile is ticked)
  const show = e.stages.filter(s => s.picked || !s.ex || e.ex);
  if (show.length) h += `<section class="st"><header><h2>What the farm will do</h2><span class="lks">${e.stages.some(s => s.picked) ? `<button class="lnk" data-act="bauto" ${lock} title="Back to what the units you want need">Undo my changes</button>` : ""}</span></header>` +
    `<table class="tbl"><thead><tr><th></th><th class="l">Stage</th><th class="l">Drops</th><th class="l">Today</th><th>Runs left</th></tr></thead><tbody>` +
    show.map(s => { const [txt, c, tip] = stageDo(d, e, s), rest = s.units.filter(u => !s.want.includes(u));
      const drops = s.ex ? "elemental shards" : s.want.length ? `<b>${esc(s.want.length > 2 ? s.want.slice(0, 2).join(", ") + " + " + (s.want.length - 2) : s.want.join(", "))}</b>${rest.length === 1 ? " or " + esc(rest[0]) : rest.length ? ` or ${rest.length} others` : ""}` :
        s.units.length ? esc(s.units.length > 2 ? s.units.length + " units" : s.units.join(", ")) : "no soul shards";
      return `<tr class="${s.on && e.farmed ? "" : "no"}"><td><button class="ck" role="checkbox" aria-checked="${s.on}" data-act="bstage" data-k="${esc(s.key)}" aria-label="Farm ${esc(s.title)}" ${lock}></button></td>` +
        `<td class="l n" title="${esc(s.title)}">${esc(s.short)}${s.tab && !G && !s.short.toLowerCase().includes(s.tab.toLowerCase()) ? ` <small>${esc(s.tab)}</small>` : ""}</td><td class="l wh" title="${esc(s.units.join(", "))}">${drops}</td><td class="l do ${c}" ${tip ? `title="${esc(tip)}"` : ""}>${esc(txt)}</td><td>${s.on ? s.left + "/" + s.max : ""}</td></tr>`; }).join("") + `</tbody></table></section>`;
  return h + `</article>`;
}

const boxDo = async (...a) => { const r = await call(...a); if (r) { S.data.box = r; draw(); } return r; };
const curEv = () => openEv(S.data.box);
// the neighbour an event can change places with: seen, and a favourite like it
const boxMates = e => S.data.box.events.filter(x => !x.hidden && x.fav === e.fav);
const saveName = async () => { const v = S.ren, e = curEv(); S.ren = null; if (v != null && v !== e.name) await boxDo("box_rename", e.eid, v); else draw(); };
Object.assign(ACT, {
  bopen: (a, k) => { S.ren = null; S.boxEv = k; if (/^gen\d/.test(k)) S.boxGen = true; draw(); const c = $("#page .evc"); if (c) c.scrollTop = 0; },
  bhid: () => { S.boxHid = !S.boxHid; draw(); },
  bgen: () => { S.boxGen = !S.boxGen; draw(); },
  bopt: () => { S.boxOpt = !S.boxOpt; draw(); $("#bopts")?.classList.add("in"); },
  bev: async (a, k, d) => { const e = boxAll(d).find(e => e.eid === k);
    if (!e.on && !e.picked && !/^gen\d/.test(k)) { S.ren = null; S.boxEv = k; draw(); return toast("Tick the units you want first"); }
    await boxDo("box_event", k, !e.on); },
  bwant: (a, k) => busy() || boxDo("box_want", a.dataset.ev || curEv().eid, k, a.getAttribute("aria-checked") !== "true"),
  bex: a => busy() || boxDo("box_ex", curEv().eid, a.getAttribute("aria-checked") !== "true"),
  bwantall: a => boxDo("box_want_all", curEv().eid, !!a.dataset.v),
  bevery: async (a, k) => { const on = !!a.dataset.v; if (await boxDo("box_want_everywhere", k, on)) toast(on ? `${k} ticked everywhere it drops` : `${k} unticked everywhere`); },
  bway: (a, k) => boxDo("box_way", curEv().eid, k),
  bunlock: () => boxDo("box_unlock", curEv().eid, !curEv().unlock),
  bstage: (a, k) => boxDo("box_stage", curEv().eid, k, a.getAttribute("aria-checked") !== "true"),
  bauto: () => boxDo("box_forget_picks", curEv().eid),
  bren: () => { S.ren = curEv().name; draw(); $("#ren").focus(); $("#ren").select(); },
  bfav: () => boxDo("box_fav", curEv().eid, !curEv().fav),
  bmore: a => { const e = curEv(), l = boxMates(e), i = l.indexOf(e);
    popMenu(a, `<button data-act="bmove" data-k="-1" data-close ${i > 0 ? "" : "disabled"}>Move up</button><button data-act="bmove" data-k="1" data-close ${i >= 0 && i < l.length - 1 ? "" : "disabled"}>Move down</button>` +
      `<button data-act="bhide" data-close>${e.hidden ? "Show it again<small>back in the list, farmed as it's set up</small>" : "Hide it<small>not farmed while it's hidden</small>"}</button>`); },
  bmove: (a, k) => { const e = curEv(), l = boxMates(e), o = l[l.indexOf(e) + +k]; S.boxEv = e.eid; if (o) return boxDo("box_move", e.eid, o.eid, +k > 0); },
  bhide: () => { const e = curEv(); S.boxEv = e.eid; if (!e.hidden) S.boxHid = true; return boxDo("box_hide", e.eid, !e.hidden); },
});
document.addEventListener("input", e => { if (e.target.id === "ren") S.ren = e.target.value; });
document.addEventListener("keydown", e => { if (e.target.id !== "ren") return;
  if (e.key === "Enter") saveName(); else if (e.key === "Escape") { S.ren = null; draw(); } });
document.addEventListener("click", e => { if (S.ren != null && e.target.id !== "ren" && S.page === "box") saveName(); }, true);   // before the click does its own
/* drag an event to change the order */
let boxDrag = null;
const boxRow = e => { const r = boxDrag && e.target.closest && e.target.closest('#bxlist .row[draggable="true"]'); if (!r || r.dataset.k === boxDrag) return null;
  const by = k => S.data.box.events.find(x => x.eid === k); return by(r.dataset.k).fav === by(boxDrag).fav ? r : null; };   // favourites stay on top
const lowerHalf = (e, r) => e.clientY > r.getBoundingClientRect().top + r.offsetHeight / 2;
const dropOff = list => document.querySelectorAll(list + " .row.drop").forEach(x => x.classList.remove("drop", "after"));
document.addEventListener("dragstart", e => { const r = e.target.closest && e.target.closest('#bxlist .row[draggable="true"]'); if (!r) return;
  boxDrag = r.dataset.k; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", boxDrag); });
document.addEventListener("dragover", e => { if (!boxDrag) return; dropOff("#bxlist"); const r = boxRow(e); if (!r) return;
  e.preventDefault(); r.classList.add("drop"); r.classList.toggle("after", lowerHalf(e, r)); });
document.addEventListener("drop", e => { const r = boxRow(e), k = boxDrag; boxDrag = null; dropOff("#bxlist"); if (!r) return;
  e.preventDefault(); boxDo("box_move", k, r.dataset.k, lowerHalf(e, r)); });
document.addEventListener("dragend", () => { boxDrag = null; dropOff("#bxlist"); });

/* Ex Genesis (2.5.3: on the Box events page, it was a page of its own): one pick per chapter,
   its Extra stages skip-ticketed, run by a farm of its own (Start Ex farm, or its task in My Day) */
const exHits = (x, q) => x.rows.filter(r => !q || r.title.toLowerCase().includes(q) || r.units.some(u => u.toLowerCase().includes(q)));
function exRow(x, q, open) {
  if (!x || !x.rows.length || (q && !"ex genesis".includes(q) && !exHits(x, q).length)) return "";
  const on = x.rows.filter(r => r.on);
  return `<div class="grp"><span>Ex Genesis</span><span>a farm of its own</span></div>` +
    row({act: "bopen", k: "ex", pos: on.length ? "EX" : "–", t: "Ex Genesis", d: on.length ? on.slice(0, 3).map(r => esc(r.title)).join(", ") + (on.length > 3 ? " …" : "") : "no chapter ticked",
      tm: on.length ? x.stages + " a day" : "–", full: "Ex Genesis: 1 skip ticket a stage, a day", c: on.length ? "yel" : "off", cls: (on.length ? "" : "skip") + (open === "ex" ? " sel" : "")});
}
function exPanel(d) {
  const x = d.ex, on = x.rows.filter(r => r.on), off = busy() ? "disabled" : "", every = on.length === x.rows.length;
  return `<article class="ev"><header class="evh"><div class="nm"><h1>Ex Genesis</h1></div><p>One skip ticket a day for each Extra stage of the ticked chapters: ${plural(x.stages, "stage")}.</p>` +
    `<div class="set"><button class="btn" data-act="run" data-k="ex" ${on.length && !busy() ? "" : "disabled"} title="Skip-tickets the Extra stages of the ticked chapters">Start Ex farm</button></div></header>` +
    `<section><header><h2>Chapters</h2><span class="lks"><button class="lnk mut" data-act="extick" data-k="*" ${off}>${every ? "Untick all" : "Tick all"}</button></span></header><div class="want exs">` +
    x.rows.map(r => `<div class="w ${r.on ? "" : "off"}" role="checkbox" tabindex="0" aria-checked="${r.on}" aria-label="${esc(r.title)}" aria-disabled="${busy()}" data-act="extick" data-k="${esc(r.key)}" title="${esc(r.title)}${r.units.length ? "\n" + esc(r.units.join(", ")) : ""}">` +
      `<b>${esc(r.title)}</b><small>${r.units.length ? esc(r.units.join(", ")) : plural(r.stages, "stage")}</small><span class="ck"></span></div>`).join("") + `</div></section></article>`;
}

/* Daily (2.5.1): a window from its task in My Day (it was a page of its own) */
function dailyOv(d, t) {
  let n = 0, g = "", list = "";
  for (const r of d.rows) {
    if (r.group !== g) { g = r.group; list += `<div class="grp"><span>${esc(g)}</span></div>`; }
    list += row({act: "dtick", k: r.key, pos: r.on ? ++n : "–", t: esc(r.title), d: `${r.ap} AP · ${r.a} a day${r.total == null ? "" : ` · ${r.total}/${r.limit} in all`}`,
      tm: r.used == null ? "–/" + r.a : r.used + " / " + r.a, sm: r.out ? "none left" : r.full ? "done today" : r.on ? "to run" : "not ticked",
      c: r.full ? "grn" : r.on ? "yel" : "off", cls: r.on ? "" : "skip",
      extra: r.custom ? `<button class="x" data-act="drm" data-k="${esc(r.key)}" aria-label="Remove ${esc(r.title)}" title="Remove from the list" ${busy() ? "disabled" : ""}>×</button>` : ""});
  }
  const table = d.rows.filter(r => r.on).map(r => {
    const ri = r.retreat_items || [];
    const rbtns = ri.length
      ? ri.map(n => `<button class="btn sm" style="width:max-content;font-weight:700;color:var(--yel)" data-act="dretreatpick" data-k="${esc(r.key)}" title="Click to add or remove items" ${busy() ? "disabled" : ""}>${esc(n)}</button>`).join("")
      : `<button class="btn sm" style="width:max-content;color:var(--mut)" data-act="dretreatpick" data-k="${esc(r.key)}" title="Pick items to retreat for" ${busy() ? "disabled" : ""}>off</button>`;
    return `<tr><td class="n l">${esc(r.title)}</td><td>${r.ap}</td><td>${r.used == null ? "–" : r.used}/${r.a}</td>` +
      `<td><input class="inp amt rn" data-in="druns" data-k="${esc(r.key)}" inputmode="numeric" value="${r.runs ?? ""}" placeholder="${r.limit ?? "1"}" aria-label="Runs a day for ${esc(r.title)}" title="Runs a day (blank: the game's ${r.limit ? r.limit : "count"}). Never more than the game allows." ${busy() ? "disabled" : ""}></td>` +
      `<td class="l"><select class="inp" data-in="dparty" data-k="${esc(r.key)}" aria-label="Party">${(d.parties.includes(r.party) ? d.parties : [...d.parties, r.party]).map(p => `<option ${p === r.party ? "selected" : ""}>${esc(p)}</option>`).join("")}</select></td>` +
      `<td class="l"><div style="display:flex;flex-direction:column;align-items:flex-start;gap:3px">${rbtns}</div></td></tr>`;
  }).join("");
  const head = `${d.left ? d.left + " left today" : d.read ? "done for today" : "today's counts not read yet"} · ${d.ticked} ticked · ${d.runs} runs, ${d.ap} AP a day · resets in ${esc(d.reset)}`;
  return `<div class="ovl" data-act="dlybg"><div class="pk dly" role="dialog" aria-modal="true" aria-label="Daily stages">` +
    `<div class="pkh"><h2>Daily stages</h2><span>${head}</span>${t ? tg("dlyon", t.on, "In " + esc(dayName()), `data-k="${esc(t.id)}"`) : ""}</div>` +
    `<div class="pkbody"><div class="pkl scroll">${list || '<div class="pkhint">No stages yet: press + Add stages.</div>'}</div>` +
    `<div class="pkr dlr"><div class="scroll grow" style="overflow-x:auto">${table ? `<table class="tbl"><thead><tr><th class="l">Party for each ticked stage</th><th>AP</th><th>Today</th><th>Runs</th><th class="l">Party</th><th class="l">Retreat for</th></tr></thead><tbody>${table}</tbody></table>` : '<div class="pkhint">Tick stages on the left: each gets its party here (Keep current: the game\'s own pick).</div>'}</div>` +
    `<div class="dlo">${tg("dopt", d.leaves, "Use leaves", 'data-k="leaves"')}${tg("dopt", d.restore, "Put my party back", 'data-k="restore"')}${tg("dopt", d.home, "Home after", 'data-k="home"')}</div></div></div>` +
    `<div class="pkf"><button class="btn" data-act="pkopen">+ Add stages</button><button class="btn" data-act="run" data-k="daily_read" ${busy() ? "disabled" : ""}>Read from game</button>${teamBtn()}` +
    `<span class="sp"></span><button class="btn" data-act="dlyclose">Close</button></div></div></div>`;
}
/* "+ Add stages": the saved banner scan on the left, the picked banner's stages on the right */
function picker(p) {
  const P = S.picker;
  let left = "";
  for (const sec of p.sections) {
    const shown = P.show.has(sec.list), rows = sec.banners.filter(b => shown || b.state !== "added");
    left += `<div class="pks">${esc(sec.label)}</div>` + rows.map(b => `<button class="pkb ${b.id === P.bid ? "on" : ""} ${b.state === "open" ? "" : "dim"}" data-act="pkpick" data-k="${esc(b.id)}"><span>${esc(b.name)}</span><i>›</i></button>`).join("");
    if (!rows.length && !sec.added && !sec.other) left += `<div class="pkn">${p.scanning ? "…" : "nothing read yet"}</div>`;
    if (sec.added && !shown) left += `<div class="pkn">${sec.added} already on your list <button class="lnk" data-act="pkshow" data-k="${esc(sec.list)}">show</button></div>`;
    if (sec.other) left += `<div class="pkn">${sec.other} open their own screen</div>`;
  }
  const b = p.banner;
  const right = !b ? `<div class="pkhint">${p.empty && !p.scanning ? "No banners read yet. <b>Read the banners</b> goes through Daily Quests and Event Quest in the game (no runs, no AP)." : "Pick a banner to see its stages."}</div>` :
    `<h3>${esc(b.name)}</h3><div class="pki"><span>${esc(b.info)}</span><button class="lnk" data-act="pkscan" data-k="${esc(b.id)}" ${busy() ? "disabled" : ""}>Rescan this banner</button></div>` +
    b.stages.map(s => `<label class="pkst ${s.on_list ? "have" : ""}"><input type="checkbox" data-in="pktick" data-k="${esc(s.key)}" ${s.on_list || P.ticks.has(s.key) ? "checked" : ""} ${s.on_list ? "disabled" : ""}><span>${esc(s.short)}</span><small>${s.on_list ? "on your list" : esc(s.bits)}</small></label>`).join("");
  const n = P.ticks.size;
  return `<div class="ovl" data-act="pkbg"><div class="pk" role="dialog" aria-modal="true" aria-label="Add daily stages">` +
    `<div class="pkh"><h2>Add daily stages</h2><span>${p.scanning ? "Reading the game (no runs)…" : esc(p.scanned)}</span>` +
    `<button class="btn sm" data-act="${p.scanning ? "pkstop" : "pkscan"}" ${!p.scanning && busy() ? "disabled" : ""}>${p.scanning ? "Stop scan" : p.empty ? "Read the banners" : "↻ Rescan"}</button></div>` +
    `<div class="pkbody"><div class="pkl scroll">${left}</div><div class="pkr scroll">${right}</div></div>` +
    `<div class="pkf"><button class="btn" data-act="pkclose">Cancel</button><button class="btn go" data-act="pkadd" ${n ? "" : "disabled"}>${n === 1 ? "Add 1 stage" : `Add ${n} stages`}</button></div></div></div>`;
}

/* Shops */
R.shops = d => {
  const q = S.shopSearch.trim().toLowerCase();
  const hits = s => !q ? 0 : (s.items || []).filter(n => n.toLowerCase().includes(q)).length;
  const shown = !q ? d.shops : d.shops.filter(s => s.name.toLowerCase().includes(q) || s.title.toLowerCase().includes(q) || hits(s));
  // the number on the right follows the order the list is in (2.3.1)
  const shopNum = s => ({to_farm: [num(s.to_farm), "to farm"], coins: [num(s.coins), "coins owned"],
    share: [Math.round(s.share * 100) + "%", "you can buy"], not_bought: [num(s.not_bought), "not bought"],
    sold_out: [num(s.sold_out), "sold out"],
    goal: s.goal_left == null ? ["–", "no goal"] : s.goal_left === 0 ? ["✓", "goal reached"] : [num(s.goal_left), "goal to farm"]}[d.sort]
    || [num(s.left_total), "left to buy"]);
  const shopRow = (s, k) => { const [tm, sm] = shopNum(s); return row({act: "shop", k: s.key, pos: k + 1, t: esc(s.name),
    d: (s.daily ? '<i class="chip y first">Daily</i>' : "") + (q && hits(s) ? hits(s) + (hits(s) === 1 ? " item matches" : " items match") : num(s.coins) + " coins · " + (d.sort === "goal" && s.goal ? "goal " + num(s.goal) : s.not_bought + " not bought")), tm, sm, c: s.key === d.key ? "yel" : "off", cls: s.key === d.key ? "sel" : "",
    extra: `<button class="fav${s.fav ? " on" : ""}" data-act="shopfav" data-k="${esc(s.key)}" aria-pressed="${!!s.fav}" aria-label="Favourite ${esc(s.name)}" title="${s.fav ? "Take out of Favourites" : "Add to Favourites"}">${s.fav ? "★" : "☆"}</button>`}); };
  const vis = shown.filter(s => !s.hidden || q), hid = q ? [] : shown.filter(s => s.hidden);
  // 2.7.2: favourites first, in the list's own order
  const favs = vis.filter(s => s.fav), rest = vis.filter(s => !s.fav);
  const grp = t => `<div class="grp"><span>${t}</span></div>`;
  const tower = (favs.length ? grp("Favourites") + favs.map(shopRow).join("") + (rest.length ? grp("Shops") : "") : "") +
    rest.map((s, k) => shopRow(s, favs.length + k)).join("") + (hid.length ? `<button class="fold" data-act="shophid">${S.shopHid ? "▾" : "▸"} Hidden shops (${hid.length})</button>` + (S.shopHid ? hid.map((s, k) => shopRow(s, vis.length + k)).join("") : "") : "");
  const sorts = `<select class="inp" data-in="shopsort" aria-label="Sort shops">${d.sorts.map(([k, v]) => `<option value="${k}" ${k === d.sort ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>` +
    `<button class="btn sm" data-act="shopdir" title="${d.desc ? "Biggest first" : "Smallest first"}" aria-label="Flip the order">${d.desc ? "↓" : "↑"}</button>`;
  const sh = d.shop;
  let mid;
  if (!sh) mid = `<div class="hero"><div class="lbl"><span class="badge">COIN SHOPS</span>${d.buy_on ? "buying is on" : "reads only · never buys"}</div><div class="acts"><button class="btn" data-act="run" data-k="shops" ${busy() ? "disabled" : ""}>Scan shops</button></div><h1>Shops</h1><div class="clock"><b>0</b><span>shops read so far<br>scan once with the game open</span></div></div>`;
  else {
    const t = sh.totals;
    // only the shop's own name matched: all its items. Asked of everything it sells, not of the rows
    // this tab shows - else a match that's sold out showed every other item on Not bought
    const qi = q && (d.shops.find(s => s.key === d.key) || {items: []}).items.some(n => n.toLowerCase().includes(q)) ? q : "";
    const items = sh.rows.filter(i => !qi || i.name.toLowerCase().includes(qi)).map(i => `<tr class="${i.sold_out ? "sold" : ""}"><td><button class="ck" role="checkbox" aria-checked="${i.ticked}" data-act="item" data-k="${esc(i.iname)}" ${i.sold_out ? "disabled" : ""} aria-label="Tick ${esc(i.name)}"></button></td>` +
      `<td class="n l">${esc(i.name)}${i.reset === "daily" ? '<i class="chip y">Daily</i>' : ""}${i.elsewhere ? `<button class="chip all${i.everywhere ? " on" : ""}" data-act="itemall" data-k="${esc(i.iname)}" title="${i.everywhere ? "Untick it in every shop" : "Tick it in every shop that sells it"}">${i.everywhere ? "✓ " : ""}${i.elsewhere + 1} shops</button>` : ""}</td>` +
      `<td>${num(i.price)}${i.num > 1 ? ` <small style="color:var(--mut)">×${i.num}</small>` : ""}</td><td>${i.unlimited ? "∞" : num(i.left) + "/" + num(i.max)}</td><td>${i.sold_out ? "Sold out" : num(i.rest)}</td>` +
      `<td>${i.ticked && !i.sold_out ? `<input class="inp amt" data-in="shopwant" data-k="${esc(i.iname)}" inputmode="numeric" value="${i.capped ? esc(i.want) : ""}" placeholder="${i.unlimited ? "0" : "all " + num(i.left)}" aria-label="How many of ${esc(i.name)}" title="Stop after this many (blank: all that's left)">` : ""}</td></tr>`).join("");
    const segs = [["all", "All"], ["not_bought", "Not bought"], ["sold_out", "Sold out"]].concat(t.daily ? [["daily", "Daily"]] : []);
    mid = `<div class="hero"><div class="lbl two"><span class="badge">${d.shops.length} COIN SHOPS</span><span class="cut" title="${esc(d.scanned)}">${esc(d.scanned)} · ${d.buy_on ? "buying is on" : "reads only, never buys"}</span></div>` +
      `<div class="acts"><button class="btn" data-act="shopmore" aria-label="More for this shop">⋯</button><button class="btn" data-act="run" data-k="shops" ${busy() ? "disabled" : ""}>Scan shops</button></div><div class="nm"><h1 title="${esc(sh.title)}">${esc(sh.name)}</h1><button class="lnk" data-act="shopren" aria-label="Rename this shop" title="Rename: your own name for this shop">✎</button></div>` +
      `<div class="clock"><b>${num(sh.coins)}</b><span>${esc(sh.coin_name)} owned · ${num(t.left_total)} worth left to buy<br>${t.items} items · ${t.not_bought} not bought · ${t.sold_out} sold out${t.daily ? ` · ${t.daily} daily` : ""}</span></div></div>` +
      `<div style="flex:none;display:flex;gap:8px;align-items:center"><span class="seg">${segs.map(([k, v]) => `<button data-act="show" data-k="${k}" aria-pressed="${S.shopShow === k}">${v}</button>`).join("")}</span></div>` +
      `<section class="panel grow"><div class="scroll"><table class="tbl"><thead><tr><th></th><th class="l">Item</th><th>Cost</th><th>Stock</th><th>Remaining</th><th>Amount</th></tr></thead><tbody>${items || `<tr><td></td><td class="l" colspan="5">${S.shopSearch ? `No item here matches "${esc(S.shopSearch)}"` : "Nothing here"}</td></tr>`}</tbody></table></div></section>` +
      `<div class="ctl">Ticked: <b>${num(sh.ticked_cost)}</b> coins · you have ${num(sh.coins)} · <b>${num(sh.to_farm)}</b> to farm<span class="sp"></span>` +
      tg("shopbuyon", d.buy_on, "Buying", 'title="Let TACMonkey buy the ticked items in the game"') +
      (d.buy_on ? `<button class="btn" data-act="shopbuy" ${sh.ticked_cost && sh.kind === "coin" && !busy() ? "" : "disabled"}>Buy ticked</button>` : "") +
      (d.goals > 1 ? `<button class="btn" data-act="shopgoals">Goals for ${d.goals} shops</button>` : "") +
      `<button class="btn go" data-act="shopgoal" ${sh.ticked_cost ? "" : "disabled"}>Set goal on ${esc(d.script)}</button></div>`;
  }
  const none = q ? `<div class="empty">No shop or item matches "${esc(S.shopSearch)}".</div>` : '<div class="empty">No shops read yet.</div>';
  return `<main><section class="tower"><div class="th">Shops<span class="srt">${q ? shown.length + " of " + d.shops.length + " shops" : sorts}</span></div>${d.shops.length ? `<div class="find"><input class="inp" id="shopsearch" type="search" placeholder="Search shops or items" aria-label="Search shops or items" value="${esc(S.shopSearch)}"></div>` : ""}<div class="scroll">${tower || none}</div></section>` +
    `<section class="col">${mid}</section>${msgs(d.messages, "Messages")}</main>`;
};
/* the Buy warning: every item, how many, what it costs, and what won't be bought */
async function shopBuy(d) {
  const p = await call("shop_buy_plan", d.key);
  if (!p || !p.rows.length) return toast("Nothing ticked to buy");
  const lines = p.rows.map(r => `${r.name} ×${num(r.count)}${r.num > 1 ? ` (${num(r.count * r.num)} pcs)` : ""}: ${num(r.cost)}` + (r.afford < r.count ? ` (coins cover ${num(r.afford)})` : ""));
  const text = `TACMonkey will buy these in ${p.name} in the game:\n\n${lines.join("\n")}\n\nCost: ${num(p.cost)} of your ${num(p.coins)} ${p.coin_name}.` +
    (p.short ? `\nYour coins run out first: ${num(p.short)} of them won't be bought.` : "") +
    "\n\nThe game can't undo a purchase. Keep the game open and don't touch it until it's done.";
  if (!await ask({title: "Buy in the game?", text, ok: `Buy for ${num(p.spend)} coins`, danger: true})) return;
  if (await call("run", "shop_buy", d.key)) toast("Buying…"); else toast("Something is running already");
  return poll();
}
/* VCR */
/* Leaves */
const R_leaves = d => `<main><section class="tower"><div class="th">Who uses leaves<span>refills</span></div>` +
  [["Box events", "always, with the limits here"], ["Genesis / Ex", "always, with the limits here"], ["Daily stages", "its own switch"], ["AP refill button", "in scripts"]]
    .map((s, k) => row({pos: k + 1, t: s[0], d: s[1], c: k === 3 ? "pur" : "grn"})).join("") +
  `<div class="flag"><span>Blank: no limit</span></div></section>` +
  `<section class="col">${setTabs()}<div class="hero"><div class="lbl"><span class="badge">ALCHEMY DROPS</span>for AP refills</div><h1>Leaves</h1>` +
  `<div class="clock"><b>×${d.leaf_per}</b><span>Alchemy Drops a refill<br>${d.leaf_most ? "at most " + d.leaf_most + " a session" : "no session limit"}</span></div></div>` +
  `<div class="form"><div class="fr"><div><b>A refill</b><small>Alchemy Drops used for one AP refill</small></div>${stepper("leaf_per", d.leaf_per)}</div>` +
  `<div class="fr"><div><b>At most a session</b><small>blank: no limit</small></div>${stepper("leaf_most", d.leaf_most)}</div>` +
  `<div class="fr"><div><b>Stop below</b><small>stop the farm instead of refilling when fewer than this are owned</small></div>${stepper("leaf_floor", d.leaf_floor)}</div>` +
  `<div class="fr"><div><b>Which leaves</b><small>${d.leaf_item === "drops" ? "Alchemy Drops only" : "mini leaves, as many as make up a refill's AP; the limits above count Alchemy Drops only"}</small></div>` +
  `<span class="seg">${[["drops", "Alchemy Drops"], ["mini_first", "Mini leaves first"], ["mini", "Mini leaves only"]].map(([k, v]) => `<button data-act="leafitem" data-k="${k}" aria-pressed="${d.leaf_item === k}">${v}</button>`).join("")}</span></div></div>` +
  `<div class="grow"></div></section>${msgs(d.messages)}</main>`;

/* Buttons */
const R_buttons = d => `<main><section class="tower"><div class="th">Popups<span>automatic with the mod</span></div>` +
  d.popups.map((p, k) => row({pos: k + 1, t: esc(p[0]), d: "pressed: " + esc(p[1]), c: "grn"})).join("") +
  `<div class="grp"><span>Pressed in every script</span></div><div class="sample">${d.every.length ? d.every.map(esc).join(", ") : 'None. In Customize, open a button and tick "Press in every script".'}</div></section>` +
  `<section class="col">${setTabs()}<div class="hero"><div class="lbl"><span class="badge">BUTTON PICTURES</span>what the scripts look for</div><div class="acts"><button class="btn" data-act="folder">Open folder</button></div><h1>Buttons</h1>` +
  `<div class="clock"><b>${d.count}</b><span>button pictures<br>in ${d.scripts} scripts</span></div></div>` +
  `<div class="pics">${d.pics.map(p => `<div class="bt"><i></i><div class="pic"><img src="${p.pic}" alt=""></div><div class="c"><b><em>${esc(p.name)}</em></b><small>${esc(p.from)}</small></div></div>`).join("")}</div>` +
  `<div class="key"><span>The first ${d.pics.length} of ${d.count}</span><span>A picture counts as found at ${d.threshold.toFixed(2)} or above (Settings)</span></div>` +
  `<div class="grow"></div><div class="ctl"><button class="btn" data-act="customize">Customize script</button><span class="sp"></span></div></section>` +
  `<section class="rc"><h2>Where they live</h2><div class="scroll">${Object.entries(d.homes).map(([h, n]) => `<div class="msg"><time>${esc(h)}</time><span>${n} picture${n === 1 ? "" : "s"}</span></div>`).join("")}</div></section></main>`;

/* Settings */
const R_general = d => `<main><section class="tower"><div class="th">About<span>versions</span></div>` +
  [["TACMonkey", d.version], ["Mod TAC Auto Tap", d.mod], ["Window", "WebView2"]].map((s, k) => row({pos: k + 1, t: s[0], d: esc(s[1]), c: k < 2 ? "grn" : "off"})).join("") +
  `</section><section class="col">${setTabs()}<div class="hero"><div class="lbl"><span class="badge">SETTINGS</span>for this PC</div><h1>Settings</h1>` +
  `<div class="clock"><b>${d.threshold.toFixed(2)}</b><span>match threshold<br>lower it if a button is missed</span></div></div>` +
  `<div class="form"><div class="fr"><div><b>Match threshold</b><small>how sure a picture match must be (0.50 to 0.99)</small></div>${stepper("threshold", d.threshold.toFixed(2))}</div>` +
  `<div class="fr"><div><b>Keep this window on top</b></div>${tg("set", d.on_top, "", 'data-k="on_top"')}</div>` +
  `<div class="fr"><div><b>Windows notification</b><small>when a script or farm finishes</small></div>${tg("set", d.notify_done, "", 'data-k="notify_done"')}</div>` +
  `<div class="fr"><div><b>Skip the mercenary</b><small>scripts go straight to Go! without hiring</small></div>${tg("set", d.skip_merc, "", 'data-k="skip_merc"')}</div>` +
  `<div class="fr"><div><b>Finish the last run</b><small>with a run limit, let the last quest end, then go home</small></div>${tg("set", d.finish_home, "", 'data-k="finish_home"')}</div>` +
  `<div class="fr"><div><b>Keep auto on in battles</b><small>if a battle starts with auto off, it's turned on once; not in multiplayer</small></div>${tg("set", d.keep_auto, "", 'data-k="keep_auto"')}</div>` +
  `<div class="fr"><div><b>Save an error picture after</b><small>minutes of a script recognising nothing; never while a battle plays on auto</small></div>${stepper("picture_after", d.picture_after)}</div>` +
  `<div class="fr"><div><b>Check for updates</b><small>when TACMonkey starts</small></div><span style="display:flex;gap:10px;align-items:center;flex:none"><button class="btn sm" data-act="updcheck">Check now</button>${tg("set", d.check_updates, "", 'data-k="check_updates"')}</span></div>` +
  `<div class="fr"><div><b>Share farm stats</b><small>stages, drops, timings and problems, under a random id, to help fix and improve TACMonkey</small></div>${tg("set", d.share_stats, "", 'data-k="share_stats"')}</div>` +
  `<div class="fr"><div><b>Step engine</b><small>finds its way around the game by looking at the screen first; off: the old way</small></div>${tg("set", d.engine, "", 'data-k="engine"')}</div>` +
  `<div class="fr"><div><b>Pause key</b><small>pause or continue a farm, from any window</small></div>${keySel("key_pause", d.keys[0], d.key_names)}</div>` +
  `<div class="fr"><div><b>Stop key</b><small>stop a farm, from any window</small></div>${keySel("key_stop", d.keys[1], d.key_names)}</div></div>` +
  `<div class="grow"></div></section><section class="rc"><h2>Keys</h2><div class="msg"><time>${esc(d.keys[0])}</time><span>Pause or continue, from any window</span></div><div class="msg"><time>${esc(d.keys[1])}</time><span>Stop, from any window</span></div></section></main>`;
/* Settings (2.5.3: the gear at the top left): General, Leaves and Buttons as tabs */
const setTabs = () => `<span class="seg tabs" role="tablist" aria-label="Settings">${SET_TABS.map(([k, n]) => `<button role="tab" data-act="settab" data-k="${k}" aria-pressed="${S.setTab === k}" aria-selected="${S.setTab === k}">${n}</button>`).join("")}</span>`;
R.settings = d => S.setTab === "leaves" ? R_leaves(d) : S.setTab === "buttons" ? (d.btn ? R_buttons(d.btn) : "") : S.setTab === "health" ? (d.health ? R_health(d.health) : "") : R_general(d);
/* 2.9: what TACMonkey needs, checked when the tab opens; Start the game; Send report */
const R_health = h => { const bad = h.rows.filter(r => r.st === "bad").length, warn = h.rows.filter(r => r.st === "warn").length;
  const closed = h.rows.some(r => r.fix === "start");
  return `<main class="hl"><section class="col">${setTabs()}<div class="hero"><div class="lbl"><span class="badge">HEALTH</span>checked at ${esc(h.at)}</div><h1>${bad ? `${bad} thing${bad === 1 ? "" : "s"} to fix` : warn ? "Ready, with notes" : "All good"}</h1></div>` +
    `<div class="hdo"><button class="btn ${closed ? "go" : ""}" data-act="hstart" ${h.idle ? "" : "disabled"} title="${closed ? "Opens the launcher, presses Play and goes to the home screen" : "From where the game is now, the title too"}">${closed ? "Start the game" : "Go to the home screen"}</button>` +
    `<button class="btn" data-act="hreport" title="One zip with the last two days' log, errors, settings and pictures. Nothing is sent by itself.">Send report</button>` +
    `<button class="btn" data-act="hcheck">Check again</button></div>` +
    (S.report ? `<div class="msg good"><span>Saved ${esc(S.report.name)} (${esc(S.report.what)}). Its folder is open: send that file.</span></div>` : "") +
    `<div class="form">${h.rows.map(r => `<div class="fr"><div><b>${esc(r.title)}</b><small>${esc(r.text)}</small></div><span class="hs ${r.st}">${r.st === "ok" ? "OK" : r.st === "warn" ? "Look" : "Fix"}</span></div>`).join("")}</div><div class="grow"></div></section></main>`; };
const keySel = (k, v, names) => `<select class="inp" data-in="${k}" aria-label="${k === "key_pause" ? "Pause key" : "Stop key"}">${names.map(n => `<option ${n === v ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>`;

/* ---------- updates, and scripts the developer pushed ---------- */
async function offerScript(o) {
  if (S.offering || document.querySelector(".ask")) return;   // one question at a time: the next poll asks again
  S.offering = true;
  const a = await ask({title: o.update ? `New version of ${o.name}` : `New script: ${o.name}`, text: (o.note ? o.note + "\n\n" : "") + "It's added as a new script. Your own scripts aren't changed.", ok: "Add it", no: "Not now", alt: "Never for this one"});
  const r = await call("script_offer", o.sid, a === true ? "add" : a === "alt" ? "never" : "later");
  S.offering = false;
  if (r && r.error) toast(r.error); else if (r && r.name) { toast(`Added ${r.name}`); if (S.page === "scripts") load(); }
  return poll();
}
async function updateClick() {
  const u = S.poll.update;
  if (!u || u.busy) return;
  if (!u.ready) {
    const r = await call("update_start");
    if (r === "busy") toast("Stop the farm first, then update");
    return poll();
  }
  const mod = await call("update_mod_changes");
  const game = mod ? "If the game is open, close it too, so the mod can be updated." : "The in-game mod stays the same, so the game can stay open.";
  if (!await ask({title: `Update to ${u.version}`, text: `TACMonkey will close and the setup will update it to ${u.version}, then open it again.\n\n${game}\n\nWindows may say it protected your PC: choose More info > Run anyway.`, ok: "Update now"})) return;
  if (!await call("update_install")) toast("Stop the farm first, then update");
}

/* ---------- events ---------- */
document.addEventListener("pointerdown", e => { S.down = e.target; }, true);
document.addEventListener("click", async e => {
  if (e.target.classList?.contains("ovl") && S.down && S.down !== e.target) return;   // a drag out of a window doesn't close it (2.8)
  const nb = e.target.closest("[data-page]");
  if (nb) return go(nb.dataset.page);
  if (e.target.closest("#openlog")) return openLog();
  const m = e.target.closest(".menu button[data-add]");
  if (m) { $(".menu")?.remove(); const [kind, script] = m.dataset.add.split("|");
    const had = new Set(S.data.today.tasks.map(t => t.id));
    S.data.today = await call("queue_add", kind, script || null, 0);
    const t = script === "set" && S.data.today.tasks.find(t => !had.has(t.id));
    if (t) S.bxs = await call("box_set_view", t.id);   // a new set: pick its events
    return draw(); }
  const lm = e.target.closest(".menu button[data-lim]");
  if (lm) { $(".menu")?.remove(); const [id, v] = lm.dataset.lim.split("|");
    S.data.today = await call("queue_set", id, "mins", parseInt(v) || 0); return draw(); }
  if (!e.target.closest(".menu.keep") || e.target.closest(".menu [data-close]")) $(".menu")?.remove();
  if (e.target.closest("#upd")) return updateClick();
  const a = e.target.closest("[data-act]");
  if (!a || a.disabled) return;
  const act = a.dataset.act, k = a.dataset.k, d = S.data[S.page];
  if (ACT[act]) return ACT[act](a, k, d, e);
  switch (act) {
    case "qtick": { const t = d.tasks.find(t => t.id === k); S.data.today = await call("queue_set", k, "on", !t.on); draw();
      if (!t.on && !S.data.today.tasks.find(t => t.id === k).on) toast("It starts where you are: open its screen in the game, then press its ▶"); return; }
    case "up": case "down": e.stopPropagation(); S.data.today = await call("queue_move", k, act === "up" ? -1 : 1); return draw();
    case "rm": e.stopPropagation(); S.data.today = await call("queue_remove", k); return draw();
    case "retry": e.stopPropagation(); if (await call("queue_retry", k)) toast("Running it again"); return;
    case "qstart": if (await call("queue_start")) toast("Started: " + d.name); return poll();
    case "addtask": return addMenu(a);
    case "qlim": e.stopPropagation(); return limMenu(a, k);
    case "script": return load("scripts", k);
    case "runscript": if (await call("run", "script", d.cur, d.runs || 0)) toast("Started " + d.cur); return poll();
    case "qscript": await call("queue_add", "script", d.cur, d.runs || 0); return toast("Added to My Day");
    case "runs": case "leaf_per": case "leaf_most": case "leaf_floor": case "picture_after": case "threshold": return stepBy(act, +a.dataset.d);
    case "customize": S.cz = {script: (S.data.scripts && S.data.scripts.cur) || null, sel: null}; S.czp = S.czlib = null; return go("customize");
    case "folder": await call("open_folder", k || null); return;
    case "smenu": { const def = d.scripts.length && d.scripts[0].name === d.cur;   // Default (first) stays
      return popMenu(a, `<button data-act="snew" data-close>New script…</button><button data-act="simport" data-close>Import a script file…</button>` +
        (def ? "" : `<button data-act="sdel" data-k="${esc(d.cur)}" data-close class="red">Delete ${esc(d.cur)}…</button>`)); }
    case "snew": { const n = await ask({title: "New script", text: "A name for it (e.g. Fire merc). It starts empty: add its buttons next.", input: "", ok: "Make it"}); if (!n || !n.trim()) return;
      const r = await call("script_new", n); if (!r) return; if (r.error) return toast(r.error);
      S.data.scripts = r; S.cz = {script: r.cur, sel: null}; toast(`Made ${r.cur}: press + Add button`); return go("customize"); }
    case "simport": { const r = await call("script_import"); if (!r || r.cancel) return; if (r.error) return toast(r.error);
      S.data.scripts = r; draw(); return toast(`Imported ${r.imported.name}: ${r.imported.images} button pictures`); }
    case "sdel": { if (!await ask({title: "Delete a script", text: `Delete the script ${k}?\n\nIts folder (button pictures, item goals, settings) goes to the Recycle Bin, so you can still get it back from there.`, ok: "Delete", danger: true})) return;
      const r = await call("script_delete", k); if (!r) return; if (r.error) return toast(r.error);
      S.data.scripts = r; draw(); return toast(`Deleted ${k}`); }
    case "leafitem": await call("set", "leaf_item", k); return load();
    case "set": { const cur = a.querySelector(".tg").getAttribute("aria-checked") === "true"; await call("set", k, !cur); return load(); }
    case "boxrefresh": { toast("Checking for new box events…"); const r = await call("box_refresh"); if (r) toast(r.ok ? `${r.events} events live` : "Couldn't check: " + r.why); return load(); }
    case "updcheck": { toast("Checking for updates..."); const r = await call("update_check", true);
      if (r && r.version) { S.updLater = null; toast(`TACMonkey ${r.version} is available: use Update at the top`); }
      else if (r && r.none) toast("This is the latest version"); else toast("The check failed: see the log");
      return poll(); }
    case "qadd": await call("queue_add", k); return toast("Added to My Day");
    case "run": if (await call("run", k)) toast("Started"); else toast("Something is running already"); return poll();
    case "upics": { const r = await call("box_pic_size", k); if (r) { S.data.box = r; draw(); } return; }
    case "extick": { if (busy() || !d.ex) return; const r = k === "*" ? null : d.ex.rows.find(r => r.key === k); const v = await call("ex_tick", k, r ? !r.on : true); if (v) { d.ex = v; draw(); } return; }
    case "settab": S.setTab = k; return load("settings");
    case "hcheck": return load("settings");
    case "hstart": if (await call("start_game")) toast("Started"); else toast("Something is running already"); return poll();
    case "hreport": { a.disabled = true; const r = await call("send_report"); a.disabled = false;
      if (!r) return; if (r.error) return toast(r.error); S.report = r; return draw(); }
    case "checkbtn": if (await call("check_buttons")) toast("Checking the buttons on the game's screen…"); else toast("Stop the farm first"); return;
    case "gstep": { const g = d.goals.find(g => String(g.id) === k); if (!g) return;
      const v = Math.max(0, (g.count || 0) + +a.dataset.d * 10); S.data.scripts = await call("goal_count", g.id, v); return draw(); }
    case "grm": { const g = d.goals.find(g => String(g.id) === k);
      if (g && await ask({title: "Remove item goal", text: `Remove the item goal ${g.name || "(a picture)"} from ${d.cur}?`, ok: "Remove", danger: true})) { S.data.scripts = await call("goal_remove", g.id); draw(); } return; }
    case "gpick": { a.disabled = true; const r = await call("goal_drops"); a.disabled = false;
      if (!r) return; if (r.error) return toast(r.error);
      return popMenu(a, r.map(x => `<button data-act="gadd" data-k="${esc(x.name)}" data-close>${x.listed ? "✓ " : ""}${esc(x.name)}${x.owned != null ? `<small>owned ${num(x.owned)}</small>` : ""}</button>`).join("")); }
    case "gadd": S.data.scripts = await call("goal_pick", k); return draw();
    case "gpic": return popMenu(a, `<button data-act="gcap" data-close>Capture<small>drag a box round the icon on the game</small></button><button data-act="gfile" data-close>From file<small>a picture of the item</small></button>`);
    case "gcap": if (await call("goal_capture")) toast("A window opens: drag a box round the item's icon, then Enter"); else toast("Stop the farm first"); return;
    case "gfile": { const r = await call("goal_file"); if (r && r.error) return toast(r.error); if (r) { S.data.scripts = r; draw(); } return; }
    case "gmove": { const others = d.scripts.map(s => s.name).filter(n => n !== d.cur);
      if (!others.length) return toast("There's no other script to copy them to");
      return popMenu(a, `<div class="mh">Item goals of ${esc(d.cur)}</div>` +
        d.goals.map(g => `<label class="mk"><input type="checkbox" value="${esc(g.id)}" checked>${esc(g.name || "(a picture)")}${g.count ? `<small>${num(g.count)}</small>` : ""}</label>`).join("") +
        `<div class="mr">To <select class="inp" id="gto">${others.map(n => `<option>${esc(n)}</option>`).join("")}</select></div>` +
        `<div class="mr"><button class="btn go sm" data-act="gxfer" data-k="copy" data-close>Copy</button><button class="btn sm" data-act="gxfer" data-k="move" data-close>Move</button><button class="btn sm" data-close>Cancel</button></div>`, true); }
    case "gxfer": { const box = a.closest(".menu"), ids = [...box.querySelectorAll("input:checked")].map(i => i.value);
      const to = box.querySelector("#gto").value; if (!ids.length) return;
      const gids = d.goals.filter(g => ids.includes(String(g.id))).map(g => g.id);
      S.data.scripts = await call("goal_transfer", gids, to, k === "move"); draw();
      return toast(`${k === "move" ? "Moved" : "Copied"} ${gids.length} goal${gids.length === 1 ? "" : "s"} to ${to}`); }
    case "drm": e.stopPropagation(); S.data.daily = await call("daily_remove", [k]); return draw();
    case "pkopen": S.picker = {bid: null, ticks: new Set(), show: new Set()}; return load();
    case "pkbg": if (e.target !== a) return; S.picker = null; return draw();   // a click outside the box
    case "pkclose": S.picker = null; return draw();
    case "pkpick": S.picker.bid = k; return load();
    case "pkshow": S.picker.show.add(k); return draw();
    case "pkscan": if (await call("run", "daily_scan", k || null, 0)) toast(k ? "Reading this banner in the game…" : "Reading the banners in the game…"); return poll();
    case "tscan": toast(await call("run", "team_scan") ? "Reading your teams…" : "Something is running already"); return poll();
    case "pkstop": await call("stop"); return poll();
    case "pkadd": { const n = S.picker.ticks.size; S.data.daily = await call("daily_add", [...S.picker.ticks]); S.picker = null; draw();
      return toast(n === 1 ? "Added 1 stage (ticked)" : `Added ${n} stages (ticked)`); }
    case "dtick": { const r = S.data.daily.rows.find(r => r.key === k); S.data.daily = await call("daily_tick", k, !r.on); return draw(); }
    case "dretreatpick": {
      const rowObj = S.data.daily.rows.find(r => r.key === k) || {};
      const cur = rowObj.retreat_items || [];
      const c = await call("retreat_choices") || {live: [], saved: []};
      if (!cur.length && !c.live.length && !c.saved.length)
        return toast("Open the Quest Details window or finish a quest to see its drops first.");
      const items = [
        ...(cur.length ? [`<div class="mh">Selected (click to remove)</div>`,
          ...cur.map(n => `<button data-act="dretreattog" data-k="${esc(k)}" data-v="${esc(n)}">✓ ${esc(n)} <small>remove</small></button>`),
          `<button class="red" data-act="dretreatclear" data-k="${esc(k)}" data-close>Clear all</button>`] : []),
        ...(c.live.filter(n => !cur.includes(n)).length ? [`<div class="mh">From open game screen</div>`,
          ...c.live.filter(n => !cur.includes(n)).map(n => `<button data-act="dretreattog" data-k="${esc(k)}" data-v="${esc(n)}">+ ${esc(n)}</button>`)] : []),
        ...(c.saved.filter(n => !cur.includes(n)).length ? [`<div class="mh">From script item goals</div>`,
          ...c.saved.filter(n => !cur.includes(n)).map(n => `<button data-act="dretreattog" data-k="${esc(k)}" data-v="${esc(n)}">+ ${esc(n)}</button>`)] : [])
      ];
      return popMenu(a, items.join(""), true);
    }
    case "dretreattog": {
      const rowObj = S.data.daily.rows.find(r => r.key === k) || {};
      const cur = rowObj.retreat_items || [], v = a.dataset.v;
      const next = cur.includes(v) ? cur.filter(x => x !== v) : [...cur, v];
      S.data.daily = await call("daily_retreat", k, next); draw();
      const btn = document.querySelector(`[data-act="dretreatpick"][data-k="${CSS.escape(k)}"]`);
      if (btn && next.length) btn.click();
      return;
    }
    case "dretreatclear": { S.data.daily = await call("daily_retreat", k, []); return draw(); }
    case "chretreatrm": {
      const i = +a.dataset.i, src = a.dataset.src, v = a.dataset.v;
      const st = src === "rec" ? recStep(i) : S.chst.steps[i];
      const next = (st.retreat_items || []).filter(x => x !== v);
      return src === "rec" ? recEdit("set", st.n, next, "retreat_items") : chEdit("set", i, next, "retreat_items");
    }
    case "chretreatpick": {
      const i = +a.dataset.i, src = a.dataset.src;
      const st = src === "rec" ? recStep(i) : S.chst.steps[i];
      const cur = st.retreat_items || [];
      const c = await call("retreat_choices") || {live: [], saved: []};
      if (!cur.length && !c.live.length && !c.saved.length)
        return toast("Open the Quest Details window or finish a quest to see its drops first.");
      const items = [
        ...(cur.length ? [`<div class="mh">Selected (click to remove)</div>`,
          ...cur.map(n => `<button data-act="chretreatrm" data-i="${i}" data-src="${src}" data-v="${esc(n)}" data-close>✓ ${esc(n)} <small>remove</small></button>`),
          `<button class="red" data-act="chretreatclear" data-i="${i}" data-src="${src}" data-close>Clear all</button>`] : []),
        ...(c.live.filter(n => !cur.includes(n)).length ? [`<div class="mh">From open game screen</div>`,
          ...c.live.filter(n => !cur.includes(n)).map(n => `<button data-act="chretreatadd" data-i="${i}" data-src="${src}" data-v="${esc(n)}" data-close>+ ${esc(n)}</button>`)] : []),
        ...(c.saved.filter(n => !cur.includes(n)).length ? [`<div class="mh">From script item goals</div>`,
          ...c.saved.filter(n => !cur.includes(n)).map(n => `<button data-act="chretreatadd" data-i="${i}" data-src="${src}" data-v="${esc(n)}" data-close>+ ${esc(n)}</button>`)] : [])
      ];
      return popMenu(a, items.join(""));
    }
    case "chretreatadd": {
      const i = +a.dataset.i, src = a.dataset.src, v = a.dataset.v;
      const st = src === "rec" ? recStep(i) : S.chst.steps[i];
      const next = [...new Set([...(st.retreat_items || []), v])];
      return src === "rec" ? recEdit("set", st.n, next, "retreat_items") : chEdit("set", i, next, "retreat_items");
    }
    case "chretreatclear": {
      const i = +a.dataset.i, src = a.dataset.src;
      const st = src === "rec" ? recStep(i) : S.chst.steps[i];
      return src === "rec" ? recEdit("set", st.n, [], "retreat_items") : chEdit("set", i, [], "retreat_items");
    }
    case "dopt": { const cur = a.querySelector(".tg").getAttribute("aria-checked") === "true"; S.data.daily = await call("daily_opt", k, !cur); return draw(); }
    case "shop": return load("shops", k);
    case "show": S.shopShow = k; return load("shops", d.key);
    case "item": S.data.shops = await call("shop_tick", d.key, k); return draw();
    case "shopgoal": { const r = await call("shop_goal", d.key); if (r && r.ok) toast(`Item goal on ${r.script}: ${r.name} ×${num(r.count)}`); return; }
    case "shopgoals": { const r = await call("shop_goal_all"); if (r && r.ok) toast(`${r.n} item goals set on ${r.script}`); return; }
    case "itemall": e.stopPropagation(); S.data.shops = await call("shop_tick_all", d.key, k); return draw();
    case "shophid": S.shopHid = !S.shopHid; return draw();
    case "shopdir": S.data.shops = await call("shop_sort", d.sort, !d.desc); return draw();
    case "shopmore": return popMenu(a, `<button data-act="shopren" data-close>Rename<small>its name on this page</small></button>` +
      `<button data-act="shophide" data-close>${d.shop.hidden ? "Show it again" : "Hide it"}<small>${d.shop.hidden ? "back in the list" : "to the bottom of the list"}</small></button>` +
      `<button data-act="shopdel" data-close class="red" ${busy() ? "disabled" : ""}>Delete…<small>take it off this page</small></button>`);
    case "shopren": { const n = await ask({title: "Rename shop", text: `Its name on this page (the game calls it ${d.shop.title}). Leave it blank for the game's name.`, input: d.shop.name, ok: "Rename"});
      if (n == null) return; S.data.shops = await call("shop_rename", d.key, n); return draw(); }
    case "shopfav": e.stopPropagation(); S.data.shops = await call("shop_fav", k, !d.shops.find(s => s.key === k).fav); return draw();
    case "shophide": S.data.shops = await call("shop_hide", d.key, !d.shop.hidden); return draw();
    case "shopdel": { if (!await ask({title: "Delete a shop", text: `Delete ${d.shop.name} from this page? Its ticks and amounts go too. Nothing changes in the game.\n\nScan shops adds it again if the game still has it. To keep it out of the way for good, use Hide it.`, ok: "Delete", danger: true})) return;
      const r = await call("shop_remove", d.key); if (!r) return; if (r.error) return toast(r.error); S.data.shops = r; draw(); return toast("Deleted"); }
    case "shopbuyon": { if (!d.buy_on && !await ask({title: "Let TACMonkey buy?", text: "With buying on, Buy ticked spends your coins in the game on the ticked items: as many of each as its Amount says (blank: all that's left), top of the shop first, until your coins run out.\n\nYou see the full list and the cost before each buy. The game can't undo a purchase.", ok: "Turn buying on", danger: true})) return;
      await call("set", "shop_buy", !d.buy_on); return load(); }
    case "shopbuy": return shopBuy(d);
  }
});
document.addEventListener("change", async e => {
  const el = e.target, k = el.dataset.in;
  if (!k) return;
  if (CHG[k]) return CHG[k](el);
  if (k === "qend") { S.data.today = await call("queue_end", el.value); return draw(); }
  if (k === "bteam") return boxDo("box_genesis_party", el.value);
  if (k === "bchway") return boxDo("box_way", el.dataset.k, el.value);
  if (k === "bsort") return boxDo("box_sort", el.value);
  if (k === "chwait") { const i = +el.dataset.i, v = el.value.trim().replace(",", "."); return el.dataset.src === "rec" ? recEdit("set", recStep(i).n, v || 0, "delay") : chEdit("set", i, v || 0, "delay"); }
  if (k === "sway") { S.data.scripts = await call("script_way", el.value); return draw(); }
  if (k === "shopsort") { S.data.shops = await call("shop_sort", el.value); return draw(); }
  if (k === "shopwant") { const d = S.data.shops, v = el.value.trim(); S.data.shops = await call("shop_want", d.key, el.dataset.k, v === "" ? null : Math.max(0, parseInt(v) || 0)); return draw(); }
  if (k === "pktick") { const t = S.picker.ticks; el.checked ? t.add(el.dataset.k) : t.delete(el.dataset.k); return draw(); }
  if (k === "dparty") { S.data.daily = await call("daily_party", el.dataset.k, el.value); return draw(); }
  if (k === "druns") { const v = el.value.trim(); S.data.daily = await call("daily_runs", el.dataset.k, v === "" ? null : Math.max(0, parseInt(v) || 0)); return draw(); }
  if (k === "runs") { const v = parseInt(el.value) || 0; S.data.scripts.runs = await call("set_runs", v); return draw(); }
  if (k === "goal") { const g = S.data.scripts.goals.find(g => String(g.id) === el.dataset.k); if (g) { S.data.scripts = await call("goal_count", g.id, parseInt(el.value) || 0); draw(); } return; }
  if (k === "key_pause" || k === "key_stop") { S.data.settings = await call("set", k, el.value); S.poll.keys = S.data.settings.keys; return draw(); }
  if (k === "retreat_most" || k === "archive_access") { await call("set", k, el.value.trim()); S.data.box = await call("box_view"); return draw(); }
  if (["leaf_per", "leaf_most", "leaf_floor", "picture_after", "threshold"].includes(k)) { S.data[S.page] = await call("set", k, el.value.trim()); return draw(); }
});
document.addEventListener("input", e => {
  if (e.target.id === "search") { S.search = e.target.value; draw(); }
  if (e.target.id === "shopsearch") { S.shopSearch = e.target.value; draw(); }
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { $("#drawer").classList.remove("open"); if (!$(".menu") && $(".ovl")) { if (S.picker) S.picker = null; else if (S.dly) S.dly = null; draw(); } $(".menu")?.remove(); }
  if (e.key === "Enter" && e.target.dataset && e.target.dataset.in) e.target.blur();
  if ((e.key === "Enter" || e.key === " ") && e.target.getAttribute && ["button", "checkbox"].includes(e.target.getAttribute("role")) && e.target.dataset.act) { e.preventDefault(); e.target.click(); }
});
async function stepBy(k, dir) {
  const d = S.data[S.page];
  if (k === "runs") { const v = Math.max(0, (d.runs || 0) + dir); d.runs = await call("set_runs", v); return draw(); }
  if (k === "threshold") { S.data[S.page] = await call("set", k, (d.threshold + dir * 0.01).toFixed(2)); return draw(); }
  if (k === "picture_after") { S.data[S.page] = await call("set", k, Math.max(1, d.picture_after + dir)); return draw(); }
  const cur = d[k] || 0, nv = cur + dir * (k === "leaf_floor" ? 10 : 1);
  S.data[S.page] = await call("set", k, nv > 0 ? nv : ""); draw();
}
/* a small menu under a button (keep: clicks inside don't close it, only [data-close] ones) */
function popMenu(btn, html, keep = false) {
  $(".menu")?.remove();
  const r = btn.getBoundingClientRect(), app = $("#app").getBoundingClientRect();
  const m = document.createElement("div");
  m.className = "menu" + (keep ? " keep" : ""); m.innerHTML = html;
  m.style.top = (r.bottom - app.top + 6) + "px";
  m.style.maxHeight = (app.bottom - r.bottom - 50) + "px"; m.style.overflow = "auto";
  $("#app").appendChild(m);
  if (m.scrollHeight > app.bottom - r.bottom - 50 && r.top - app.top > app.bottom - r.bottom) {   // no room below: open upward
    m.style.maxHeight = (r.top - app.top - 60) + "px"; m.style.top = (r.top - app.top - 6 - m.offsetHeight) + "px"; }
  m.style.left = Math.max(8, Math.min(r.left - app.left, app.width - m.offsetWidth - 8)) + "px";
  m.querySelector("button, input")?.focus();
}
function addMenu(btn) {
  const d = S.data.today, have = new Set(d.tasks.filter(t => t.on && !t.events).map(t => t.kind));
  const r = btn.getBoundingClientRect(), app = $("#app").getBoundingClientRect();
  const inq = new Set(d.tasks.filter(t => t.kind === "chore").map(t => t.chore));
  const items = Object.entries(d.kinds).filter(([k]) => k !== "script" && k !== "chore" && !have.has(k)).map(([k, v]) => `<button data-add="${k}">${esc(v)}</button>`)
    .concat(d.tasks.some(t => t.events && t.events.includes("genesis")) ? [] : ['<button data-add="box|genesis">Genesis Hard<small>on its own, apart from the box events</small></button>'],
      ['<button data-add="box|set">Box event set…<small>the events you pick, as a task of their own</small></button>'])
    .concat(d.scripts.map(s => `<button data-add="script|${esc(s)}">Script: ${esc(s)}</button>`))
    .concat(d.chores.filter(c => !inq.has(c.id)).map(c => `<button data-add="chore|${esc(c.id)}">Chore: ${esc(c.name)}</button>`))
    .concat([`<button data-act="chrec" ${busy() ? "disabled" : ""}>Record a chore…<small>do it once in the game; My Day repeats it</small></button>`,
      `<button data-act="chrec" data-k="here" ${busy() ? "disabled" : ""}>Record from where you are…<small>starts on the game's open screen, played with its ▶</small></button>`,
      `<button data-act="chimp">Import a chore file…<small>one a friend exported</small></button>`]);
  const m = document.createElement("div");
  m.className = "menu"; m.innerHTML = items.join("");
  m.style.left = (r.left - app.left) + "px"; m.style.bottom = (app.bottom - r.top + 6) + "px";
  m.style.maxHeight = "60%"; m.style.overflow = "auto";
  $("#app").appendChild(m);
}
$("#pause").onclick = async () => { await call("pause"); poll(); };
$("#stop").onclick = async () => { await call("stop"); poll(); };
$("#closelog").onclick = () => $("#drawer").classList.remove("open");
$("#logfolder").onclick = () => call("open_logs");
async function openLog() {
  const lines = await call("log_lines", 500) || [];
  $("#logtext").innerHTML = lines.map(l => `<span class="${l.tag || ""}">${esc(l.t)} ${esc(l.text)}</span>`).join("\n") || "Nothing yet this session.";
  $("#drawer").classList.add("open");
  const p = $("#logtext"); p.scrollTop = p.scrollHeight;
}
const atEnd = el => el.scrollHeight - el.scrollTop - el.clientHeight < 24;

/* ---------- poll ---------- */
const REDRAW = new Set(["start", "done", "task", "state", "goal", "shop", "box", "daily", "checked", "cz", "dev", "rec", "ask"]);
async function poll() {
  const p = await call("poll", S.seq);
  if (!p) return;
  const prev = S.poll.state, prevCh = S.poll.active_chore && S.poll.active_chore.cid;
  S.poll = p;
  S.seq = p.seq;
  if (p.offer) offerScript(p.offer);
  if (p.kind === "script" && p.job) S.lastRun = {job: p.job, runs: p.runs, elapsed: p.elapsed};
  let redraw = prev !== p.state || prevCh !== (p.active_chore && p.active_chore.cid);
  const box = $("#msgs");
  for (const ev of p.events) {
    if (REDRAW.has(ev.kind)) redraw = true;
    if (ev.kind === "log") {
      if (box) {   // newest on top; someone reading further down keeps their place
        box.querySelector(".empty")?.remove();
        const top = box.scrollTop;
        box.insertAdjacentHTML("afterbegin", `<div class="msg new ${ev.tag || ""}"><time>${hm(ev.t)}</time><span>${esc(bare(ev.text))}</span></div>`);
        if (top > 4) box.scrollTop = top + box.firstElementChild.offsetHeight;
      }
      if ($("#drawer").classList.contains("open")) {   // follows the end only when you're at the end
        const pre = $("#logtext"), end = atEnd(pre);
        pre.insertAdjacentHTML("beforeend", `\n<span class="${ev.tag || ""}">${hm(ev.t)} ${esc(ev.text)}</span>`);
        if (end) pre.scrollTop = pre.scrollHeight;
      }
    }
    if (ev.kind === "done") toast(ev.name + ": " + ev.reason);
  }
  if (redraw && !S.busyLoad) load();
  else {
    const el = $("#elapsed"); if (el) el.textContent = clock(S.page === "today" && p.task ? p.task.elapsed : p.elapsed);
    const tk = p.task && document.querySelector(`.row.run .tm .stack`);
    if (tk && tk.firstChild && tk.firstChild.nodeType === 3) tk.firstChild.textContent = clock(p.task.elapsed);
    const rn = $("#runs"); if (rn) rn.textContent = p.runs;
    const stime = $("#stime"), sph = $("#sph");
    if (p.kind === "script" && stime) { stime.textContent = clock(p.elapsed); sph.textContent = perHour(p); }
    const hl = $("#haul"); if (hl) hl.outerHTML = haul();
    paintTop();
  }
}

/* ---------- start ---------- */
(async function start() {
  if (!window.BRIDGE && !(window.pywebview && window.pywebview.api && window.pywebview.api.info))   // the app: wait for its API
    await new Promise(r => window.addEventListener("pywebviewready", r, {once: true}));
  S.info = await call("info") || {};
  const ok = k => (k === "customize" || k === "settings" || PAGES.some(([p]) => p === k)) && (k !== "dev" || S.info.dev);   // Customize reopens on the current script
  const was = k => { if (k === "leaves" || k === "buttons") S.setTab = k; return k in OLD_PAGES ? OLD_PAGES[k] : k; };
  S.page = ok(was(S.info.page)) ? was(S.info.page) : "today";
  const h = was(location.hash.slice(1));
  if (h && ok(h)) S.page = h;
  draw();
  await load();
  call("box_pics").then(p => { S.pics = p || {}; if (S.page === "box") draw(); });
  setInterval(poll, 400);
})();
