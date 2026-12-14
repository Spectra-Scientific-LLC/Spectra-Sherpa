import { test, expect } from "@playwright/test";

// Isolated local profile with guided navigation enabled and one retained project.
test("workflow progress links remain clickable across the sidebar breakpoint", async ({ page }) => {
  const project = { id: 1, name: "Corn calibration", metadata: {}, experiments: [], workflows: [], models: [] };
  await page.route("**/api/v1/projects*", route => route.fulfill({ json: [project] }));
  await page.route("**/api/v1/projects/1", route => route.fulfill({ json: project }));
  await page.route("**/api/v1/runs?*", route => route.fulfill({ json: { runs: [], total: 0 } }));
  await page.route("**/api/v1/config", async route => {
    const response = await route.fetch();
    const config = await response.json();
    await route.fulfill({ response, json: { ...config, features: { ...config.features, guidedProcedures: true } } });
  });
  for (const width of [540, 644, 768, 769, 960, 1100, 1101, 1280]) {
    await page.setViewportSize({ width, height: 722 });
    await page.goto("/runs?project=1&tab=run_history");
    const nav = page.getByRole("navigation", { name: "Workflow progress" });
    await expect(nav).toBeVisible();
    for (const label of ["Results", "Models", "Evaluate"]) {
      const link = nav.getByRole("link", { name: new RegExp("^" + label) });
      // Playwright can scroll an obscured element into view before clicking it.
      expect(await link.evaluate(el => {
        const r = el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
      }), width + " " + label).toBe(true);
      await link.click();
      await expect(page).toHaveURL(label === "Results" ? /tab=inspect/ : /tab=models/);
    }
  }
});
