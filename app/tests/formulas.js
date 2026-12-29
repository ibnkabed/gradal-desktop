// Run by test_formulas.py: the page's own isolate() on the shared cases (formulas.json); prints what differs.
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const {isolate, dirOf} = new Function("esc", s.slice(s.indexOf("const FORMULA ="), s.indexOf("// ---------- end of formulas")) + ";return {isolate, dirOf}")(x => x);
const bad = [];
for (const [t, want] of Object.entries(JSON.parse(fs.readFileSync(path.join(__dirname, "formulas.json"), "utf8")))) {
  const got = isolate(t).replaceAll("\u2066", "⟦").replaceAll("\u2069", "⟧");
  if (got !== want) bad.push(t + " -> " + got);
}
for (const [t, want] of [["−5", "ltr"], ["", "rtl"], ["س = 5", "rtl"], ["(3, 5)", "ltr"]]) if (dirOf(t, true) !== want) bad.push("dir " + t);
console.log(bad.join("\n"));
process.exit(bad.length ? 1 : 0);
