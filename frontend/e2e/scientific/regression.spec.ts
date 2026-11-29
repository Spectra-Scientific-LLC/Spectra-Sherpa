import { readFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";
import { createDataset, instantiate, runWorkflow } from "./journeys";
import { assertIdentity, assertMatrix, assertRegressionReport, closeDialog, downloadTable, plotData } from "./assertions";

test("Synthetic moisture: PLS preserves held-out identity and response units @smoke", async ({
  request,
  page,
}) => {
  const expected = JSON.parse(
    readFileSync(new URL("./fixtures/moisture-nir.json", import.meta.url), "utf8"),
  );
  const dataset = await createDataset(request, "moisture-nir");
  const selection = await request.put(
    `/api/v1/experiments/${dataset.experiment.id}/analysis-selection`,
    {
      data: { selected_target: "Moisture", target_type: "continuous" },
    },
  );
  expect(selection.ok(), await selection.text()).toBeTruthy();
  const workflow = await instantiate(request, dataset, "pls_calibration");
  const result = await runWorkflow(page, workflow, dataset.project);
  expect(result.results.eval_1.default.population_authority.role).toBe("held_out_test");
  expect(result.results.eval_1.default.population_authority.qualification).toBe("graph_verified");
  const split = result.results.partition_1;
  const train = split.X_train.y_axis.labels;
  const heldOut = split.X_test.y_axis.labels;
  const all = [...train, ...heldOut].sort();
  assertIdentity(
    all,
    expected.labels.filter((_: string, i: number) => expected.included[i]).sort(),
  );
  expect(train.filter((label: string) => heldOut.includes(label))).toEqual([]);
  expect(split.X_test.target_context.target_units).toBe("wt %");
  await page.locator(".workflow-node").filter({ hasText: "Train/Test Split" }).first().click();
  await page.locator("#scientific-presentation").click();
  await page.getByRole("option", { name: "Test Data", exact: true }).click();
  await page.getByRole("button", { name: "View Data", exact: true }).click();
  const csv = await downloadTable(page, page.getByRole("dialog"));
  assertIdentity(
    csv.slice(1).map((row) => row[1]),
    heldOut,
  );
  assertMatrix(
    csv.slice(1).map((row) => row.slice(2).map(Number)),
    split.X_test.data,
  );
  await closeDialog(page);
  await page.getByRole("button", { name: "Quick Plot", exact: true }).click();
  const plot = await plotData(page.getByRole("dialog"));
  // Null-coordinate traces carry the metadata legend, not extra observations.
  const spectra = plot.traces.filter(
    (trace) =>
      !(trace.x.length === 1 && trace.x[0] === null && trace.y.length === 1 && trace.y[0] === null),
  );
  assertIdentity(
    spectra.map((trace) => trace.name),
    heldOut,
  );
  assertMatrix(
    spectra.map((trace) => trace.y),
    split.X_test.data,
  );
  await closeDialog(page);
  const comparison = result.results.eval_1.comparison.data;
  assertIdentity(
    comparison.map((row: { sample: string }) => row.sample),
    heldOut,
  );
  const reference = heldOut.map((label: string) => expected.target[expected.labels.indexOf(label)]);
  assertMatrix(
    comparison.map((row: { reference: number; predicted: number }) => [
      row.reference,
      row.predicted,
    ]),
    reference.map((value: number) => [value, value]),
    1e-8,
  );
  expect(result.results.eval_1.default.n_samples).toBe(heldOut.length);
  // Synthetic response is an exact linear combination, not a provider benchmark.
  expect(result.results.eval_1.default.r2).toBeCloseTo(1, 8);
  await page.goto(`/runs/${result.run_id}?project=${dataset.project.id}&section=inspect&view=summary`);
  await expect(page.locator(".workspace-page-role")).toHaveText("Development");
  const summary = page.getByRole("region", { name: "Model summary" }).first();
  await expect(summary).toContainText(`Development test split: ${heldOut.length} test samples with retained evaluation.`);
  await expect(summary).not.toContainText("Held-out evaluation:");
  const figures = page.getByRole("region", { name: "Moisture retained predictions" });
  await expect(figures.getByRole("figure", { name: "Predicted versus reference" })).toBeVisible();
  await expect(figures.getByRole("figure", { name: "Residuals by sample" })).toBeVisible();
  const rows = await figures.getByRole("region", { name: "Largest residuals" }).locator("tbody tr td:first-child").allTextContents();
  const largest = [...comparison].sort((a, b) => Math.abs(b.residual) - Math.abs(a.residual)).slice(0, 4);
  expect(rows).toEqual(largest.map(row => row.sample));
  await page.goto(
    `/report?workflow=${workflow.id}&run=${result.run_id}&project=${dataset.project.id}`,
  );
  const body = page.frameLocator('iframe[title="Report preview"]').locator("body");
  await assertRegressionReport(page, {
    training: train.length,
    heldOut: csv.length - 1,
    rmse: result.results.eval_1.default.rmse,
  });
  await expect(body).toContainText("Moisture");
  await expect(body).toContainText("wt %");
  await expect(body).not.toContainText("[object Object]");
  const preview = await page.locator('iframe[title="Report preview"]').getAttribute("srcdoc");
  const downloaded = page.waitForEvent("download");
  const savedExport = page.waitForResponse(response =>
    response.request().method() === "POST" && response.url().endsWith(`/projects/${dataset.project.id}/report-exports`),
  );
  await page.getByRole("button", { name: "Other formats", exact: true }).click();
  await page.getByRole("menuitem", { name: "HTML Report" }).click();
  expect(await readFile((await (await downloaded).path())!, "utf8")).toBe(preview);
  expect((await savedExport).status()).toBe(201);
  await page.goto(`/report?project=${dataset.project.id}&section=exports`);
  const recentExports = page.getByRole("region", { name: "Recent exports" });
  await expect(recentExports).toContainText("HTML");
  await expect(recentExports).toContainText(`Run #${result.run_id}`);
  await page.reload();
  await expect(recentExports).toContainText(`Run #${result.run_id}`);
});

test("Development PLS summary plots only saved training-fold predictions", async ({ request, page }) => {
  const dataset = await createDataset(request, "moisture-nir", undefined, "Development PLS");
  const selection = await request.put(`/api/v1/experiments/${dataset.experiment.id}/analysis-selection`, {
    data: { selected_target: "Moisture", target_type: "continuous" },
  });
  expect(selection.ok(), await selection.text()).toBeTruthy();

  const workflow = await instantiate(request, dataset, "pls_calibration");
  const response = await request.get(`/api/v1/workflows/${workflow.id}`);
  expect(response.ok(), await response.text()).toBeTruthy();
  const graph = await response.json();
  const trainingPorts: Record<string, string> = { X_test: "X_train", y_test: "y_train" };
  const saved = await request.put(`/api/v1/workflows/${workflow.id}`, {
    data: {
      nodes: graph.nodes,
      edges: graph.edges.map((edge: { from_node_id: string; from_output: string }) => edge.from_node_id === "partition_1"
        ? { ...edge, from_output: trainingPorts[edge.from_output] ?? edge.from_output }
        : edge),
    },
  });
  expect(saved.ok(), await saved.text()).toBeTruthy();

  const result = await runWorkflow(page, workflow, dataset.project);
  const train = result.results.partition_1.X_train.y_axis.labels;
  const comparison = result.results.model_1.component_curve.cross_validation.selected_comparison.comparison;
  assertIdentity(comparison.data.map((row: { sample: string }) => row.sample), train);
  expect(comparison.metadata.role).toBe("cross_validation");
  expect(result.results.eval_1.default.population_authority.role).toBe("calibration");

  await page.goto(`/runs/${result.run_id}?project=${dataset.project.id}&section=inspect&view=summary`);
  const figures = page.getByRole("region", { name: "Moisture retained predictions" });
  await expect(figures.getByRole("figure", { name: "Predicted versus reference" })).toBeVisible();
  await expect(figures.getByRole("figure", { name: "Error versus latent variables" })).toBeVisible();
  await expect(figures.getByRole("region", { name: "Method chain" })).toBeVisible();
  await expect(figures.getByRole("region", { name: "Largest CV residuals" }).locator("tbody tr")).toHaveCount(4);
  await page.reload();
  await expect(figures.getByRole("figure", { name: "Predicted versus reference" })).toBeVisible();
});
