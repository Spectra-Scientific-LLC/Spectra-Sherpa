import { readFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { test, expect, type Locator } from "@playwright/test";
import { assertIdentity, closeDialog, plotData, settledSurfaceLayout } from "./assertions";
import { createDataset, instantiate, runWorkflow } from "./journeys";
import { reportMarkdownText } from "../../src/utils/reportValues";

async function expectUnclippedFigure(surface: Locator) {
  await expect(surface.locator(".plotly-canvas .main-svg").first()).toBeVisible();
  await settledSurfaceLayout(surface);
  await expect.poll(() => surface.locator(".plotly-container").evaluate(el => {
    const canvas = el.querySelector(".plotly-chart")!;
    return {
      insideHeight: el.clientHeight >= canvas.getBoundingClientRect().height,
      innerScrollbar: el.scrollHeight > el.clientHeight + 1 && getComputedStyle(el).overflowY === "auto",
    };
  })).toEqual({ insideHeight: true, innerScrollbar: false });
}

test("paired preprocessing plots retain their full height in Quick Plot and Detailed View @smoke", async ({ page, request }) => {
  const dataset = await createDataset(request, "mixture-ir");
  // Exercise the actual preprocessing starter independently of model/CV topology.
  const workflow = await instantiate(request, dataset, "preprocessing");
  // This deliberately small fixture has 13 variables, so explicitly choose
  // a valid five-point smoothing window instead of weakening node admission.
  let configuredWindows = 0;
  const configured = await request.put(`/api/v1/workflows/${workflow.id}`, { data: {
    nodes: workflow.nodes.map((node: { node_id: string; parameters: Record<string, unknown> }) => {
      if (node.node_id !== 'preprocess_2') return node;
      configuredWindows++;
      return { ...node, parameters: { ...node.parameters, size: 5 } };
    }),
    edges: workflow.edges,
  } });
  expect(configuredWindows).toBe(1);
  expect(configured.ok(), await configured.text()).toBeTruthy();
  const result = await runWorkflow(page, workflow, dataset.project);
  const fixture = JSON.parse(readFileSync(new URL('./fixtures/mixture-ir.json', import.meta.url), 'utf8'));
  const active = fixture.labels.filter((_: string, index: number) => fixture.included[index]);
  assertIdentity(result.results.inclusion_1.default.y_axis.labels, active);
  assertIdentity(result.results.preprocess_3.default.y_axis.labels, active);
  expect(result.results.preprocess_3.default.data).toHaveLength(22);
  await page.locator(".workflow-node").filter({ hasText: "SNV Normalize" }).click();
  await page.getByRole("button", { name: "Quick Plot", exact: true }).click();
  const quick = page.getByRole("dialog");
  const expected = await plotData(quick);
  expect(expected.traces.length).toBeGreaterThan(22);
  await expectUnclippedFigure(quick);
  const height = await quick.locator(".plotly-chart").evaluate(el => el.getBoundingClientRect().height);
  expect(height).toBeGreaterThanOrEqual(850);
  await closeDialog(page);
  await page.getByRole("button", { name: "Open to Run Trials", exact: true }).click();
  const detail = page.locator(".node-detail-view");
  await expect(detail).toBeVisible();
  const plot = detail.locator(".embedded-plot");
  if (!await plot.isVisible()) await detail.getByRole("heading", { name: "Plots", exact: true }).click();
  await expectUnclippedFigure(plot);
  expect(await plotData(plot)).toEqual(expected);
  expect(await plot.locator(".plotly-chart").evaluate(el => el.getBoundingClientRect().height)).toBe(height);
  // Wrapped controls must not steal the graph's height at a narrower viewport.
  await page.setViewportSize({ width: 1100, height: 900 });
  await expectUnclippedFigure(plot);
  expect(await plotData(plot)).toEqual(expected);
  await test.info().attach("detailed-paired-figure.png", { body: await plot.screenshot(), contentType: "image/png" });
  await detail.getByRole("button", { name: "Cancel", exact: true }).click();

  // Real retained preprocessing results must keep their scientific qualifiers
  // in the preview and offline export, not only in live plot help.
  await page.goto(`/report?workflow=${workflow.id}&run=${result.run_id}&project=${dataset.project.id}`);
  // A linked run first generates its initial preview. Let that navigation
  // finish before changing Setup, rather than competing with its completion.
  await expect(page.locator('iframe[title="Report preview"]')).toBeVisible();
  await page.getByRole("button", { name: "Setup", exact: true }).click();
  await page.getByRole("checkbox", { name: "Include figures and individual reference/prediction values" }).check();
  await page.getByRole("button", { name: "Generate Report", exact: true }).click();
  const body = page.frameLocator('iframe[title="Report preview"]').locator("body");
  const snv = body.locator(".report-node-plots").filter({ has: page.getByRole("heading", { name: /SNV Normalize/ }) });
  const heatmap = snv.locator("figure").filter({ has: page.getByRole("heading", { name: /Heatmap/ }) });
  await expect(heatmap.locator("img")).toBeVisible();
  const caption = heatmap.locator("figcaption");
  await expect(caption).toContainText("Both panels: 22 of 22 active rows.");
  await expect(caption).toContainText("Physical baseline unspecified.");
  await expect(caption).toContainText("independent axes and color scales");
  const text = await caption.innerText();
  // Original and SNV matrices may have different sequential/signed scales.
  // Keep each complete qualifier; only equal complete notices are deduplicated.
  expect(text).toMatch(/(?:Both panels|Original): .*Physical baseline unspecified\./);
  expect(text).not.toMatch(/sample_labels|source_row_indices/);
  await test.info().attach("preprocessing-report-caption.png", { body: await heatmap.screenshot(), contentType: "image/png" });
  const preview = await page.locator('iframe[title="Report preview"]').getAttribute("srcdoc");
  for (const format of ["HTML Report", "Markdown"]) {
    const downloaded = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export", exact: true }).click();
    await page.getByRole("menuitem", { name: format, exact: true }).click();
    const content = await readFile((await (await downloaded).path())!, "utf8");
    expect(content).toContain(format === "Markdown" ? reportMarkdownText(text) : text);
    if (format === "HTML Report") expect(content).toBe(preview);
  }
});

test("figure geometry waits for ancestor transitions without accepting short or clipped plots @smoke", async ({ page }) => {
  // Use the application's actual PrimeVue theme, not a test-only transition.
  // Install the theme before inserting the fixture, as the application does.
  // Styling an already-rendered unstyled dialog starts unrelated transitions
  // toward scale(.7); reversing those immediately can omit transform entirely.
  await page.setContent("");
  await page.addStyleTag({ path: "node_modules/primevue/resources/themes/lara-light-blue/theme.css" });
  await page.evaluate(() => {
    document.body.innerHTML = '<div role="dialog" class="p-dialog p-dialog-enter-from p-dialog-enter-active"><section class="embedded-plot"><div class="plotly-container"><div class="plotly-chart" style="height:850px"><div class="plotly-canvas"><svg class="main-svg" width="800" height="850"></svg></div></div></div></section></div>';
  });
  const dialog = page.getByRole("dialog");
  const plot = dialog.locator(".embedded-plot");
  await dialog.evaluate(async el => {
    // Flush the enter-from state, then deterministically hold its real CSS
    // transition mid-flight. Host speed cannot turn this into retry-to-green.
    if (new DOMMatrixReadOnly(getComputedStyle(el).transform).m22 !== 0.7) {
      throw new Error("Expected the settled dialog enter-from scale");
    }
    el.classList.remove("p-dialog-enter-from");
    const animations = el.getAnimations();
    if (!animations.some(animation => animation instanceof CSSTransition && animation.transitionProperty === "transform")) {
      throw new Error("Expected the real dialog transform transition");
    }
    animations.forEach(animation => animation.pause());
    await Promise.all(animations.map(animation => animation.ready));
    for (const animation of animations) {
      animation.currentTime = Number(animation.effect!.getTiming().duration) * 0.85;
    }
  });
  const chart = plot.locator(".plotly-chart");
  expect(await chart.evaluate(el => el.clientHeight)).toBe(850);
  // The old immediate >=850 assertion genuinely fails during this transition.
  expect(await chart.evaluate(el => el.getBoundingClientRect().height)).toBeLessThan(850);
  let settled = false;
  const ready = settledSurfaceLayout(plot).then(() => { settled = true; });
  await plot.evaluate(() => new Promise<void>(resolve => {
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
  }));
  expect(settled, "Geometry readiness must not skip a paused ancestor transition").toBe(false);
  await dialog.evaluate(el => el.getAnimations().forEach(animation => animation.play()));
  await ready;
  expect(await chart.evaluate(el => el.getBoundingClientRect().height)).toBe(850);
  await expectUnclippedFigure(plot);

  await chart.evaluate(el => { el.style.height = "849px"; });
  await settledSurfaceLayout(plot);
  const shortened = await chart.evaluate(el => el.getBoundingClientRect().height);
  expect(shortened).toBe(849);
  expect(() => expect(shortened).toBeGreaterThanOrEqual(850)).toThrow();
  await chart.evaluate(el => { el.style.height = "850px"; });
  await plot.locator(".plotly-container").evaluate(el => {
    Object.assign((el as HTMLElement).style, { height: "400px", overflowY: "auto" });
  });
  await expect(expectUnclippedFigure(plot)).rejects.toThrow();
});

test("PCA Quick Plot keeps selections and the feature legend visible after resizing", async ({ page, request }) => {
  // More than 80 variables exercises the long projected-correlation legend.
  const axis = Array.from({ length: 1551 }, (_, i) => 4000 - i);
  const rows = Array.from({ length: 15 }, (_, n) => [
    `Observation-${n}`, ...axis.map(x => Math.sin(x / (50 + n)) + n * 0.01),
  ]);
  const dataset = await createDataset(request, "wide-spectrum", {
    csv: [["sample", ...axis], ...rows].map(row => row.join(",")).join("\n"),
  });
  const workflow = await instantiate(request, dataset, "pca");
  await runWorkflow(page, workflow, dataset.project);
  await page.locator(".workflow-node").filter({ hasText: "Fit PCA Transform" }).first().click();
  const openPlot = page.getByRole("button", { name: "Quick Plot", exact: true });
  await openPlot.click();
  const dialog = page.getByRole("dialog");
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 945 });
    await expectUnclippedFigure(dialog);
    await expect(dialog.locator(".legendtext").filter({ hasText: "by projected correlation" })).toBeVisible();
    await expect.poll(() => dialog.locator(".plotly-canvas").evaluate(el =>
      Math.abs(el.querySelector(".main-svg")!.getBoundingClientRect().width - el.clientWidth),
    )).toBeLessThanOrEqual(1);
    await page.screenshot({ path: test.info().outputPath(`quick-plot-${width}.png`) });
    const geometry = await dialog.evaluate(el => {
      const content = el.querySelector(".p-dialog-content")!;
      const controls = [...el.querySelectorAll(".plot-controls .p-dropdown-label")];
      const chart = el.querySelector(".plotly-canvas")!.getBoundingClientRect();
      return {
        overflow: content.scrollWidth - content.clientWidth,
        clipped: controls.filter(c => c.scrollWidth > c.clientWidth + 1).map(c => c.textContent),
        legends: [...el.querySelectorAll(".legendtext")].filter(label => {
          const box = label.getBoundingClientRect();
          return box.left < chart.left || box.right > chart.right;
        }).map(label => label.textContent),
        gaps: controls.map(c => {
          const input = c.closest(".p-dropdown")!;
          const label = input.parentElement!.querySelector("label")!;
          return Math.round(input.getBoundingClientRect().left - label.getBoundingClientRect().right);
        }),
      };
    });
    expect(geometry).toEqual({ overflow: 0, clipped: [], legends: [], gaps: [12, 12, 12, 12, 12] });
  }
  await dialog.locator(".plot-type-dropdown").click();
  await page.getByRole("option", { name: "PCA Score Map", exact: true }).click();
  await dialog.getByRole("button", { name: "View Data", exact: true }).click();
  await expect(dialog.locator("tbody tr").first()).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("quick-data-390.png") });
  await dialog.getByRole("button", { name: "View Plot", exact: true }).click();
  await expectUnclippedFigure(dialog);
  await closeDialog(page);
  await openPlot.click();
  await expectUnclippedFigure(dialog);
  await page.screenshot({ path: test.info().outputPath("quick-reopened-390.png") });
});
