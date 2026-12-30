"use strict";
// The window: pages on a stack, drawn from the server's state. No page scrolls: long lists turn pages.
let S = null, stack = [{v: "tests"}], cache = {}, busy = 0, timer = 0;
const $ = q => document.querySelector(q);
const ar = () => document.documentElement.lang === "ar";
const t = (k, o) => { let s = (W[k] || [k, k])[ar() ? 0 : 1]; for (const n in o || {}) s = s.replace(`{${n}}`, o[n]); return s; };
// Arabic counts: 3-10 take the plural, the rest the singular (the only numbers met here are 0 and up)
const many = (k, n) => t(ar() && !(n % 100 >= 3 && n % 100 <= 10) ? k + "1" : k, {n});
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
// ---------- formulas ----------
// A formula with Latin digits or letters is read from the left also inside an Arabic sentence: the same patterns and cases as
// gd/formula.py. Only what is shown passes through here, never a value that is saved.
const FORMULA = {piece: /[⁻⁺][²³¹⁰⁴-⁹]+|(?:[(\[⟨\{](?=[^()\[\]⟨⟩\{\}]*[,،;]|[\[(])(?:[^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]|[(\[⟨\{][^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]*[)\]⟩\}])*[)\]⟩\}]|\|[^|\n\u0600-\u06ff←]*;[^|\n\u0600-\u06ff←]*\||[A-Za-z0-9½⅓⅔¼¾⅕-⅞√∛∜∫∑Σπσα∠~ℓ(\[|]|[²³¹⁰⁴-⁹₀-₉]+(?=[A-Za-z√])|[\-−+](?=[A-Za-z0-9(√]))(?:[(\[⟨\{](?=[^()\[\]⟨⟩\{\}]*[,،;]|[\[(])(?:[^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]|[(\[⟨\{][^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]*[)\]⟩\}])*[)\]⟩\}]|\|[^|\n\u0600-\u06ff←]*;[^|\n\u0600-\u06ff←]*\||[A-Za-z0-9√∛∜∫∑Σ∞πθλµμσαΩΔ∠∘≅∥→⇌~ℓ′`_)\]−+\-*×÷·=<>≤≥≠^°%\/ ²³¹⁰⁴-⁹⁻⁺ⁿ₀-₉₋ₓᵢᵣᴬ½⅓⅔¼¾⅕-⅞\u200e]+|[(\[|]|(?<=[0-9])[.,:](?=[0-9]))*/g, signs: /[\-−+*×÷=<>≤≥≠^√∛∜∫∑Σ∠∘≅∥→⇌′`_\/|⁺⁻ⁿ½⅓⅔¼¾⅕-⅞⟨\{]|°[CFK]|[(\[].*[,،;]/, lead: /^(?:[ =<>≤≥≠+×÷*·^\/→⇌]|[\-−]\s)+/, trail: /[ =<>≤≥≠+\-−*×÷·^\/→⇌]+$/, relation: /[=<>≤≥≠]/, letter: /(?:^|[^\u0621-\u064a])[\u0621-\u064a][²³¹⁰⁴-⁹]*$/, word: /[A-Za-z0-9½⅓⅔¼¾⅕-⅞²³¹⁰⁴-⁹]/,
  signed: /([=<>≤≥≠×÷*·(] ?)([\-−+](?:[0-9]*√[0-9]+|[0-9]+[½⅓⅔¼¾⅕-⅞]|[0-9]+[⁻⁺][²³¹⁰⁴-⁹]+|[0-9]+(?:[.,][0-9]+)?))(?![0-9]*[\u0621-\u064a])|([0-9]*√[0-9]+|[0-9]+[½⅓⅔¼¾⅕-⅞]|[0-9]+[⁻⁺][²³¹⁰⁴-⁹]+)/g};
// A run of numbers in an equation with Arabic letters is read from the right with it: taken out of س + 5 = 6, 5 = 6 would read as
// س + 6 = 5. After an equals sign, س = 12 − 5, the run is a whole of its own.
function rightToLeft(f, before, after) {
  if (/[A-Za-z]/.test(f)) return false;
  const relation = FORMULA.relation.test(f);
  return [before.slice(-1), after.slice(0, 1)].some(e => e && ("+-−×÷*·/^".includes(e) || relation && FORMULA.relation.test(e))) || relation && FORMULA.letter.test(before) && "+-−".includes(f[0]);
}
// inside such an equation a number keeps its own sign, root, fraction and power
function numbers(f, before) {
  const edge = /[=<>≤≥≠×÷*·(]$/.test(before) ? before.slice(-1) : "";
  return (edge + f).replace(FORMULA.signed, "$1\u2066$2$3\u2069").slice(edge.length);
}
function wrapFormula(run, before, after) {
  const open = []; let cut = -1;
  for (let i = 0; i < run.length && cut < 0; i++) { if ("([".includes(run[i])) open.push(i); else if (")]".includes(run[i]) && open.pop() == null) cut = i; }
  if (cut < 0 || open.length && open[0] < cut) cut = open.length ? open[0] : cut;      // a bracket whose partner is outside stays outside
  if (cut >= 0) return wrapFormula(run.slice(0, cut), before, run.slice(cut) + after) + run[cut] + wrapFormula(run.slice(cut + 1), before + run.slice(0, cut + 1), after);
  const f = run.replace(FORMULA.trail, "").replace(FORMULA.lead, ""), at = run.indexOf(f), end = at + f.length, left = (before + run.slice(0, at)).replace(/ +$/, "");
  if (!FORMULA.word.test(f) || !FORMULA.signs.test(f)) return run;
  return run.slice(0, at) + (rightToLeft(f, left, (run.slice(end) + after).replace(/^ +/, "")) ? numbers(f, left) : "\u2066" + f + "\u2069") + run.slice(end);
}
const isolate = t => t.replace(FORMULA.piece, (run, at) => {
  const before = t.slice(0, at), after = t.slice(at + run.length);
  // 10 + 2م stays as written: its last number belongs to the Arabic letter
  if (!/[A-Za-z]/.test(run) && /[0-9]$/.test(run) && /^[\u0621-\u064a]/.test(after)) return numbers(run, before.replace(/ +$/, ""));
  return "⁻⁺".includes(run[0]) ? "\u2066" + run + "\u2069" : wrapFormula(run, before, after);      // the power of an Arabic letter, س⁻¹
});
const hasArabic = t => /[\u0600-\u06ff]/.test(t);
const shown = t => String(t ?? "").split("\n").map(l => !l.trim() ? l : hasArabic(l) ? "\u200f" + isolate(l) : "\u2066" + l + "\u2069").join("\n");
const rich = t => esc(shown(t));
// a field holding a formula alone is written and read from the left
const dirOf = (t, rtl) => rtl && !(/[A-Za-z0-9]/.test(t || "") && !hasArabic(t)) ? "rtl" : "ltr";
// ---------- end of formulas ----------
const top_ = () => stack[stack.length - 1];
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const I = {
  back: "M15 5l-7 7 7 7", plus: "M12 5v14M5 12h14", tests: "M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5", classes: "M9 11a3.2 3.2 0 100-6.4A3.2 3.2 0 009 11zM3 19c0-3 2.700-5 6-5s6 2 6 5M16 5.200a3 3 0 010 5.600M18 14.500c1.900.8 3 2.400 3 4.500",
  phone: "M8 2.500h8a1.500 1.500 0 011.500 1.500v16a1.500 1.500 0 01-1.500 1.500H8A1.500 1.500 0 016.500 20V4A1.500 1.500 0 018 2.500zM11 18.500h2", gear: "M12 15.200a3.200 3.200 0 100-6.400 3.200 3.200 0 000 6.400zM12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M18.700 5.300l-2.100 2.100M7.400 16.600l-2.100 2.100",
  print: "M7 8V3h10v5M7 17H4v-8h16v8h-3M7 14h10v7H7z", chart: "M5 20V11M12 20V4M19 20v-6", table: "M4 5h16v14H4zM4 10h16M10 5v14", edit: "M4 20l1-4L16 5l3 3L8 19z", copy: "M9 9h11v11H9zM5 15H4V4h11v1", folder: "M3 6h6l2 2h10v11H3z",
  trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13", book: "M5 4h12a2 2 0 012 2v14H7a2 2 0 01-2-2zM5 18a2 2 0 012-2h12", archive: "M4 5h16v4H4zM6 9v11h12V9M10 13h4", pen: "M4 20c4-1 4-5 8-5M14 4l6 6-7 7-6-6z", key: "M14.500 13a4.500 4.500 0 10-4.300-3.200L4 16v4h4v-2h2v-2h1.500l1-1.300c.6.200 1.300.3 2 .3zM16 8h.01", file: "M7 3h7l4 4v14H7zM14 3v4h4",
  warn: "M12 4l9 16H3zM12 10v4M12 17h.01", spark: "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z", globe: "M12 3a9 9 0 100 18 9 9 0 000-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18", school: "M3 10l9-5 9 5-9 5zM7 12v5c3 2 7 2 10 0v-5", save: "M12 4v11M8 11l4 4 4-4M5 20h14", undo: "M8 5L4 9l4 4M4 9h10a5 5 0 010 10h-3", chat: "M21 12a8 8 0 0 1-8 8H4l2-3.2A8 8 0 1 1 21 12zM9 10h8M9 14h5", info: "M12 3a9 9 0 100 18 9 9 0 000-18zM12 11v5M12 8h.01", target: "M12 3a9 9 0 100 18 9 9 0 000-18zM12 8a4 4 0 100 8 4 4 0 000-8z", check: "M5 12l5 5 9-10", next: "M9 5l7 7-7 7", power: "M12 4v8M7 7a7 7 0 1010 0",
};
const icon = (n, c = "") => `<svg class="i ${c}" viewBox="0 0 24 24" aria-hidden="true"><path d="${I[n]}"/></svg>`;

// ---------- talking to the app ----------
async function api(cmd, body = {}) {
  let r;
  try { r = await fetch("/api/" + cmd, {method: "POST", headers: {"x-gd": SECRET, "Content-Type": "application/json"}, body: JSON.stringify(body)}); }
  catch { toast(t("offline"), true); throw new Error("offline"); }
  const d = await r.json();
  if (!r.ok) { toast(d.error || r.status, true); throw new Error(d.error); }
  return d;
}
const load = async () => { S = await api("state"); };
async function reload() { await load(); cache = {}; draw(); }
function toast(text, bad) { const e = $("#toast"); e.textContent = text; e.className = "on" + (bad ? " bad" : ""); clearTimeout(toast.t); toast.t = setTimeout(() => e.className = "", bad ? 6000 : 2500); }
function ask({title, sub = "", input, area, okText, danger, value = "", list}) {
  return new Promise(done => {
    const m = $("#modal");
    m.innerHTML = `<form><h2>${esc(title)}</h2>${sub ? `<p class="muted">${esc(sub)}</p>` : ""}${input ? `<input name="x" maxlength="80" value="${esc(value)}" autocomplete="off">` : ""}
      ${area ? `<textarea name="y" rows="9" placeholder="${esc(area)}"></textarea>` : ""}${list ? `<select name="x">${list}</select>` : ""}
      <div class="bar"><button type="button" class="b grow" data-no>${t("cancel")}</button><button class="b grow ${danger ? "d" : "p"}">${esc(okText || t("ok"))}</button></div></form>`;
    m.hidden = false;
    const f = m.firstChild, end = v => { m.hidden = true; m.innerHTML = ""; document.onkeydown = null; done(v); };
    (f.querySelector("input,textarea,select") || f.querySelector("button:last-child")).focus();
    f.onsubmit = e => { e.preventDefault(); end({x: f.x ? f.x.value.trim() : true, y: f.y ? f.y.value : ""}); };
    f.querySelector("[data-no]").onclick = () => end(null);
    document.onkeydown = e => { if (e.key === "Escape") end(null); };
  });
}

// ---------- the stack ----------
function go(v, p = {}) { stack.push({v, ...p}); draw(); }
async function back() {
  const p = top_();
  if (p.dirty && !(await ask({title: t("leave"), sub: t("leaveSub"), okText: t("discard"), danger: true}))) return;
  if (stack.length > 1) stack.pop();
  draw();
}
const ROOTS = ["tests", "classes", "phone", "settings"];
function draw() {
  const p = top_(), page = V[p.v](p), root = stack.length === 1;
  $("#head").innerHTML = (root ? `<img src="/static/logo.png" alt="">` : `<button class="ib flip" data-a="back" title="${t("back")}" aria-label="${t("back")}">${icon("back")}</button>`) +
    `<div class="t"><h1>${esc(root ? "Gradal Desktop" : page.title)}</h1><small>${esc(root ? page.title : page.sub || "")}</small></div>${page.side || ""}`;
  $("#nav").hidden = !root;
  $("#nav").innerHTML = ROOTS.map(r => `<button data-a="tab" data-x="${r}" class="${p.v === r ? "on" : ""}">${icon(r === "settings" ? "gear" : r)}${t(r)}</button>`).join("");
  const focus = document.activeElement, mark = focus && focus.dataset.m, at = mark && focus.selectionStart;
  $("#main").innerHTML = page.html;
  if (mark) { const e = document.querySelector(`[data-m="${CSS.escape(mark)}"]`); if (e) { e.focus(); try { e.setSelectionRange(at, at); } catch { /* a number field */ } } }
  if (page.after) page.after();
}
const seg = (key, now, items) => `<div class="seg" role="tablist">${items.map(([v, l]) => `<button role="tab" aria-selected="${v === now}" class="${v === now ? "on" : ""}" data-a="set" data-k="${key}" data-x="${v}">${l}</button>`).join("")}</div>`;
// how many rows of a height fit under what the page already uses
const fit = (row, used) => Math.max(1, Math.floor((innerHeight - 54 - (stack.length === 1 ? 56 : 0) - 24 - used + 6) / (row + 6)));
function pages(p, items, per, key = "pg") {
  const n = Math.max(1, Math.ceil(items.length / per)), at = Math.min(p[key] || 0, n - 1);
  return {items: items.slice(at * per, at * per + per), at, n, bar: n > 1 ? turner(key, at, n) : ""};
}
const turner = (key, at, n) => `<div class="pager"><button class="ib flip" data-a="turn" data-k="${key}" data-x="${at - 1}" ${at ? "" : "disabled"} aria-label="${t("back")}" style="height:30px">${icon("back")}</button><bdi dir="ltr">${at + 1} / ${n}</bdi><button class="ib flip" data-a="turn" data-k="${key}" data-x="${at + 1}" ${at < n - 1 ? "" : "disabled"} aria-label="${at + 2}" style="height:30px">${icon("next")}</button></div>`;
const empty = (i, a, b, button = "") => `<div class="empty">${icon(i)}<b>${esc(a)}</b><span>${esc(b)}</span>${button}</div>`;
const tile = (a, i, title, sub, x = "", off = false) => `<button class="tile" data-a="${a}" data-x="${esc(x)}" ${off ? "disabled" : ""}>${icon(i)}<span class="grow"><b>${esc(title)}</b><small>${esc(sub)}</small></span></button>`;
const field = (label, m, v, more = "") => `<label class="f"><span>${label}</span><input data-m="${m}" value="${esc(v)}" ${more}></label>`;
const sel = (label, m, v, options, more = "") => `<label class="f">${label ? `<span>${label}</span>` : ""}<select data-m="${m}" ${more}>${options.map(([k, l]) => `<option value="${esc(k)}" ${String(k) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
const pct = v => v == null ? "—" : `${v}%`;
const level = v => v < 60 ? "l" : v < 80 ? "m" : "";
const quizOf = id => S.quizzes.find(q => q.id === id);
const letter = (i, lang) => (lang === "ar" ? "أبجد" : "ABCD")[i];
const fromServer = (key, cmd, body) => { // a page's own data, asked for once and drawn when it arrives
  if (cache[key] === undefined) { cache[key] = null; api(cmd, body).then(d => { cache[key] = d; draw(); }).catch(() => { delete cache[key]; }); }
  return cache[key];
};
const waiting = `<div class="empty"><div class="spin"></div></div>`;
const when = iso => { const d = new Date(iso); return isNaN(d) ? "" : d.toLocaleString(ar() ? "ar-u-nu-latn-ca-gregory" : "en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}); };

// ---------- the pages ----------
const V = {
  tests(p) {
    if (S.job.running) return {title: t("tests"), html: working()};
    const find = (p.find || "").trim().toLowerCase(), year = p.year || "";
    if (!S.quizzes.length) return {title: t("tests"), html: empty("tests", t("emptyTests"), S.classes.length ? "" : t("emptyTestsSub"), S.classes.length ? `<button class="b p" data-a="new">${icon("plus")}${t("newTest")}</button>` : `<button class="b p" data-a="tab" data-x="classes">${icon("plus")}${t("addClass")}</button><button class="b" data-a="new">${t("newTest")}</button>`)};
    const folders = [...new Set([...S.settings.folders, ...S.quizzes.map(q => q.folder).filter(Boolean)])];
    const rows = S.quizzes.filter(q => q.year === year && (!p.folder || q.folder === (p.folder === "-" ? "" : p.folder)) && (!find || `${q.name} ${q.classes.join(" ")} ${q.code}`.toLowerCase().includes(find)));
    const extra = folders.length || S.years.length, g = pages(p, rows, fit(54, 47 + (extra ? 45 : 0) + 40));
    return {title: t("tests"), html: `<div class="bar"><input data-m="find" placeholder="${t("search")}" value="${esc(p.find || "")}" class="grow" aria-label="${t("search")}"><button class="b p" data-a="new">${icon("plus")}${t("newTest")}</button></div>
      ${extra ? `<div class="bar">${folders.length ? `<div class="grow">${sel("", "folder", p.folder || "", [["", t("all")], ["-", t("noFolder")], ...folders.map(f => [f, f])], `aria-label="${t("folders")}"`)}</div>${p.folder && p.folder !== "-" ? `<button class="ib" data-a="folderEdit" title="${t("edit")}" aria-label="${t("edit")}">${icon("edit")}</button>` : ""}` : ""}${S.years.length ? `<div class="grow">${sel("", "year", year, [["", t("thisYear")], ...S.years.map(y => [y, y])], `aria-label="${t("thisYear")}"`)}</div>` : ""}</div>` : ""}
      <div class="list">${g.items.map(q => `<button class="row" data-a="quiz" data-x="${q.id}"><span class="grow"><b>${esc(q.name)}</b><small>${esc([q.classes.join("، ").replace(/، /g, ar() ? "، " : ", "), q.date, many("questionsN", q.questions)].filter(Boolean).join(" · "))}</small>${q.papers && q.students ? `<div class="share"><i style="width:${Math.min(100, 100 * q.papers / q.students)}%"></i></div>` : ""}</span>
        ${q.draft ? `<span class="tag w">${t("draft")}</span>` : q.papers ? `<span class="tag">${q.students ? t("graded", {a: q.papers, b: Math.max(q.students, q.papers)}) : q.papers}</span>` : ""}</button>`).join("") || empty("tests", t("nothing"), "")}</div>${g.bar}`};
  },
  quiz(p) {
    const q = quizOf(p.id);
    if (!q) return {title: "", html: empty("tests", t("nothing"), "")};
    return {title: q.name, sub: [q.classes.join(ar() ? "، " : ", "), q.date, `${t("code")} ${q.code}`].filter(Boolean).join(" · "), html: `<div class="first">
      ${tile("go", "print", t("print"), t("printSub"), "print")}${tile("go", "chart", t("results"), t("resultsSub", {n: q.papers}), "results")}</div><div class="g2">
      ${tile("go", "table", t("reports"), t("reportsSub"), "reports", !q.classIds.length)}${tile("edit", "edit", t("editTest"), t("editSub"))}
      ${tile("copyQuiz", "copy", t("copy"), t("copySub"))}${tile("moveQuiz", "folder", t("move"), q.folder || t("noFolder"))}
      ${tile("openFolder", "file", t("openFolder"), t("openFolderSub"))}${tile("deleteQuiz", "trash", t("del"), "")}</div>
      ${q.unknown ? `<div class="panel warn">${t("unknownN", {n: q.unknown})}</div>` : ""}`};
  },
  newTest() {
    return {title: t("newTest"), html: `${tile("start", "spark", t("fromBook"), t("fromBookSub"), "book")}${tile("start", "archive", t("fromBank"), t("fromBankSub"), "bank")}
      ${tile("start", "pen", t("own"), t("ownSub"), "own")}${tile("start", "key", t("keyOnly"), t("keyOnlySub"), "key")}`};
  },
  write(p) {
    if (S.job.running) return {title: t("fromBook"), html: working()};
    if (!S.ai.some(a => a.linked)) return {title: t("fromBook"), html: empty("spark", t("needAI"), t("needAISub"), `<button class="b p" data-a="page" data-x="ai">${t("linkNow")}</button>`)};
    const m = p.m;
    return {title: t("fromBook"), html: `${basics(m)}
      <div class="bar" style="align-items:flex-end"><div class="grow">${sel(t("book"), "m.bookId", m.bookId, [["", S.books.length ? t("choose") : t("noBooks")], ...S.books.map(b => [b.id, `${b.name} (${many("pagesN", b.pages)})`])])}</div><button class="b" style="height:36px" data-a="addBook">${icon("plus")}PDF</button></div>
      <div class="g4">${field(t("pageFrom"), "m.pageFrom", m.pageFrom, 'type="number" min="1"')}${field(t("pageTo"), "m.pageTo", m.pageTo, 'type="number" min="1"')}${field(t("mcq"), "m.mcq", m.mcq, 'type="number" min="0" max="60"')}${field(t("tf"), "m.tf", m.tf, 'type="number" min="0" max="60"')}</div>
      <div class="muted">${t("pagesHint", {n: S.limits.pages})}</div>
      ${field(t("notes"), "m.notes", m.notes, `maxlength="300" placeholder="${t("notesEx")}"`)}
      <div class="grow"></div><button class="b p w" data-a="write">${icon("spark")}${t("write")}</button>`};
  },
  edit(p) {
    const m = p.m;
    if (!m) { const d = fromServer("quiz" + p.id, "quiz", {id: p.id}); if (!d) return {title: t("editTest"), html: waiting}; p.m = toEditor(d.quiz); return V.edit(p); }
    const written = !!m.questions, tabs = [["details", t("details")], written ? ["questions", `${t("questions")} ${m.questions.length}`] : ["key", t("key")], ...(written ? [] : [["sections", t("section")], ["skills", t("skills")]])];
    const tab = p.tab || "details", body = {details, questions: questionPage, key: keyPage, sections: rangePage, skills: rangePage}[tab](p, m, tab);
    return {title: m.id ? t("editTest") : t("newTest"), sub: m.name, html: `${seg("tab", tab, tabs)}${m.draft ? `<div class="warn">${t("draftHint")}</div>` : ""}${body}
      <div class="bar"><button class="b ${m.draft ? "" : "p"} grow" data-a="saveQuiz">${t("save")}</button>${m.draft ? `<button class="b p grow" data-a="saveQuiz" data-x="1">${icon("check")}${t("approve")}</button>` : ""}</div>`};
  },
  bank(p) {
    const d = fromServer("bank" + p.lang + (p.find || ""), "bank", {language: p.lang, find: p.find || ""}), g = d && pages(p, d.questions, fit(74, 47 + 47 + 40));
    return {title: t("fromBank"), html: `<div class="bar"><input data-m="find" data-lazy placeholder="${t("search")}" value="${esc(p.find || "")}" aria-label="${t("search")}">${p.fixed ? "" : `<div style="width:120px">${sel("", "lang", p.lang, [["ar", t("arabic")], ["en", t("english")]], `aria-label="${t("language")}"`)}</div>`}</div>
      ${!d ? waiting : `<div class="list">${g.items.map(q => { const on = p.picked.some(x => x.text === q.text); return `<button class="row" style="height:74px" data-a="pick" data-x="${esc(q.text)}" aria-pressed="${on}"><input type="checkbox" tabindex="-1" ${on ? "checked" : ""}><span class="grow"><b style="white-space:normal;max-height:42px;font-size:13px;line-height:21px" dir="auto">${rich(q.text)}</b><small>${rich([q.skill, q.subject, q.from].filter(Boolean).join(" · "))}</small></span></button>`; }).join("") || empty("archive", t("bankEmpty"), "")}</div>${g.bar}`}
      <button class="b p w" data-a="picked" ${p.picked.length ? "" : "disabled"}>${t("addN", {n: p.picked.length})}</button>`};
  },
  print(p) {
    const q = quizOf(p.id), kind = p.kind = p.kind || (q.selfGraded ? "graded" : "sheets"), cid = p.classId || "", at = p.pg || 0;
    const body = {quizId: p.id, kind, classId: cid, blanks: kind === "sheets" && !q.classIds.length ? 1 : 0, page: at};
    const d = fromServer("print" + JSON.stringify(body), "preview", body);
    const classes = S.classes.filter(c => q.classIds.includes(c.id));
    return {title: t("print"), sub: q.name, html: `${seg("kind", kind, [...(q.selfGraded ? [["graded", t("graded1")]] : []), ["sheets", t("sheets")], ...(q.written ? [["paper", t("paper")], ["model", t("model")]] : []), ["key", t("keySheet")]])}
      <div class="page">${d ? `<img src="data:image/png;base64,${d.image}" alt="">` : `<div class="spin"></div>`}</div>
      ${d && d.pages > 1 ? turner("pg", at, d.pages) : ""}
      ${kind === "sheets" ? `<div class="g2">${sel(t("forClasses"), "classId", cid, [["", t("allClasses")], ...classes.map(c => [c.id, `${c.name} (${c.students.length})`])])}${field(t("blanks"), "blanks", p.blanks ?? (q.classIds.length ? 0 : 1), 'type="number" min="0" max="100"')}</div>` : ""}
      <button class="b p w" data-a="openPrint">${icon("print")}${t("openPrint")}</button><div class="muted" style="text-align:center">${t({graded: "gradedSub", sheets: "sheetsSub"}[kind] || "openPrintSub")}</div>`};
  },
  results(p) {
    const q = quizOf(p.id), d = fromServer("res" + p.id + (p.classId || ""), "results", {quizId: p.id, classId: p.classId || ""}), tab = p.tab || "overview";
    if (!d) return {title: t("results"), sub: q.name, html: waiting};
    const classes = d.classes.length > 1 ? sel("", "classId", p.classId || "", [["", t("allClasses")], ...d.classes.map(c => [c.id, c.name])], `aria-label="${t("forClasses")}"`) : "";
    const inner = !d.papers.length && tab !== "papers" ? empty("chart", t("noPapers"), t("noPapersSub"), `<button class="b p" data-a="tab" data-x="phone">${icon("phone")}${t("linkPhone")}</button><button class="b" data-a="handPaper">${t("addPaper")}</button>`)
      : {overview, papers: paperList, questions: questionList, skills: skillList, groups: groupList}[tab](p, d, q, classes ? 45 : 0);
    return {title: t("results"), sub: q.name, side: `<button class="ib" data-a="go" data-x="reports" title="${t("reports")}" aria-label="${t("reports")}" ${q.classIds.length ? "" : "disabled"}>${icon("table")}</button>`,
      html: `${seg("tab", tab, [["overview", t("overview")], ["papers", t("papers")], ["questions", t("questions")], ["skills", t("skills")], ["groups", t("nextLesson")]])}${classes}${inner}`};
  },
  paper(p) {
    const d = p.data;
    if (!d) { api("scan", {id: p.scan, page: p.sheet || 0}).then(x => { p.data = x; p.answers = p.answers || [...x.scan.answers]; p.student = p.student ?? (x.scan.studentId || ""); if (!x.image) p.tab = "answers"; draw(); }); return {title: t("papers"), html: waiting}; }
    const tab = p.tab || "image", g = pages(p, d.key.map((k, i) => i), 24);
    const people = S.classes.flatMap(c => c.students.map(s => [s.id, `${s.number} · ${s.name} (${c.name})`]));
    if (p.student && !people.some(x => x[0] === p.student)) people.unshift([p.student, p.name || t("student")]);
    return {title: p.name || t("unknown"), sub: `${d.earned} / ${d.possible}`, side: `<button class="ib" data-a="deletePaper" title="${t("del")}" aria-label="${t("del")}">${icon("trash")}</button>`,
      html: `${seg("tab", tab, [["image", t("image")], ["answers", t("answers")]])}${sel(t("student"), "student", p.student, [["", t("unknown")], ...people])}
      ${tab === "image" ? (d.image ? `<div class="page ${p.big ? "big" : ""}" data-a="zoom" title="${t("zoom")}"><img src="data:image/png;base64,${d.image}" alt=""></div>${d.pages > 1 ? turner("sheet", p.sheet || 0, d.pages) : ""}` : `<div class="page muted">${t("noImage")}</div>`) : answerGrid(g, p.answers, d.key, d.language) + g.bar}
      <button class="b p w" data-a="savePaper" ${p.dirty ? "" : "disabled"}>${t("save")}</button>`};
  },
  hand(p) {
    const q = quizOf(p.id), d = fromServer("quiz" + p.id, "quiz", {id: p.id});
    if (!d) return {title: t("addPaper"), html: waiting};
    p.answers = p.answers || d.quiz.key.map(() => "");
    const g = pages(p, d.quiz.key.map((k, i) => i), 24), res = cache["res" + p.id], done = new Set((res ? res.papers : []).map(x => x.studentId));
    const people = S.classes.filter(c => q.classIds.includes(c.id)).flatMap(c => c.students.map(s => [s.id, `${s.number} · ${s.name} (${c.name})${done.has(s.id) ? " ✓" : ""}`]));
    return {title: t("addPaper"), sub: q.name, html: `${sel(t("student"), "student", p.student || "", [["", t("choose")], ...people])}${answerGrid(g, p.answers, null, q.language)}${g.bar}<button class="b p w" data-a="saveHand" ${p.student ? "" : "disabled"}>${t("save")}</button>`};
  },
  group(p) {
    const g = p.group, d = fromServer("les" + p.id + (p.classId || "") + g.id, "lesson", {quizId: p.id, classId: p.classId || "", groupId: g.id});
    const l = d && d.lesson, names = g.students.map(s => s.name), at = pages(p, names, 8);
    return {title: g.skill, sub: g.classWide ? t("wholeClass") : t("followUp"), html: `${g.mistake ? `<div class="panel"><span class="lab">${t("mistake")}</span>${rich(g.mistake)}</div>` : ""}
      <div class="panel"><span class="lab">${many("studentsN", names.length)}</span><div class="g2" style="gap:3px 10px">${at.items.map(n => `<div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(n)}</div>`).join("")}</div>${at.bar}</div>
      ${!d ? waiting : l ? `<div class="panel grow sel" style="overflow:hidden"><span class="lab">${t("activity")}</span><div dir="auto" style="white-space:pre-line;max-height:126px;overflow:hidden">${rich(l.activity)}</div><span class="lab" style="margin-top:8px">${t("exercises")}</span>${l.exercises.map(e => `<div dir="auto" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">• ${rich(e.text)}</div>`).join("")}<div class="muted" style="margin-top:8px">${t("followQuiz", {n: l.quiz.length})}</div></div>
        <div class="g2"><button class="b p" data-a="printLesson" data-x="lesson">${icon("print")}${t("printLesson")}</button><button class="b" data-a="printLesson" data-x="lesson-teacher">${t("printTeacher")}</button></div><button class="b w s" data-a="makeLesson">${icon("undo")}${t("remake")}</button>`
      : `<div class="grow"></div><div class="muted">${t("lessonHint")}</div><button class="b p w" data-a="makeLesson">${icon("spark")}${t("makeLesson")}</button>`}`};
  },
  reports(p) {
    const q = quizOf(p.id), classes = S.classes.filter(c => q.classIds.includes(c.id));
    return {title: t("reports"), sub: q.name, html: `${classes.length > 1 ? sel(t("forClasses"), "classId", p.classId || "", [["", t("allClasses")], ...classes.map(c => [c.id, c.name])]) : ""}
      ${[["total", "rTotal"], ["sections", "rSections"], ["questions", "rQuestions"]].map(([k, w]) => `<div class="panel"><div class="bar"><span class="grow"><b>${t(w)}</b><small class="muted" style="display:block">${t(w + "Sub")}</small></span><button class="b s" data-a="report" data-x="report-${k}-pdf">PDF</button><button class="b s" data-a="report" data-x="report-${k}-xlsx">Excel</button></div></div>`).join("")}
      <div class="panel"><div class="bar"><span class="grow"><b>${t("rCorrected")}</b><small class="muted" style="display:block">${t("rCorrectedSub")}</small></span><button class="b s" data-a="report" data-x="corrected" ${q.papers ? "" : "disabled"}>PDF</button></div></div>
      <div class="muted">${t("openPrintSub")}</div>`};
  },
  classes(p) {
    const add = `<div class="g3"><button class="b s" style="height:38px" data-a="rosterFile">${icon("file")}${t("fromFile")}</button><button class="b s" style="height:38px" data-a="rosterPaste">${icon("copy")}${t("paste")}</button><button class="b s" style="height:38px" data-a="newClass">${icon("plus")}${t("addClass")}</button></div>`;
    if (!S.classes.length) return {title: t("classes"), html: empty("classes", t("emptyClasses"), t("emptyClassesSub")) + add};
    const g = pages(p, S.classes, fit(54, 47 + 47 + 40));
    return {title: t("classes"), html: `${add}<div class="list">${g.items.map(c => `<button class="row" data-a="class" data-x="${c.id}"><span class="grow"><b>${esc(c.name)}</b><small>${many("studentsN", c.students.length)}</small></span>${icon("next", "flip")}</button>`).join("")}</div>${g.bar}
      <button class="b w s" data-a="closeYear">${icon("archive")}${t("closeYear")}</button>`};
  },
  class(p) {
    const c = S.classes.find(x => x.id === p.id);
    if (!c) return {title: "", html: ""};
    const g = pages(p, c.students, fit(40, 47 + 47 + 40));
    return {title: c.name, sub: many("studentsN", c.students.length), side: `<button class="ib" data-a="renameClass" title="${t("edit")}" aria-label="${t("edit")}">${icon("edit")}</button><button class="ib" data-a="closeClass" title="${t("archive")}" aria-label="${t("archive")}">${icon("archive")}</button>`,
      html: `<button class="b w" data-a="page" data-x="priority">${icon("target")}${t("priority")}</button><div class="list">${g.items.map(s => `<div class="row s"><span class="n muted">${s.number}</span><b class="grow">${esc(s.name)}</b><button data-a="editStudent" data-x="${s.id}" aria-label="${t("edit")}">${icon("edit")}</button><button data-a="removeStudent" data-x="${s.id}" aria-label="${t("remove")}">${icon("trash")}</button></div>`).join("")}</div>${g.bar}
      <button class="b p w" data-a="addStudent">${icon("plus")}${t("addStudent")}</button>`};
  },
  priority(p) {
    const d = fromServer("pri" + p.id, "priority", {classId: p.id}), c = S.classes.find(x => x.id === p.id);
    if (!d) return {title: t("priority"), html: waiting};
    const g = pages(p, d.ranked, fit(74, 40 + 34));
    return {title: t("priority"), sub: c.name, html: d.ranked.length ? `<div class="list">${g.items.map(r => `<div class="row" style="height:74px"><span class="grow"><b>${esc(r.name)}</b>${r.reasons.slice(0, 2).map(x => `<small>${esc(x)}</small>`).join("")}</span><span class="tag ${r.average < 60 ? "d" : "w"}">${pct(r.average)}</span></div>`).join("")}</div>${g.bar}<div class="muted">${t("steadyN", {n: d.steady.length})} · ${t("unrankedN", {n: d.unranked.length})}</div>`
      : empty("target", t("steadyN", {n: d.steady.length}), t("priorityNone"))};
  },
  phone(p) {
    const f = S.phone;
    if (f.code) return {title: t("phone"), html: `<div style="text-align:center;font-weight:700">${t("scanCode")}</div><div style="display:grid;place-items:center"><div class="qr" role="img" aria-label="QR">${f.qr}</div></div>
      <div class="panel" style="text-align:center"><span class="lab">${t("orType")}</span><div class="code">${esc(f.code)}</div></div>
      <div class="muted" style="text-align:center">${t("codeLife")} ${document.documentElement.dataset.os === "win" ? t("firewall") : ""}</div><button class="b w" data-a="cancelLink">${t("cancel")}</button>`};
    const g = pages(p, f.devices, 2);
    return {title: t("phone"), html: `<div class="panel" style="text-align:center;display:grid;gap:9px;justify-items:center">${icon("phone")}<b>${t("phoneTitle")}</b><span class="muted">${t("phoneSub")}</span>
      <div class="bar"><button class="b p" data-a="showLink">${icon("plus")}${t("linkPhone")}</button><button class="b" data-a="url" data-x="${S.repo}/releases/latest">${t("getScan")}</button></div></div>
      ${f.error ? `<div class="panel warn">${t("portBusy")}</div>` : ""}
      <div class="list">${g.items.map(d => `<div class="row">${icon("phone")}<span class="grow"><b>${esc(d.name)}</b><small>${d.lastSync ? t("lastSync", {t: when(d.lastSync)}) : t("never")}</small></span><button class="b s d" data-a="unlink" data-x="${esc(d.id)}">${t("unlink")}</button></div>`).join("")}</div>${g.bar}
      ${autostartRow()}`};
  },
  settings() {
    const n = S.ai.filter(a => a.linked).length;
    return {title: t("settings"), html: `<div class="g2">${tile("page", "spark", t("ai"), n ? t("aiOn", {n}) : t("aiOff"), "ai")}${tile("page", "school", t("header"), t("headerSub"), "header")}
      ${tile("page", "book", t("books"), t("booksSub"), "books")}${tile("documents", "folder", t("documents"), t("documentsSub"))}
      ${tile("backup", "save", t("backup"), t("backupSub"))}${tile("restore", "undo", t("restore"), "")}</div>
      <div class="bar"><span class="grow">${t("appLanguage")}</span><div style="width:190px">${seg("!language", S.settings.language, [["ar", "العربية"], ["en", "English"]])}</div></div>
      <div class="bar"><span class="grow">${t("share")}<small class="muted" style="display:block;font-size:11.5px">${t("shareSub")}</small></span><div style="width:190px">${seg("!classShare", S.settings.classShare, S.classShares.map(x => [x, x + "%"]))}</div></div>
      ${autostartRow()}<button class="row s" data-a="support">${icon("chat")}<b class="grow">${t("support")}</b><small>${t("supportSub")}</small></button><button class="row s" data-a="page" data-x="about">${icon("info")}<b class="grow">${t("about")}</b><small>${t("version", {v: S.version})}</small></button>`};
  },
  ai(p) {
    const g = pages(p, S.ai, 3);
    return {title: t("ai"), html: `<div class="muted">${t("aiHint")}</div><div class="list" style="gap:9px">${g.items.map(a => `<div class="panel" style="display:grid;gap:8px"><div class="bar"><b class="grow">${esc(a.name)}</b>${a.linked ? `<span class="tag">${esc(a.model || t("ok"))}</span>` : a.free ? `<span class="tag m">${t("free")}</span>` : ""}</div>
      <div class="${a.error ? "warn" : "muted"}">${esc(a.error || a.note)}</div>
      ${a.linked ? `<button class="b s d" data-a="aiUnlink" data-x="${a.id}">${t("unlink")}</button>` : `<div class="bar"><input type="password" id="key-${a.id}" placeholder="${t("pasteKey")}" autocomplete="off" aria-label="${esc(a.name)}"><button class="b s p" data-a="aiLink" data-x="${a.id}" style="height:36px">${t("link")}</button><button class="b s" data-a="url" data-x="${esc(a.keyUrl)}" style="height:36px">${t("getKey")}</button></div>`}</div>`).join("")}</div>${g.bar}`};
  },
  header(p) {
    const s = p.m = p.m || JSON.parse(JSON.stringify(S.settings));
    return {title: t("header"), html: `<div class="g2">${field(t("schoolName"), "m.schoolName", s.schoolName, 'maxlength="60"')}${field(t("teacher"), "m.teacher", s.teacher, 'maxlength="60"')}</div>
      ${s.schoolLines.map((l, i) => field(t("line", {n: i + 1}), `m.schoolLines.${i}`, l, 'maxlength="60"')).join("")}
      <label class="row s"><span class="grow">${t("ministryLogo")}</span><input type="checkbox" data-m="m.ministryLogo" ${s.ministryLogo ? "checked" : ""}></label>
      <div class="row"><span class="grow"><b>${t("logo")}</b></span>${S.settings.logo ? `<img src="${esc(S.settings.logo)}" alt="" style="max-height:40px;max-width:110px;background:#fff;border-radius:6px;padding:3px"><button class="b s d" data-a="logo" data-x="remove">${t("del")}</button>` : `<button class="b s" data-a="logo">${t("pickImage")}</button>`}</div>
      <div class="grow"></div><button class="b p w" data-a="saveHeader">${t("save")}</button>`};
  },
  books(p) {
    const g = pages(p, S.books, fit(54, 47 + 40));
    return {title: t("books"), html: `${S.books.length ? `<div class="list">${g.items.map(b => `<div class="row">${icon("book")}<span class="grow"><b>${esc(b.name)}</b><small>${many("pagesN", b.pages)}</small></span><button data-a="removeBook" data-x="${b.id}" aria-label="${t("del")}">${icon("trash")}</button></div>`).join("")}</div>${g.bar}` : empty("book", t("noBooks"), "")}<button class="b p w" data-a="addBook">${icon("plus")}${t("addBook")}</button>`};
  },
  about() {
    return {title: t("about"), html: `<div style="text-align:center;display:grid;gap:8px;justify-items:center;padding-top:10px"><img src="/static/logo.png" alt="" style="width:84px;border-radius:20px"><b style="font-size:19px">Gradal Desktop</b><span class="muted">${t("version", {v: S.version})}</span><span style="padding:0 12px">${t("aboutText")}</span></div>
      ${tile("url", "phone", t("fullApp"), t("fullAppSub"), S.fullApp)}${tile("url", "globe", t("source"), t("license"), S.repo)}
      <div class="grow"></div><div class="muted" style="text-align:center">Copyright © 2026 IbnKabed</div>`};
  },
};

// ---------- parts of pages ----------
const autostartRow = () => `<label class="row">${icon("power")}<span class="grow"><b>${t("autostart")}</b><small>${t("autostartSub")}</small></span><input type="checkbox" data-a="autostart" ${S.settings.autostart ? "checked" : ""}></label>`;
const working = () => `<div class="empty"><div class="spin"></div><b>${t("writing")}</b><span>${esc(S.job.text)}</span><span class="muted">${t("writingSub")}</span><button class="b" data-a="stopWriting">${t("stop")}</button></div>`;
const basics = m => `<div class="g2">${field(t("name"), "m.name", m.name, `maxlength="80" placeholder="${t("nameEx")}"`)}${sel(t("language"), "m.language", m.language, [["ar", t("arabic")], ["en", t("english")]], 'data-r="1"')}</div>
  <div class="g2">${field(t("subject"), "m.subject", m.subject, 'maxlength="60"')}${field(t("grade"), "m.grade", m.grade, 'maxlength="60"')}</div>
  <div><span class="lab">${t("forClasses")}</span><div class="chips">${S.classes.slice(0, 14).map(c => `<button class="chip ${m.classIds.includes(c.id) ? "on" : ""}" aria-pressed="${m.classIds.includes(c.id)}" data-a="toggleClass" data-x="${c.id}">${esc(c.name)}</button>`).join("") || `<span class="muted">${t("emptyClasses")}</span>`}</div></div>`;
function details(p, m) {
  const folders = [...new Set([...S.settings.folders, ...S.quizzes.map(q => q.folder).filter(Boolean)])];
  return `${basics(m)}<div class="g2">${field(t("date"), "m.date", m.date, 'type="date"')}${sel(t("folders"), "m.folder", m.folder, [["", t("noFolder")], ...folders.map(f => [f, f])])}</div>
    <div class="g2">${m.questions ? "" : field(t("qCount"), "m.questionCount", m.questionCount, `type="number" min="${S.limits.min}" max="${S.limits.max}"`)}<label class="f"><span>${t("allPoints")}</span><div class="bar"><input id="allp" type="number" min="0" max="100" step="0.25" value="${m.points[0] ?? 1}"><button class="b s" style="height:36px" data-a="allPoints">${t("apply")}</button></div></label></div><div class="grow"></div>`;
}
function questionPage(p, m) {
  const add = `<div class="bar"><button class="b s grow" data-a="addQ" data-x="mcq">${icon("plus")}${t("addMcq")}</button><button class="b s grow" data-a="addQ" data-x="tf">${icon("plus")}${t("addTf")}</button><button class="b s grow" data-a="addBank">${icon("archive")}${t("addBank")}</button></div>`;
  if (!m.questions.length) return empty("pen", t("noQuestions"), t("noQuestionsSub")) + add;
  const i = p.pg = Math.min(p.pg || 0, m.questions.length - 1), q = m.questions[i], k = `m.questions.${i}`, dir = m.language === "ar" ? "rtl" : "ltr";
  return `<div class="bar"><b class="grow">${t("question")} ${i + 1} <span class="tag m">${t(q.kind)}</span></b>${m.bookId ? `<button class="b s" data-a="another">${icon("spark")}${t("another")}</button>` : ""}<button class="ib" data-a="dropQ" aria-label="${t("del")}" title="${t("del")}">${icon("trash")}</button></div>
    <textarea data-m="${k}.text" rows="3" data-dir="${dir}" dir="${dirOf(q.text, dir === "rtl")}" maxlength="600" placeholder="${t("qText")}" aria-label="${t("qText")}">${esc(q.text)}</textarea>
    ${q.kind === "tf" ? `<div class="g2">${[0, 1].map(j => `<button class="b ${q.answer === j ? "p" : ""}" data-a="right" data-x="${j}">${t(j ? "falsity" : "truth")}</button>`).join("")}</div>`
      : q.options.map((o, j) => `<div class="opt" dir="${dir}"><button class="bub ${q.answer === j ? "on" : ""}" data-a="right" data-x="${j}" aria-pressed="${q.answer === j}">${letter(j, m.language)}</button><input data-m="${k}.options.${j}" data-dir="${dir}" dir="${dirOf(o, dir === "rtl")}" value="${esc(o)}" maxlength="200" aria-label="${t("option")} ${letter(j, m.language)}"></div>`).join("")}
    <div style="display:grid;grid-template-columns:1fr 90px;gap:9px">${field(t("skill"), `${k}.skill`, q.skill || "", `maxlength="60" dir="${dir}"`)}${field(t("points"), `m.points.${i}`, m.points[i] ?? 1, 'type="number" min="0" max="100" step="0.25"')}</div>
    <div class="grow"></div>${turner("pg", i, m.questions.length)}${add}`;
}
function keyPage(p, m) {
  m.questionCount = Math.min(S.limits.max, Math.max(S.limits.min, m.questionCount || S.limits.min));
  const g = pages(p, Array.from({length: m.questionCount}, (_, i) => i), 20);
  return `<div class="muted">${t("keyHint")}</div>${answerGrid(g, m.key, null, m.language, "key")}${g.bar}`;
}
function rangePage(p, m, tab) {
  const list = m[tab], g = pages(p, [...list.map((x, i) => i), -1], 6);
  return `<div class="muted">${t(tab === "skills" ? "skillsHint" : "partsHint")}</div><div class="list">${g.items.map(i => i < 0 ? `<button class="b s" data-a="addRange">${icon("plus")}${t("add")}</button>` : `<div style="display:grid;grid-template-columns:1fr 64px 64px 32px;gap:7px;align-items:end">${field(t("partName"), `m.${tab}.${i}.name`, list[i].name, 'maxlength="60"')}${field(t("from"), `m.${tab}.${i}.from`, list[i].from, 'type="number" min="1"')}${field(t("to"), `m.${tab}.${i}.to`, list[i].to, 'type="number" min="1"')}<button data-a="dropRange" data-x="${i}" aria-label="${t("del")}" style="height:36px">${icon("trash")}</button></div>`).join("")}</div>${g.bar}`;
}
function answerGrid(g, answers, key, lang, mode = "") {
  return `<div class="keys" dir="${lang === "ar" ? "rtl" : "ltr"}">${g.items.map(i => `<div><span class="q">${i + 1}</span>${[0, 1, 2, 3].map(j => { const l = "ABCD"[j], on = (answers[i] || "").includes(l), good = key && (key[i] || "").includes(l), bad = on && key && key[i] && !good; return `<button class="bub ${on ? (bad ? "bad" : "on") : ""} ${good ? "key" : ""}" data-a="bubble" data-x="${i}" data-l="${l}" data-k="${mode}" aria-pressed="${on}" aria-label="${i + 1} ${letter(j, lang)}">${letter(j, lang)}</button>`; }).join("")}</div>`).join("")}</div>`;
}
function overview(p, d) {
  const s = d.stats, most = Math.max(1, ...s.bars);
  return `<div class="g4">${[["mean", s.mean], ["high", s.high], ["low", s.low], ["passed", s.passed]].map(([k, v]) => `<div class="stat"><b>${pct(v)}</b><small>${t(k)}</small></div>`).join("")}</div>
    <div class="panel"><span class="lab">${t("spread")}</span><div class="bars">${s.bars.map((n, i) => `<div>${n || ""}<i style="height:${n ? 8 + 72 * n / most : 0}%;${i < 6 ? "background:var(--danger)" : i < 8 ? "background:var(--warn)" : ""}"></i>${i * 10}</div>`).join("")}</div></div>
    ${d.missing.length ? `<div class="panel"><span class="lab">${t("missingN", {n: d.missing.length})}</span><div style="max-height:63px;overflow:hidden">${esc(d.missing.slice(0, 12).map(x => x.name).join(ar() ? "، " : ", "))}${d.missing.length > 12 ? "…" : ""}</div></div>` : ""}`;
}
function paperList(p, d, q, used) {
  const g = pages(p, d.papers, fit(54, 45 + used + 47 + 40));
  return `<div class="list">${g.items.map(r => `<button class="row" data-a="paper" data-x="${r.id}"><span class="n muted">${esc(r.number || "—")}</span><span class="grow"><b ${r.name ? "" : 'style="color:var(--warn)"'}>${esc(r.name || t("unknown"))}</b><small>${esc([r.className, `${r.earned} / ${r.possible}`].filter(Boolean).join(" · "))}</small></span><span class="tag ${r.percent < 60 ? "d" : r.percent < 80 ? "w" : ""}">${pct(r.percent)}</span></button>`).join("") || empty("chart", t("noPapers"), t("noPapersSub"))}</div>${g.bar}<button class="b w" data-a="handPaper">${icon("plus")}${t("addPaper")}</button>`;
}
function questionList(p, d, q, used) {
  const g = pages(p, [...d.questions].sort((a, b) => a.right - b.right || a.question - b.question), fit(54, 45 + used + 60));
  return `<div class="muted">${t("weakQ")}</div><div class="list">${g.items.map(r => `<div class="row"><b style="width:26px" class="n">${r.question}</b><div class="grow"><div class="bar"><div class="meter"><i class="${level(r.right)}" style="width:${r.right}%"></i></div><span class="n" style="width:42px;text-align:end">${pct(r.right)}</span></div>
    <small dir="${q.language === "ar" ? "rtl" : "ltr"}">${[0, 1, 2, 3].map(j => { const l = "ABCD"[j], on = r.key.includes(l); return `<span style="margin-inline-end:9px;${on ? "color:var(--ok);font-weight:700" : ""}">${letter(j, q.language)} ${r.counts[l]}</span>`; }).join("")}${r.counts.blank ? `${t("blank")} ${r.counts.blank} ` : ""}${r.counts.multi ? `${t("multi")} ${r.counts.multi}` : ""}</small></div></div>`).join("")}</div>${g.bar}`;
}
function skillList(p, d, q, used) {
  if (!d.hasSkills) return empty("target", t("noSkills"), "");
  const g = pages(p, d.skills, fit(74, 45 + used + 40));
  return `<div class="list">${g.items.map(r => `<div class="row" style="height:74px"><div class="grow"><b>${rich(r.skill)}</b><div class="bar" style="margin:3px 0"><div class="meter"><i class="${level(r.percent)}" style="width:${r.percent}%"></i></div><span class="n">${pct(r.percent)}</span></div><small>${t("below60", {n: r.below.length})}${r.below.length ? ": " + esc(r.below.map(x => x.name).join(ar() ? "، " : ", ")) : ""}${r.early ? " · " + t("early") : ""}</small></div></div>`).join("")}</div>${g.bar}`;
}
function groupList(p, d, q, used) {
  if (!d.hasSkills) return empty("target", t("noSkills"), "");
  const g = pages(p, d.groups, fit(64, 45 + used + 40));
  return d.groups.length ? `<div class="list">${g.items.map(r => `<button class="row" style="height:64px" data-a="group" data-x="${esc(r.id)}"><span class="grow"><b>${rich(r.skill)}</b><small>${r.mistake ? rich(r.mistake) : esc(many("studentsN", r.students.length))}</small></span>${r.ready ? icon("check") : ""}<span class="tag ${r.classWide ? "w" : "m"}">${r.classWide ? t("wholeClass") : many("studentsN", r.students.length)}</span></button>`).join("")}</div>${g.bar}` : empty("check", t("noGroups"), "");
}

// ---------- the test being edited ----------
const blank = extra => { const last = S.quizzes.find(q => !q.year); return {name: "", language: S.settings.language, classIds: S.classes.length === 1 ? [S.classes[0].id] : [], subject: "", grade: "", date: today(), folder: "", key: [], points: [], sections: [], skills: [], questionCount: 20, ...(last ? {language: last.language} : {}), ...extra}; };
const toEditor = q => ({id: q.id, draft: q.draft, name: q.name, language: q.language, classIds: q.classIds, subject: q.header.subject, grade: q.header.grade, date: q.date, folder: q.folder || "", key: q.key, points: q.points, sections: q.sections, skills: q.skills,
  questionCount: q.questionCount, questions: q.paper ? q.paper.questions : null, bookId: q.paper && q.paper.bookId && S.books.some(b => b.id === q.paper.bookId) ? q.paper.bookId : ""});
const newQuestion = kind => ({kind, text: "", options: kind === "tf" ? ["", ""] : ["", "", "", ""], answer: 0, skill: "", reasons: []});
function sortedQuestions(m) { // choice questions come first on the paper; each keeps its points
  const all = m.questions.map((q, i) => ({q, p: m.points[i] ?? 1})), out = [...all.filter(x => x.q.kind === "mcq"), ...all.filter(x => x.q.kind === "tf")];
  return {questions: out.map(x => x.q), points: out.map(x => x.p)};
}

// ---------- what buttons do ----------
const A = {
  back, tab: d => { stack = [{v: d.x}]; reload(); },
  set: async d => { const p = top_(); if (d.k[0] === "!") { await api("settings", {[d.k.slice(1)]: d.x}); await load(); if (d.k === "!language") { document.documentElement.lang = d.x; document.documentElement.dir = d.x === "ar" ? "rtl" : "ltr"; } return draw(); } p[d.k] = d.x; p.pg = 0; draw(); },
  turn: d => { const p = top_(); p[d.k] = +d.x; if (d.k === "sheet") p.data = null; draw(); },
  new: () => go("newTest"), quiz: d => quizOf(d.x).draft ? go("edit", {id: d.x, tab: "questions"}) : go("quiz", {id: d.x}), go: d => go(d.x, {id: top_().id}), page: d => go(d.x, {id: top_().id}), edit: () => go("edit", {id: top_().id}),
  start: d => { stack.pop();
    if (d.x === "book") go("write", {m: blank({bookId: S.books.length === 1 ? S.books[0].id : "", pageFrom: 1, pageTo: 5, mcq: 15, tf: 5, notes: ""})});
    else if (d.x === "bank") go("bank", {lang: S.settings.language, picked: []});
    else go("edit", {m: blank(d.x === "own" ? {questions: []} : {}), dirty: true}); },
  toggleClass: d => { const p = top_(), l = p.m.classIds, i = l.indexOf(d.x); i < 0 ? l.push(d.x) : l.splice(i, 1); p.dirty = p.v === "edit"; draw(); },
  addBook: async () => { const p = top_(), r = await api("book_add"); await load(); if (r.added.length && p.m) p.m.bookId = r.added[0]; draw(); },
  removeBook: async d => { if (await ask({title: t("removeBook"), okText: t("del"), danger: true})) { await api("book_remove", {id: d.x}); await reload(); } },
  write: async () => { await api("write", {...top_().m}); stack = [{v: "tests"}]; await reload(); watch(); },
  stopWriting: () => api("write_stop"),
  addQ: d => { const p = top_(); p.m.questions.push(newQuestion(d.x)); p.pg = p.m.questions.length - 1; p.dirty = true; draw(); },
  dropQ: () => { const p = top_(); p.m.questions.splice(p.pg, 1); p.m.points.splice(p.pg, 1); p.dirty = true; draw(); },
  right: d => { const p = top_(); p.m.questions[p.pg].answer = +d.x; p.dirty = true; draw(); },
  another: async () => { const p = top_(), q = p.m.questions[p.pg], r = await api("question_new", {quizId: p.m.id, kind: q.kind, questions: p.m.questions}); p.m.questions[p.pg] = r.question; p.dirty = true; draw(); },
  addBank: () => go("bank", {lang: top_().m.language, fixed: true, picked: [], into: top_()}),
  pick: d => { const p = top_(), i = p.picked.findIndex(x => x.text === d.x); if (i >= 0) p.picked.splice(i, 1); else p.picked.push(cache["bank" + p.lang + (p.find || "")].questions.find(x => x.text === d.x)); draw(); },
  picked: () => { const p = top_(), add = p.picked.map(({kind, text, options, answer, skill, reasons}) => ({kind, text, options: [...options], answer, skill, reasons})); stack.pop();
    if (p.into) { p.into.m.questions.push(...add); p.into.dirty = true; draw(); } else go("edit", {m: blank({questions: add, language: p.lang}), dirty: true}); },
  addRange: () => { const p = top_(), l = p.m[p.tab], last = l[l.length - 1]; l.push({name: "", from: last ? +last.to + 1 : 1, to: p.m.questionCount}); p.dirty = true; draw(); },
  dropRange: d => { const p = top_(); p.m[p.tab].splice(+d.x, 1); p.dirty = true; draw(); },
  allPoints: () => { const p = top_(), v = +$("#allp").value, n = p.m.questions ? p.m.questions.length : p.m.questionCount; p.m.points = Array(n).fill(v); p.dirty = true; toast(t("done")); },
  bubble: d => { const p = top_(), l = d.k === "key" ? p.m.key : p.answers, i = +d.x, a = l[i] || ""; l[i] = a.includes(d.l) ? a.replace(d.l, "") : [..."ABCD"].filter(c => a.includes(c) || c === d.l).join(""); p.dirty = true; draw(); },
  saveQuiz: async d => { const p = top_(), m = p.m, b = {id: m.id, name: m.name, language: m.language, classIds: m.classIds, date: m.date, folder: m.folder, header: {subject: m.subject, grade: m.grade}, approve: !!d.x};
    if (m.questions) Object.assign(b, sortedQuestions(m)); else Object.assign(b, {questionCount: m.questionCount, key: Array.from({length: m.questionCount}, (_, i) => m.key[i] || ""), points: m.points, sections: m.sections, skills: m.skills});
    const r = await api("quiz_save", b); await load(); cache = {}; stack = d.x || !m.draft ? [{v: "tests"}, {v: "quiz", id: r.id}] : [{v: "tests"}]; toast(t("done")); draw(); },
  copyQuiz: async () => { const r = await api("quiz_copy", {id: top_().id}); await load(); stack = [{v: "tests"}, {v: "quiz", id: r.id}, {v: "edit", id: r.id}]; draw(); },
  moveQuiz: async () => { const q = quizOf(top_().id), folders = [...new Set([...S.settings.folders, ...S.quizzes.map(x => x.folder).filter(Boolean)])];
    let r = await ask({title: t("move"), list: [["", t("noFolder")], ...folders.map(f => [f, f]), ["+", t("newFolder")]].map(([k, l]) => `<option value="${esc(k)}" ${k === q.folder ? "selected" : ""}>${esc(l)}</option>`).join("")}); if (!r) return;
    let to = r.x; if (to === "+") { r = await ask({title: t("folderName"), input: true}); if (!r || !r.x) return; to = r.x; await api("folder_save", {new: true, to}); }
    await api("quiz_folder", {id: q.id, folder: to}); await reload(); },
  folderEdit: async () => { const p = top_(), r = await ask({title: t("renameFolder"), input: true, value: p.folder}); if (!r) return; await api("folder_save", {name: p.folder, to: r.x}); p.folder = r.x; await reload(); },
  openFolder: () => api("file", {quizId: top_().id, kind: "key", folder: true}),
  deleteQuiz: async () => { if (await ask({title: t("deleteTest"), sub: t("deleteTestSub"), okText: t("del"), danger: true})) { await api("quiz_delete", {id: top_().id}); stack = [{v: "tests"}]; await reload(); } },
  openPrint: async () => { const p = top_(), q = quizOf(p.id); await api("file", {quizId: p.id, kind: p.kind || "sheets", classId: p.classId || "", blanks: p.blanks ?? (q.classIds.length ? 0 : 1)}); toast(t("saved")); },
  report: async d => { const p = top_(); await api("file", {quizId: p.id, kind: d.x, classId: p.classId || ""}); toast(t("saved")); },
  paper: d => { const r = cache["res" + top_().id + (top_().classId || "")].papers.find(x => x.id === d.x); go("paper", {scan: d.x, name: r.name, tab: "image"}); },
  zoom: () => { const p = top_(); p.big = !p.big; draw(); }, handPaper: () => go("hand", {id: top_().id}),
  savePaper: async () => { const p = top_(); await api("scan_save", {id: p.scan, answers: p.answers, studentId: p.student}); stack.pop(); await reload(); },
  saveHand: async () => { const p = top_(); await api("scan_save", {quizId: p.id, answers: p.answers, studentId: p.student}); stack.pop(); await reload(); toast(t("done")); },
  deletePaper: async () => { if (await ask({title: t("deletePaper"), okText: t("del"), danger: true})) { await api("scan_delete", {id: top_().scan}); stack.pop(); await reload(); } },
  group: d => { const p = top_(); go("group", {id: p.id, classId: p.classId || "", group: cache["res" + p.id + (p.classId || "")].groups.find(g => g.id === d.x)}); },
  makeLesson: async () => { const p = top_(), key = "les" + p.id + p.classId + p.group.id; if (!S.ai.some(a => a.linked)) return go("ai"); const r = await api("lesson_make", {quizId: p.id, classId: p.classId, groupId: p.group.id}); cache[key] = r; draw(); },
  printLesson: async d => { const p = top_(); await api("file", {quizId: p.id, classId: p.classId, groupId: p.group.id, kind: d.x}); toast(t("saved")); },
  rosterFile: async () => rosterDone(await api("roster_file")),
  rosterPaste: async () => { const n = await ask({title: t("className"), input: true}); if (!n || !n.x) return; const r = await ask({title: n.x, area: t("pasteHint"), okText: t("add")}); if (r && r.y.trim()) await rosterDone(await api("roster_paste", {className: n.x, text: r.y})); },
  newClass: async () => { const r = await ask({title: t("className"), input: true}); if (r && r.x) { const c = await api("class_save", {name: r.x}); await load(); go("class", {id: c.id}); } },
  class: d => go("class", {id: d.x}),
  renameClass: async () => { const c = S.classes.find(x => x.id === top_().id), r = await ask({title: t("className"), input: true, value: c.name}); if (r && r.x) { await api("class_save", {id: c.id, name: r.x}); await reload(); } },
  closeClass: async () => { if (await ask({title: t("closeClass"), sub: t("closeClassSub"), okText: t("archive")})) { await api("class_close", {id: top_().id}); stack = [{v: "classes"}]; await reload(); } },
  closeYear: async () => { const y = new Date(), a = y.getMonth() >= 7 ? y.getFullYear() : y.getFullYear() - 1, r = await ask({title: t("yearName"), sub: t("closeYearSub"), input: true, value: `${a}-${a + 1}`, okText: t("archive")}); if (r && r.x) { await api("year_new", {label: r.x}); await reload(); toast(t("done")); } },
  addStudent: async () => { const r = await ask({title: t("studentName"), input: true}); if (r && r.x) { await api("student_save", {classId: top_().id, name: r.x}); top_().pg = 999; await reload(); } },
  editStudent: async d => { const s = S.classes.flatMap(c => c.students).find(x => x.id === d.x), r = await ask({title: t("studentName"), input: true, value: s.name}); if (r && r.x) { await api("student_save", {id: s.id, name: r.x}); await reload(); } },
  removeStudent: async d => { if (await ask({title: t("removeStudent"), sub: t("removeStudentSub"), okText: t("remove"), danger: true})) { await api("student_remove", {id: d.x}); await reload(); } },
  showLink: async () => { await api("phone_link"); await reload(); watch(); }, cancelLink: async () => { await api("phone_cancel"); await reload(); },
  unlink: async d => { if (await ask({title: t("unlinkPhone"), sub: t("unlinkPhoneSub"), okText: t("unlink"), danger: true})) { await api("phone_remove", {id: d.x}); await reload(); } },
  autostart: async (d, e) => { await api("settings", {autostart: e.checked}); await load(); },
  url: d => api("open", {url: d.x}), documents: () => api("open", {what: "documents"}), support: () => api("open", {what: "support"}),
  aiLink: async d => { const e = $("#key-" + d.x), key = e.value.trim(); if (!key) return e.focus(); toast(t("checking")); await api("ai_link", {id: d.x, key}); await reload(); toast(t("done")); },
  aiUnlink: async d => { await api("ai_unlink", {id: d.x}); await reload(); },
  logo: async d => { await api("logo", d.x ? {remove: true} : {}); await load(); draw(); },
  saveHeader: async () => { const m = top_().m; await api("settings", {schoolName: m.schoolName, teacher: m.teacher, schoolLines: m.schoolLines, ministryLogo: m.ministryLogo}); stack.pop(); await reload(); toast(t("done")); },
  backup: async () => { const r = await api("backup"); if (r.ok) toast(t("done")); },
  restore: async () => { if (await ask({title: t("restoreAsk"), sub: t("restoreSub"), okText: t("choosefile"), danger: true})) { const r = await api("restore"); if (r.ok) { stack = [{v: "tests"}]; await reload(); toast(t("done")); } } },
};
async function rosterDone(r) { await reload(); if (r.classes.length) toast(r.classes.map(c => t("rosterDone", {c: c.name, a: c.added, k: c.count - c.added, i: c.inactive})).join(" — ")); }

// ---------- events ----------
document.addEventListener("click", async e => {
  const el = e.target.closest("[data-a]");
  if (!el || el.disabled || busy) return;
  const work = A[el.dataset.a](el.dataset, el);
  if (work && work.then) {
    if (["autostart", "stopWriting", "url"].includes(el.dataset.a)) return;
    busy = 1; el.classList.add("busy");
    const release = () => { busy = 0; el.classList.remove("busy"); };
    const watchModal = setInterval(() => { if (!$("#modal").hidden) busy = 0; }, 100);
    try { await work; } catch (x) { if (!x.message) console.error(x); } finally { clearInterval(watchModal); release(); }
  }
});
document.addEventListener("input", e => {
  const el = e.target, path = el.dataset.m;
  if (!path) return;
  if (el.dataset.dir) el.dir = dirOf(el.value, el.dataset.dir === "rtl");
  const p = top_(), parts = path.split("."), last = parts.pop();
  let o = p;
  for (const k of parts) o = o[k];
  o[last] = el.type === "checkbox" ? el.checked : el.type === "number" ? +el.value : el.value;
  if (parts.length) { if (p.v === "edit") p.dirty = true; if (el.dataset.r) draw(); return; }
  if (path === "student") p.dirty = true;
  if (path === "blanks") return;
  p.pg = 0;
  clearTimeout(timer); timer = setTimeout(draw, el.dataset.lazy === undefined ? 0 : 350);
});
document.addEventListener("keydown", e => {
  if (!$("#modal").hidden) return;
  if (e.key === "Escape") stack.length > 1 ? back() : api("hide");
  if (e.target.matches("input,textarea,select")) return;
  const p = top_(), step = {ArrowRight: 1, ArrowLeft: -1}[e.key];
  if (step) { const b = document.querySelectorAll(".pager button"); if (b.length) b[(step > 0) !== ar() ? 1 : 0].click(); }
});
addEventListener("resize", () => S && draw());

// ---------- what happens meanwhile: a test being written, a phone linking or syncing ----------
let polling = 0, rev = 0;
async function watch() {
  clearTimeout(polling);
  if (document.hidden) return;
  try {
    const before = S.phone.devices.length, r = await api("wanted");
    if (r.wanted === "phone") { stack = [{v: "phone"}]; await load(); if (!S.phone.code) await api("phone_link"); await reload(); }
    const jobMoved = r.job.running !== S.job.running || r.job.text !== S.job.text, p = top_();
    if (jobMoved || r.rev !== rev || S.phone.code) {
      const code = S.phone.code; rev = r.rev;
      await load();
      if (S.phone.devices.length > before) toast(t("linked"));
      if (!p.dirty && !["write", "ai", "header", "bank", "print"].includes(p.v) && $("#modal").hidden && !(document.activeElement && document.activeElement.matches("main input,main textarea")) && (jobMoved || !code || code !== S.phone.code || p.v !== "phone")) { cache = {}; draw(); }
    }
    if (!r.job.running && (r.job.quizId || r.job.error)) {
      await api("job_seen"); await load();
      if (r.job.error) toast(r.job.error, true);
      else { stack = [{v: "tests"}, {v: "edit", id: r.job.quizId, tab: "questions"}]; cache = {}; if (r.job.text) toast(r.job.text); }
      draw();
    }
  } catch { /* the toast said it */ }
  polling = setTimeout(watch, S.job.running || S.phone.code ? 1500 : 5000);
}
document.addEventListener("visibilitychange", watch);
addEventListener("focus", watch);
load().then(() => { draw(); watch(); });
