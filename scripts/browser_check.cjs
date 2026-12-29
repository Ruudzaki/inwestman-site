// Optional visual verification: requires Playwright and an installed Chromium.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");

// Android shows Georgia as Noto Serif, which is wider. Check headings in that
// font: the home headline takes two lines and no word breaks in the middle.
async function checkHeadings(browser, origin, routes) {
  const failures = new Set();
  // Phones have no scrollbar, so the same width leaves a different column.
  for (const [isMobile, widths] of [
    [true, [320, 360, 390, 440]],
    [
      false,
      [320, 360, 390, 440, 500, 650, 651, 768, 900, 901, 1000, 1280, 1440],
    ],
  ]) {
    const page = await browser.newPage({
      isMobile,
      viewport: { width: widths[0], height: 900 },
    });
    for (const lang of ["en", "uk", "ru"]) {
      for (const route of routes) {
        const url = (lang === "en" ? "/" : `/${lang}/`) + route;
        await page.goto(origin + url);
        await page.evaluate(async () => {
          const font = new FontFace(
            "Georgia",
            'local("NotoSerif-Regular"), local("Noto Serif Regular"), local("Noto Serif")',
          );
          await font.load().catch(() => {
            throw new Error("Install Noto Serif (Debian: fonts-noto-core)");
          });
          document.fonts.add(font);
        });
        for (const width of widths) {
          await page.setViewportSize({ width, height: 900 });
          const { lines, broken } = await page.evaluate(() => {
            const h1 = document.querySelector("h1");
            const range = document.createRange();
            const broken = [];
            for (const heading of document.querySelectorAll("h1, h2, h3")) {
              const walker = document.createTreeWalker(
                heading,
                NodeFilter.SHOW_TEXT,
              );
              while (walker.nextNode()) {
                const text = walker.currentNode;
                for (const word of text.data.matchAll(/[\p{L}\p{N}]+/gu)) {
                  range.setStart(text, word.index);
                  range.setEnd(text, word.index + word[0].length);
                  const tops = [...range.getClientRects()].map((r) => r.top);
                  if (new Set(tops).size > 1) broken.push(word[0]);
                }
              }
            }
            return {
              lines: Math.round(
                h1.getBoundingClientRect().height /
                  parseFloat(getComputedStyle(h1).lineHeight),
              ),
              broken,
            };
          });
          if (route === "" && lines !== 2)
            failures.add(`Headline takes ${lines} lines at ${width}px: ${url}`);
          for (const word of broken)
            failures.add(`Heading splits "${word}" at ${width}px: ${url}`);
        }
      }
    }
    await page.close();
  }
  if (failures.size) throw new Error([...failures].join("\n"));
}

async function checkReloads(browser, origin) {
  const failures = [];
  const desktop = await browser.newPage();
  await desktop.goto(origin + "/");
  for (const width of [1440, 1096]) {
    await desktop.setViewportSize({ width, height: 1100 });
    await desktop.reload();
    const { early, full } = await desktop.evaluate(() => {
      // Model the first section arriving before the rest of the document.
      const geometry = () => {
        const { x, width } = document
          .querySelector(".site-header")
          .getBoundingClientRect();
        return {
          x,
          width,
          overflows: document.documentElement.scrollHeight > innerHeight,
        };
      };
      const style = document.createElement("style");
      style.textContent =
        ".site-main > :not(:first-child), .site-footer { display: none }";
      document.head.append(style);
      const early = geometry();
      style.remove();
      return { early, full: geometry() };
    });
    if (early.overflows || !full.overflows)
      throw new Error(`Expected scrollbar transition at ${width}px`);
    if (early.x !== full.x || early.width !== full.width)
      failures.push(
        `Header shifted at ${width}px: ${early.x}/${early.width} -> ${full.x}/${full.width}`,
      );
  }
  await desktop.close();

  const mobile = await browser.newPage({
    viewport: { width: 390, height: 844 },
    isMobile: true,
  });
  await mobile.goto(origin + "/guides/multiple-currencies/");
  const target = 740;
  await mobile.evaluate(
    (top) => scrollTo({ top, behavior: "instant" }),
    target,
  );
  await mobile.waitForFunction((y) => scrollY === y, target);
  // Sample from pageshow so a smooth scroll cannot finish before we check.
  await mobile.addInitScript(() => {
    window.reloadOffsets = [];
    addEventListener("pageshow", () => {
      function sample() {
        window.reloadOffsets.push(scrollY);
        if (window.reloadOffsets.length < 4) requestAnimationFrame(sample);
      }
      requestAnimationFrame(sample);
    });
  });
  await mobile.reload();
  await mobile.waitForFunction(() => window.reloadOffsets.length === 4);
  const offsets = await mobile.evaluate(() => window.reloadOffsets);
  if (offsets.some((y) => y !== target))
    failures.push(
      `Guide reload expected ${target}px, saw ${offsets.join(", ")}`,
    );
  await mobile.close();
  if (failures.length) throw new Error(failures.join("\n"));
}

