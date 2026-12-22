// Viewport sweep against local Next.js + FastAPI (virtual fixtures only, no external send).
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire("/home/claude/langsmith-kch/frontend/package.json");
const { chromium } = require("playwright-core");
const UI = "http://127.0.0.1:13106";
const OUT = process.argv[2];
fs.mkdirSync(OUT, { recursive: true });
const routes = ["/", "/login", "/notices", "/notices/new", "/passes", "/passes/pass-a", "/refunds",
  "/records", "/notifications", "/settings", "/loans/new", "/register", "/register/pass",
  "/memory", "/agent", "/cases"];
const widths = [320, 375, 390, 430, 1360];
const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome",
  args: ["--no-sandbox", "--no-proxy-server"] });
const rows = [];
for (const w of widths) {
  const ctx = await browser.newContext({ viewport: { width: w, height: w > 500 ? 900 : 800 } });
  const p = await ctx.newPage();
  const errors = [];
  p.on("pageerror", e => errors.push("pageerror: " + e.message.slice(0, 160)));
  p.on("console", m => { if (m.type() === "error") errors.push("console: " + m.text().slice(0, 160)); });
  for (const r of routes) {
    errors.length = 0;
    let status = null;
    try {
      const resp = await p.goto(UI + r, { waitUntil: "networkidle", timeout: 20000 });
      status = resp && resp.status();
    } catch (e) { errors.push("goto: " + e.message.slice(0, 120)); }
    await p.waitForTimeout(400);
    const m = await p.evaluate(() => {
      const vw = document.documentElement.clientWidth;
      const over = [...document.querySelectorAll("body *")].filter(el => {
        const b = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        if (cs.position === "fixed" || b.width === 0) return false;
        let a = el.parentElement;
        while (a) { const s = getComputedStyle(a); if (/(auto|scroll|hidden)/.test(s.overflowX)) return false; a = a.parentElement; }
        return b.right > vw + 1 || b.left < -1;
      }).slice(0, 4).map(el => (el.tagName + "." + (el.className?.toString?.() || "")).slice(0, 70) + "@" + Math.round(el.getBoundingClientRect().right));
      const small = [...document.querySelectorAll("p,span,a,button,li,label")].filter(el => {
        const fs = parseFloat(getComputedStyle(el).fontSize); return el.textContent.trim() && el.offsetParent && fs < 11;
      }).length;
      const tiny = [...document.querySelectorAll("button,a,[role=button]")].filter(el => {
        const b = el.getBoundingClientRect(); return el.offsetParent && b.width > 0 && (b.height < 24 || b.width < 24);
      }).length;
      return { scrollW: document.documentElement.scrollWidth, vw, over, small, tiny, title: document.title,
               h1: document.querySelector("h1,h2")?.textContent?.trim().slice(0, 40) || "" };
    });
    const name = `${w}${r.replace(/\//g, "_") || "_home"}.png`;
    if (w !== 1360 || r === "/") await p.screenshot({ path: `${OUT}/${name}`, fullPage: true });
    rows.push({ width: w, route: r, status, hOverflow: m.scrollW > m.vw, ...m, errors: [...new Set(errors)] });
  }
  await ctx.close();
}
await browser.close();
fs.writeFileSync(`${OUT}/sweep.json`, JSON.stringify(rows, null, 1));
for (const r of rows) {
  const flag = (r.hOverflow || r.over.length || r.errors.length || (r.status && r.status >= 400)) ? "!!" : "ok";
  console.log(flag, r.width, r.route, r.status, "hScroll", r.hOverflow, r.over.join(" | "), "small", r.small, "tiny", r.tiny, r.errors.slice(0, 2).join(" / "));
}
