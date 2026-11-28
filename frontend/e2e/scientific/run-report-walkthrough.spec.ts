import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";
import { createDataset, instantiate, runWorkflow } from "./journeys";
import { plotData } from "./assertions";

test("executed PCA results keep the title clear of tools and export the retained run @smoke", async ({ page, request }) => {
  const dataset = await createDataset(request, "Run and report walkthrough", { source: "sklearn", name: "iris" });
  const workflow = await instantiate(request, dataset, "pca");
  await page.addInitScript(() => localStorage.setItem("navCollapsed", "false"));
  const result = await runWorkflow(page, workflow, dataset.project);
  await page.goto(`/runs/${result.run_id}?project=${dataset.project.id}&tab=inspect&node=model_1`);
  const results = page.getByRole("region", { name: "Results", exact: true });
  const chart = results.locator(".plotly-chart");
  await expect(chart.locator(".gtitle")).toHaveText("PCA Summary");
  const retainedPlot = await plotData(chart);
  for (const width of [1027, 871]) {
    await page.setViewportSize({ width, height: 1000 });
    await expect.poll(() => chart.evaluate(element => {
      const title = element.querySelector(".gtitle")!.getBoundingClientRect();
      const tools = element.querySelector(".modebar")!.getBoundingClientRect();
      return title.top >= tools.bottom || title.bottom <= tools.top;
    })).toBe(true);
    expect(await plotData(chart)).toEqual(retainedPlot);
  }
  await page.screenshot({ path: test.info().outputPath("retained-pca-inspector.png") });
  await results.getByRole("button", { name: "View Data", exact: true }).click();
  await expect(results.locator("table")).toBeVisible();
  await expect(results.locator("table")).toContainText("PC1");
  await expect(results.locator("table")).toContainText("PC2");
  await page.goto(`/report?workflow=${workflow.id}&run=${result.run_id}&project=${dataset.project.id}`);
  const frame = page.frameLocator('iframe[title="Report preview"]');
  await expect(frame.getByText(`#${result.run_id} — completed`, { exact: true })).toBeVisible();
  const preview = await page.locator('iframe[title="Report preview"]').getAttribute("srcdoc");
  for (const name of ["HTML Report", "JSON Data (full evidence)"]) {
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Other formats", exact: true }).click();
    await page.getByRole("menuitem", { name, exact: true }).click();
    const content = await readFile((await (await download).path())!, "utf8");
    if (name === "HTML Report") expect(content).toBe(preview);
    else {
      const evidence = JSON.parse(content);
      expect(evidence.runs.map((run: { id: number }) => run.id)).toEqual([result.run_id]);
      expect(evidence.runs[0].status).toBe("completed");
      expect(evidence.workflow_id).toBe(workflow.id);
    }
  }
  const reportNav = page.getByRole("navigation", { name: "Workspace navigation" });
  await reportNav.getByRole("button", { name: "Exports", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Exports", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Available formats" }).getByRole("button", { name: "HTML Report" })).toBeVisible();
  await page.getByRole("button", { name: "Open draft", exact: true }).click();
  await expect(page.locator('iframe[title="Report preview"]')).toHaveAttribute("srcdoc", preview!);

  await page.addInitScript(() => Object.defineProperty(window, "spectraDesktop", { value: {} }));
  await page.reload();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export HTML", exact: true }).click();
  expect(await readFile((await (await download).path())!, "utf8")).toBe(
    await page.locator('iframe[title="Report preview"]').getAttribute("srcdoc"),
  );
  await expect(page.getByRole("button", { name: "Export PDF", exact: true })).toHaveCount(0);
});