(async () => {
  const origin = process.env.PREVIEW_ORIGIN || "http://127.0.0.1:8080";
  const output = process.env.QA_OUTPUT || ".qa";
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({
    headless: true,
    ignoreDefaultArgs: ["--hide-scrollbars"],
    ...(process.env.CHROMIUM_PATH
      ? { executablePath: process.env.CHROMIUM_PATH }
      : {}),
  });
  const routes = [
    "",
    "about/",
    "guides/",
    "guides/track-expenses-without-bank-connection/",
    "guides/multiple-currencies/",
    "guides/bank-notification-expense-tracking/",
    "products/ledglet/",
    "support/",
    "privacy/",
    "products/ledglet/privacy/",
    "products/ledglet/terms/",
    "products/ledglet/legal-history/",
    "products/ledglet/legal-history/2026-11-08/privacy/",
    "products/ledglet/legal-history/2026-11-24/privacy/",
    "products/ledglet/legal-history/2026-11-24.1/privacy/",
    "products/ledglet/legal-history/2026-12-03/privacy/",
    "products/ledglet/legal-history/2026-12-10/privacy/",
    "products/ledglet/legal-history/2026-12-25/privacy/",
  ];
  const results = [];
  try {
    await checkReloads(browser, origin);
    await checkHeadings(browser, origin, routes);
    for (const [label, width, height, scheme] of [
      ["desktop", 1440, 1100, "light"],
      ["mobile", 390, 844, "light"],
      ["compact-dark", 320, 740, "dark"],
    ]) {
      const context = await browser.newContext({
        viewport: { width, height },
        colorScheme: scheme,
      });
      const page = await context.newPage();
      const failures = [];
      page.on("pageerror", (error) => failures.push(error.message));
      page.on("request", (request) => {
        if (!request.url().startsWith(origin))
          failures.push(`Unexpected network request: ${request.url()}`);
      });
      for (const lang of ["en", "uk", "ru"]) {
        const prefix = lang === "en" ? "/" : `/${lang}/`;
        for (const route of routes) {
          const url = prefix + route;
          const response = await page.goto(origin + url, { waitUntil: "load" });
          if (response.status() !== 200)
            throw new Error(`HTTP ${response.status()} at ${url}`);
          if ((await page.locator("h1").count()) !== 1)
            throw new Error(`Missing unique h1: ${url}`);
          if ((await page.locator("html").getAttribute("lang")) !== lang)
            throw new Error(`Wrong language: ${url}`);
          const overflow = await page.evaluate(() => {
            const root = document.documentElement;
            return root.scrollWidth > root.clientWidth + 1;
          });
          if (overflow)
            throw new Error(`Horizontal overflow at ${width}px: ${url}`);
          const header = await page.locator(".site-header").boundingBox();
          if (width <= 500 && header.height > 130)
            throw new Error(`Phone header is ${header.height}px tall: ${url}`);
          const links = page.locator(".languages a");
          for (let i = 0; i < 3; i++) {
            const expectedPrefix = i === 0 ? "/" : `/${["en", "uk", "ru"][i]}/`;
            if (
              (await links.nth(i).getAttribute("href")) !==
              expectedPrefix + route
            )
              throw new Error(`Language loses document: ${url}`);
          }
          results.push({ url, width, scheme, status: response.status() });
        }
      }
      await page.goto(origin + "/", { waitUntil: "load" });
      await page.keyboard.press("Tab");
      if ((await page.locator(":focus").getAttribute("href")) !== "#main")
        throw new Error("Keyboard skip link unavailable");
      const screenshotRoute =
        label === "desktop"
          ? "/"
          : label === "mobile"
            ? "/uk/products/ledglet/"
            : "/ru/products/ledglet/terms/";
      await page.goto(origin + screenshotRoute, { waitUntil: "load" });
      await page.screenshot({
        path: path.join(output, `${label}.png`),
        fullPage: true,
      });
      if (failures.length) throw new Error(failures.join("\n"));
      await context.close();
    }
    fs.writeFileSync(
      path.join(output, "browser-results.json"),
      JSON.stringify({ pages: results.length, results }, null, 2) + "\n",
    );
    console.log(
      `PASS: ${results.length} page/viewport/theme checks; stable reloads, unbroken headings, language destinations, keyboard skip link, no overflow, no third-party requests.`,
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
