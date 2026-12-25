import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";
import { fetchTemplateCatalog } from "../../src/composables/useTemplateProvenanceFilter";
import { runWorkflow } from "./journeys";

// One saved run, read from the Run page, the HTML report file and the full JSON file.
// The sheet is edited and the dataset and both models are deleted first, so only the
// saved run can supply the values. scripts/qualify_run_recovery.py compares the same
// saved values with the AI connection, which this offline server does not allow.
test("the Run page, HTML report and full JSON give the same saved results @smoke", async ({ page, request }) => {
  test.setTimeout(240_000);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- response shapes are checked by the assertions below.
  const json = async (response: Awaited<ReturnType<typeof request.get>>): Promise<any> => {
    expect(response.ok(), await response.text()).toBe(true);
    return response.json();
  };
  const project = await json(await request.post("/api/v1/projects", { data: { name: "Export consistency" } }));
  const catalog = await fetchTemplateCatalog<{ id: number; slug: string }>(async params => ({
    data: await json(await request.get("/api/v1/workflow-templates", { params })),
  }));
  const starter = catalog.templates.find(item => item.slug === "pub-peng-2021-walnut-moisture")!;
  const workflow = await json(await request.post(`/api/v1/workflow-templates/${starter.id}/instantiate`, {
    data: { workflow_name: "Two models", project_id: project.id, launch_mode: "example" },
  }));
  const sheet = await json(await request.get(`/api/v1/workflows/${workflow.id}`));
  const node = (node_id: string, node_type: string, parameters: object, label = node_id) =>
    ({ node_id, node_type, label, parameters, position_x: 0, position_y: 0 });
  const edge = (from_node_id: string, from_output: string, to_node_id: string, to_input: string) =>
    ({ from_node_id, from_output, to_node_id, to_input });
  const branches = [
    { key: "snv", kind: "preprocess.normalize", params: { method: "snv" }, components: 3 },
    { key: "msc", kind: "preprocess.msc", params: { reference_method: "mean" }, components: 5 },
  ];
  const nodes = [
    sheet.nodes.find((item: { node_id: string }) => item.node_id === "data_1"),
    node("split", "data.train_test_split", { split_method: "random", test_size: 0.25, random_seed: 42 }),
  ];
  const edges = [edge("data_1", "default", "split", "X")];
  for (const { key, kind, params, components } of branches) {
    nodes.push(
      node(`${key}_train`, kind, params), node(`${key}_test`, kind, params),
      node(`${key}_fit`, "model.fitted_pls", { n_components: components, scale: false }, `${key} model`),
      node(`${key}_predict`, "model.predict_regression", {}),
      node(`${key}_score`, "diagnostics.labeled_regression_evaluator", {}, `${key} score`),
    );
    edges.push(
      edge("split", "X_train", `${key}_train`, "default"), edge("split", "X_test", `${key}_test`, "default"),
      edge(`${key}_train`, "default", `${key}_fit`, "default"), edge("split", "y_train", `${key}_fit`, "y"),
      edge(`${key}_test`, "default", `${key}_predict`, "default"),
      edge(`${key}_fit`, "fitted_state", `${key}_predict`, "fitted_state"),
      edge(`${key}_predict`, "default", `${key}_score`, "default"),
      edge("split", "y_test", `${key}_score`, "y_true"), edge("split", "X_test", `${key}_score`, "sample_context"),
    );
    if (key === "msc") {
      edges.push(edge("split", "X_train", "msc_train", "reference"), edge("split", "X_train", "msc_test", "reference"));
    }
  }
  await json(await request.put(`/api/v1/workflows/${workflow.id}`, { data: { nodes, edges } }));
  const run = await runWorkflow(page, workflow, project);
  const edited = nodes.map(item => item.node_id === "snv_fit" ? { ...item, parameters: { ...item.parameters, n_components: 7 } } : item);
  await json(await request.put(`/api/v1/workflows/${workflow.id}`, { data: { nodes: edited, edges } }));
  const detail = await json(await request.get(`/api/v1/projects/${project.id}`));
  expect(detail.experiments.length).toBeGreaterThan(0);
  for (const dataset of detail.experiments) expect((await request.delete(`/api/v1/experiments/${dataset.id}`)).ok()).toBe(true);
  const evidence = await json(await request.get(`/api/v1/runs/${run.run_id}/evidence?project_id=${project.id}`));
  expect(evidence.fitted_models).toHaveLength(2);
  for (const model of evidence.fitted_models) expect((await request.delete(`/api/v1/models/${model.model_id}`)).ok()).toBe(true);

  const saved: Record<string, { rmse: number; n_samples: number; units: string }> = {};
  for (const { key } of branches) {
    const output = await json(await request.get(`/api/v1/runs/${run.run_id}/outputs/${key}_score/comparison?project_id=${project.id}`));
    const target = output.value.statistics.targets[0];
    saved[key] = { rmse: target.metrics.rmse, n_samples: target.metrics.n_samples, units: output.value.metadata.target_units };
  }
  expect(saved.msc.rmse).toBeLessThan(saved.snv.rmse);

  await page.goto(`/runs/${run.run_id}?project=${project.id}&tab=inspect&view=summary`);
  const rows = page.locator(".run-models tbody tr");
  await expect(rows).toHaveCount(2);
  for (const { key } of branches) {
    const row = rows.filter({ hasText: `${key} model` });
    await expect(row).toContainText(`${saved[key].rmse.toPrecision(4)} ${saved[key].units}`);
    await expect(row).toContainText(String(saved[key].n_samples));
  }

  await page.goto(`/report?workflow=${workflow.id}&run=${run.run_id}&project=${project.id}`);
  await expect(page.frameLocator('iframe[title="Report preview"]').getByText(`#${run.run_id} — completed`, { exact: true })).toBeVisible();
  const files: Record<string, string> = {};
  for (const name of ["HTML Report", "JSON Data (full evidence)"]) {
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export", exact: true }).click();
    await page.getByRole("menuitem", { name, exact: true }).click();
    files[name] = await readFile((await (await download).path())!, "utf8");
  }
  const exported = JSON.parse(files["JSON Data (full evidence)"]).runs[0];
  const results = exported.validation_summary.regression_results;

  // Open the file itself, away from the application.
  const report = await page.context().newPage();
  await report.setContent(files["HTML Report"]);
  expect(files["HTML Report"]).not.toContain("Matches the active sheet");
  for (const { key, components } of branches) {
    const held = (list: { node_id: string; role: string; metrics: { rmse: number; n_samples: number } }[]) =>
      list.filter(item => item.node_id === `${key}_score` && item.role === "held_out_test");
    expect(held(results)).toHaveLength(1);
    expect(held(results)[0].metrics.rmse).toBe(saved[key].rmse);
    const row = report.locator("tr", { hasText: `${key}_score / comparison` });
    await expect(row).toHaveCount(1);
    await expect(row).toContainText(`RMSEP (${saved[key].units}): ${saved[key].rmse.toPrecision(4)}`);
    await expect(row.locator("td").nth(1)).toHaveText(String(saved[key].n_samples));
    await expect(report.locator("tr", { hasText: `PLS latent components (${key} model)` })).toContainText(`${components} fitted`);
    // The settings that ran, not the later edit.
    expect(exported.params_snapshot[`${key}_fit`].n_components).toBe(components);
    const fitted = exported.saved_definition.nodes.find((item: { node_id: string }) => item.node_id === `${key}_fit`);
    expect(fitted.parameters.n_components).toBe(components);
  }
  await report.close();
});