test("History compares explicit retained runs and can return to the same pair", async ({ page, request }) => {
  const dataset = await createDataset(request, "Scoped run comparison", { source: "sklearn", name: "iris" });
  const workflow = await instantiate(request, dataset, "pca");
  const id = async () => {
    const execution = await request.post(`/api/v1/workflows/${workflow.id}/execute`, { data: {}, timeout: 60000 });
    expect(execution.ok(), await execution.text()).toBeTruthy();
    const run = await execution.json();
    expect(run.status).toBe("completed");
    return run.run_id;
  };
  const first = await id();
  const second = await id();
  expect(first).not.toEqual(second);
  const sharedName = "Repeated calibration";
  for (const runId of [first, second]) {
    const renamed = await request.patch(`/api/v1/runs/${runId}/name`, {
      params: { project_id: dataset.project.id }, data: { name: sharedName },
    });
    expect(renamed.ok(), await renamed.text()).toBeTruthy();
  }
  const runLabel = (id: number) => `${sharedName} · Run #${id}`;
  await page.goto(`/project?project=${dataset.project.id}`);
  const recent = page.locator(".project-recent");
  for (const runId of [first, second]) {
    await expect(recent.getByRole("link", { name: runLabel(runId), exact: true })).toBeVisible();
  }
  await page.goto(`/runs?project=${dataset.project.id}&section=run_history`);
  const header = page.locator(".workspace-page-header");
  const compare = header.getByRole("button", { name: "Compare runs", exact: true });
  await expect(compare).toBeDisabled();
  const rows = page.locator(".runs-table tbody tr");
  await expect(rows).toHaveCount(2);
  for (const runId of [first, second]) {
    await expect(rows.getByRole("button", { name: runLabel(runId), exact: true })).toBeVisible();
    await expect(rows.getByRole("button", { name: `More actions for ${runLabel(runId)}`, exact: true })).toBeVisible();
  }
  await rows.getByRole("checkbox", { name: `Select ${runLabel(first)}`, exact: true }).check();
  await expect(compare).toBeDisabled();
  await rows.getByRole("checkbox", { name: `Select ${runLabel(second)}`, exact: true }).check();
  const comparisonResponse = page.waitForResponse(response =>
    response.request().method() === "POST" && /\/runs\/compare$/.test(new URL(response.url()).pathname));
  await compare.click();
  const response = await comparisonResponse;
  expect(response.ok(), await response.text()).toBeTruthy();
  expect((await response.json()).runs.map((run: { id: number }) => run.id).sort()).toEqual([first, second].sort());
  await expect(page).toHaveURL(/section=compare/);
  const panel = page.getByRole("region", { name: "Compare", exact: true });
  await expect(panel.getByRole("region", { name: "Scientific comparison", exact: true }).getByText(/^Unavailable: calibration, training cv/)).toBeVisible();
  await header.getByRole("button", { name: "Actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Change runs", exact: true }).click();
  for (const runId of [first, second]) {
    await expect(panel.getByRole("checkbox", { name: `Select ${runLabel(runId)}`, exact: true })).toBeChecked();
  }
  await expect(compare).toBeEnabled();
  const nav = page.getByRole("navigation", { name: "Workspace navigation" });
  await nav.getByRole("button", { name: "History", exact: true }).click();
  await expect(page).toHaveURL(/section=run_history/);
  await id();
  await nav.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(panel.getByRole("checkbox")).toHaveCount(3);
});

test("PLS-DA reopens the held-out specimen ledger and its actual classes", async ({ page, request }) => {
  const dataset = await createDataset(request, "Iris classification", { source: "sklearn", name: "iris" });
  const selected = await request.put(`/api/v1/experiments/${dataset.experiment.id}/analysis-selection`, {
    data: { selected_target: "target", target_type: "categorical" },
  });
  expect(selected.ok(), await selected.text()).toBeTruthy();
  const workflow = await instantiate(request, dataset, "classification_plsda");
  const result = await runWorkflow(page, workflow, dataset.project);
  const savedRows = result.results.eval_1.comparison.data as { sample: string; reference: string; predicted: string; role: string }[];
  expect(savedRows.length).toBeGreaterThan(0);
  expect(new Set(savedRows.map(row => row.role))).toEqual(new Set(["held_out_test"]));
  expect(new Set(savedRows.map(row => row.reference)).size).toBe(3);
  await page.goto(`/runs/${result.run_id}?project=${dataset.project.id}&node=eval_1&view=results`);
  await expect(page.locator(".workspace-page-role")).toHaveText("Development");
  const nav = page.getByRole("navigation", { name: "Workspace navigation" });
  await nav.getByRole("link", { name: "Samples", exact: true }).click();
  await expect(page).toHaveURL(/view=samples/);
  const ledger = page.getByRole("region", { name: "Validation ledger", exact: true });
  await expect(ledger).toBeVisible();
  const firstSample = ledger.getByRole("row").filter({ has: page.getByRole("cell", { name: savedRows[0].sample, exact: true }) });
  await expect(firstSample).toBeVisible();
  const retainedCells = await firstSample.getByRole("cell").allTextContents();
  expect(retainedCells).toEqual(expect.arrayContaining([savedRows[0].sample, savedRows[0].reference, savedRows[0].predicted]));
  await page.reload();
  await expect(firstSample).toBeVisible();
  expect(await firstSample.getByRole("cell").allTextContents()).toEqual(retainedCells);
  await page.screenshot({ path: test.info().outputPath("held-out-classification.png") });
});
