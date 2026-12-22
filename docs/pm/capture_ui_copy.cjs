// Local synthetic browser capture only. Install Playwright in your tooling
// environment; this does not modify the application or shared frontend.
const fs = require("node:fs");
const { chromium } = require("playwright");

function localURL(value) {
  const url = new URL(value);
  if (!["localhost", "127.0.0.1", "[::1]"].includes(url.hostname) ||
      !["http:", "https:"].includes(url.protocol)) {
    throw new Error("Only local synthetic test URLs are allowed");
  }
  return url;
}

async function capture(plan, browser) {
  const base = localURL(plan.base_url);
  if (!Array.isArray(plan.states) || !plan.states.length) throw new Error("No states");
  const seen = new Set();
  const captures = [];
  // Each scenario starts with fresh cookies; state steps can build the
  // actual screen state. Only captured visible text is returned.
  for (const state of plan.states) {
    if (!/^UI-(0[1-9]|1[0-2])$/.test(state.id) || seen.has(state.id)) {
      throw new Error("Invalid or duplicate state ID");
    }
    seen.add(state.id);
    const context = await browser.newContext();
    try {
      const page = await context.newPage();
      const url = localURL(new URL(state.path, base).href);
      await page.goto(url.href, { waitUntil: "domcontentloaded" });
      for (const step of state.steps || []) {
        if (step.action === "click") {
          await page.getByRole(step.role || "button", { name: step.name, exact: true }).click();
        } else if (step.action === "fill") {
          await page.getByLabel(step.label, { exact: true }).fill(step.value);
        } else if (step.action === "wait_text") {
          await page.getByText(step.value, { exact: true }).first().waitFor({ state: "visible" });
        } else {
          throw new Error("Unsupported browser action");
        }
      }
      localURL(page.url());
      const strings = await page.locator("body").innerText();
      const labels = await page.locator("[aria-label],input[placeholder]").evaluateAll(nodes =>
        nodes.filter(node => node.getClientRects().length && getComputedStyle(node).visibility !== "hidden")
          .flatMap(node => [node.getAttribute("aria-label"), node.getAttribute("placeholder")])
          .filter(Boolean));
      captures.push({ id: state.id, strings: [...strings.split(/\n+/).map(s => s.trim()).filter(Boolean), ...labels] });
    } finally {
      await context.close();
    }
  }
  return { scope: "local_synthetic_browser", states: captures };
}

async function main() {
  const [planFile, outputFile] = process.argv.slice(2);
  if (!planFile || !outputFile) throw new Error("Usage: node capture_ui_copy.cjs PLAN OUTPUT");
  const plan = JSON.parse(fs.readFileSync(planFile, "utf8"));
  const browser = await chromium.launch({ headless: true, ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
  try {
    const result = await capture(plan, browser);
    fs.writeFileSync(outputFile, JSON.stringify(result, null, 2) + "\n", { mode: 0o600 });
  } finally {
    await browser.close();
  }
}
if (require.main === module) main().catch(err => { console.error(err.name); process.exitCode = 1; });
module.exports = { capture, localURL };
