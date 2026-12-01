// Run against a local build containing src/test/resources/website/formatting.md.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || process.argv[4] || "playwright");

const base = "https://ramilkhamatyarov.github.io/laret/";
const site = path.resolve(process.argv[2]);
const shots = path.resolve(process.argv[3]);

async function localPages(route) {
  const url = new URL(route.request().url());
  const relative = decodeURIComponent(url.pathname.slice(new URL(base).pathname.length));
  const file = path.resolve(site, relative.endsWith("/") || !relative ? relative + "index.html" : relative);
  assert.ok(file.startsWith(site + path.sep));
  try {
    await fs.access(file);
    await route.fulfill({ path: file });
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
    await route.fulfill({ status: 404, path: path.join(site, "404.html") });
  }
}

async function check(browser, name, viewport) {
  const context = await browser.newContext({ viewport });
  await context.route(base + "**", localPages);
  if (process.env.MERMAID_BUNDLE) {
    await context.route("https://unpkg.com/mermaid@11/dist/mermaid.min.js", route =>
      route.fulfill({ path: process.env.MERMAID_BUNDLE, contentType: "application/javascript" }));
  }
  const page = await context.newPage();
  await page.goto(base + "file/create/");
  const navigation = page.locator("nav.md-nav--primary");
  assert.equal(await navigation.locator('a.md-nav__link--active').last().innerText().then(s => s.trim()), "create");
  const otherGroup = navigation.locator('a[href$="plugin/install/"]');
  assert.equal(await otherGroup.count(), 1);
  const groupToggle = otherGroup.locator("xpath=ancestor::li[input][1]/input");
  assert.equal(await groupToggle.isChecked(), false);
  const toggle = page.locator("#__palette_0");
  await toggle.focus();
  await toggle.press("ArrowRight");
  await page.waitForSelector('body[data-md-color-scheme="slate"]');
  await page.reload();
  await page.waitForSelector('body[data-md-color-scheme="slate"]');
  await page.screenshot({ path: path.join(shots, name + "-reference.png") });

  await page.goto(base + "formatting/#powershell");
  await page.locator("div.mermaid").waitFor();
  assert.ok(await page.locator("article table, article .admonition, article details").count() === 3);
  assert.ok(await page.locator("#powershell").isChecked());
  await page.locator('.tabbed-labels a[href="#shell"]').click();
  assert.ok(await page.locator("#shell").isChecked());

  await page.goto(base + "benchmarks/");
  const chart = page.getByRole("img", { name: "Scenario A: parallel fan-out, 10,000 tasks, by target" });
  await chart.scrollIntoViewIfNeeded();
  await chart.evaluate(img => img.decode());
  const box = await chart.boundingBox();
  assert.ok(box.width > 0 && box.height > 0 && box.x >= 0 && box.x + box.width <= viewport.width);
  await chart.screenshot({ path: path.join(shots, name + "-fanout.png") });

  for (const [prefix, label] of [["", "Documentation home"], ["es/", "Inicio de la documentación"]]) {
    const response = await page.goto(base + prefix + "unknown/deep/path/");
    assert.equal(response.status(), 404);
    const home = page.getByRole("link", { name: label, exact: true });
    assert.equal(await home.evaluate(a => a.href), base + prefix);
    const button = page.locator("#missing-search");
    await button.focus();
    await button.press("Enter");
    assert.ok(await page.locator("[data-md-component=search-query]").evaluate(el => el === document.activeElement));
    await page.keyboard.press("Escape");
    await page.screenshot({ path: path.join(shots, name + "-" + (prefix ? "es" : "en") + "-404.png") });
    await home.click();
    assert.equal(page.url(), base + prefix);
  }
  await context.close();
}

(async () => {
  await fs.mkdir(shots, { recursive: true });
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BINARY });
  try {
    await check(browser, "desktop", { width: 1440, height: 900 });
    await check(browser, "mobile", { width: 390, height: 844 });
    console.log("Desktop and mobile site checks passed.");
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
