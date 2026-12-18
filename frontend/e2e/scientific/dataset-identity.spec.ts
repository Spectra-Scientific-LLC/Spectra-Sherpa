import { test, expect, type APIRequestContext, type Locator, type Page } from "@playwright/test";
import { EXECUTION_TIMEOUT_MS } from "./journeys";

// v0.7.8 could plot one dataset and send another to the workflow. Sizes differ,
// so every surface can be checked against the source it claims to show.
const SAMPLES = { iris: 150, wine: 178 };
type Name = keyof typeof SAMPLES;

async function projectWithBoth(request: APIRequestContext, label: string) {
  const post = async (path: string, data: object) => {
    const response = await request.post(`/api/v1/${path}`, { data });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response.json();
  };
  const project = await post("projects", { name: `Dataset identity — ${label}` });
  const ids = {} as Record<Name, number>;
  for (const name of Object.keys(SAMPLES) as Name[]) {
    const experiment = await post("experiments", { name, project_id: project.id });
    await post(`experiments/${experiment.id}/import-reference`, { datasets: [{ source: "sklearn", name }] });
    ids[name] = experiment.id;
  }
  return { project, ids };
}

const preview = (page: Page, name: Name) => page.getByRole("checkbox", { name: `Preview ${name}`, exact: true });
const build = (page: Page) => page.getByRole("button", { name: "Build workflow", exact: true });

async function plottedSamples(canvas: Locator): Promise<number> {
  return canvas.evaluate(el => {
    const traces = (el as HTMLElement & { data: Array<{ type?: string; x?: ArrayLike<number>; dimensions?: Array<{ values: ArrayLike<number> }> }> }).data;
    const splom = traces.filter(trace => trace.dimensions);
    const parts = splom.length
      ? splom.map(trace => trace.dimensions![0].values.length)
      : traces.filter(trace => trace.type === "histogram").map(trace => trace.x!.length);
    return parts.reduce((total, count) => total + count, 0);
  });
}

async function expectShown(page: Page, name: Name) {
  await expect(page.getByRole("heading", { name, exact: true, level: 1 })).toBeVisible();
  await expect(preview(page, name)).toBeChecked();
  const canvas = page.locator(".plotly-canvas").first();
  await expect(canvas.locator(".main-svg").first()).toBeVisible();
  // The scatter matrix repeats its samples once per panel.
  await expect.poll(async () => (await plottedSamples(canvas)) % SAMPLES[name]).toBe(0);
  expect(await plottedSamples(canvas)).toBeGreaterThan(0);
}

test("the plotted dataset is the one the workflow and saved run use @smoke", async ({ page, request }) => {
  const { project, ids } = await projectWithBoth(request, "handoff");
  await page.goto(`/data?project=${project.id}&section=my-dataset&experiment=${ids.iris}`);
  await expectShown(page, "iris");

  // Compare both, then keep only wine. Iris was active and must not be sent.
  await preview(page, "wine").click();
  await expect(preview(page, "wine")).toBeChecked();
  await preview(page, "iris").click();
  await expectShown(page, "wine");
  await page.reload();
  await expectShown(page, "wine");

  await expect(build(page)).toBeEnabled();
  await build(page).click();
  const starters = page.getByRole("dialog");
  await expect(starters).toContainText("wine");
  const created = page.waitForResponse(r => /\/workflow-templates\/\d+\/instantiate$/.test(r.url()));
  await starters.locator("*").filter({ has: page.getByText("PCA Exploration & Outlier Diagnostics", { exact: true }) })
    .filter({ has: page.getByRole("button", { name: "Use Current Data" }) }).last()
    .getByRole("button", { name: "Use Current Data" }).click();
  const workflow = await (await created).json();

  const executed = page.waitForResponse(
    r => r.url().endsWith(`/workflows/${workflow.id}/execute`) && r.request().method() === "POST",
    { timeout: EXECUTION_TIMEOUT_MS },
  );
  await page.getByRole("button", { name: /^Run(?:\s|$)/ }).first().click();
  const run = await (await executed).json();
  expect(run.status, run.error).toBe("completed");

  const saved = await (await request.get(`/api/v1/workflows/${workflow.id}`)).json();
  const source = saved.nodes.find((node: { node_id: string }) => node.node_id === "data_1");
  expect(source.parameters.experiment_id).toBe(ids.wine);

  // The run's own record, which the read-only AI connection also reports.
  const retained = await (await request.get(`/api/v1/runs/${run.run_id}?project_id=${project.id}`)).json();
  expect(retained.params_snapshot.data_1.experiment_id).toBe(ids.wine);
  expect(retained.results_summary.data_1.default.shape[0]).toBe(SAMPLES.wine);
});

test("nothing is sent to a workflow while no dataset is previewed @smoke", async ({ page, request }) => {
  const { project, ids } = await projectWithBoth(request, "cleared");
  await page.goto(`/data?project=${project.id}&section=my-dataset&experiment=${ids.iris}`);
  await expectShown(page, "iris");
  await preview(page, "iris").click();
  await expect(build(page)).toBeDisabled();
  await expect(build(page)).toHaveAttribute("title", "Preview iris to build a workflow from it.");
  await preview(page, "iris").click();
  await expect(build(page)).toBeEnabled();
});
