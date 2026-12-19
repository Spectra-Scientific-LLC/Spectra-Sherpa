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

test("Starter and catalog datasets keep distinct names and sources after reload", async ({ page, request }) => {
  const button = (name: string) => page.getByRole("button", { name, exact: true }).first();
  test.setTimeout(210_000);
  const walnut = "Walnut moisture";
  const anton = "Bioprocess analytes · Anton Paar 532 nm";
  const checkbox = (name: string) => page.getByRole("checkbox", { name: "Preview " + name, exact: true }).first();
  const importReference = async () => {
    const imported = page.waitForResponse(response =>
      response.request().method() === "POST" && /\/experiments\/\d+\/import-reference$/.test(response.url()),
    );
    await button("Add to My Dataset").click();
    const response = await imported;
    expect(response.status()).toBe(201);
  };
  const shown = async (name: string, shape: RegExp) => {
    // The heading follows catalog refresh and matrix construction on large datasets.
    await expect(page.getByRole("heading", { name, exact: true, level: 1 })).toBeVisible({ timeout: 60_000 });
    await expect(checkbox(name)).toBeChecked();
    await expect(page.getByText(shape).first()).toBeVisible();
    await expect(page.locator(".js-plotly-plot:visible").first()).toBeVisible();
  };
  await page.goto("/dashboard#starter");
  await expect(page.getByRole("heading", { name: "Starter", level: 1 })).toBeVisible();
  if (await button("Expand navigation").isVisible()) await button("Expand navigation").click();
  await button("My Project").click();
  await button("New Analysis").click();
  const dialog = page.getByRole("dialog").last();
  await dialog.locator("input:visible").first().fill("Mixed Starter and catalog");
  await dialog.getByText("Choose dataset", { exact: true }).click();
  const search = page.getByLabel("Search datasets", { exact: true });
  await search.fill("Lange");
  const options = page.locator(".p-dropdown-panel:visible [role=option]");
  // Twelve provider credits plus a coauthor. A URL containing "melanges" is unrelated.
  await expect(options).toHaveCount(13);
  await expect(options.filter({ hasText: "Bioprocess analytes" })).toHaveCount(8);
  await expect(options.filter({ hasText: "Olive sunflower" })).toHaveCount(0);
  await search.fill("Lange 2025 Anton 532");
  await expect(options).toHaveCount(1);
  await expect(options).toContainText("Anton Paar 532");
  await search.fill("Walnut");
  await page.getByRole("option", { name: /Walnut moisture/ }).click();
  await dialog.getByText("PLS Regression Calibration", { exact: true }).first()
    .locator("xpath=ancestor::*[.//button][1]").getByText("Start", { exact: true }).click();
  await importReference();
  await shown(walnut, /136 samples · 860 points/);
  const walnutId = Number(new URL(page.url()).searchParams.get("experiment"));
  expect(walnutId).toBeGreaterThan(0);

  if (await button("Expand navigation").isVisible()) await button("Expand navigation").click();
  await button("Example datasets").click();
  const catalogSearch = page.getByPlaceholder("Name, provider, or target");
  await catalogSearch.fill("Lange");
  await expect(page.locator(".ref-dataset-item:visible")).toHaveCount(13);
  await catalogSearch.fill("2025 Lange 532 Anton");
  await expect(page.locator(".ref-dataset-item:visible")).toHaveCount(1);
  await page.locator(".ref-dataset-item:visible").filter({ hasText: "Anton Paar 532" }).first()
    .locator(".ref-ds-label").click();
  await importReference();
  await shown(anton, /270 samples · 1,601 points/);
  await page.reload();
  await shown(anton, /270 samples · 1,601 points/);
  expect(Number(new URL(page.url()).searchParams.get("experiment"))).not.toBe(walnutId);
  await checkbox(walnut).check();
  await checkbox(anton).uncheck();
  await shown(walnut, /136 samples · 860 points/);
  await expect(page).toHaveURL(new RegExp("experiment=" + walnutId + "(&|$)"));
  await build(page).click();
  await expect(page.getByText("Pending: " + walnut, { exact: true })).toBeVisible();
  await button("Analysis Starter").click();
  const starters = page.getByRole("dialog").last();
  await expect(starters).toContainText(walnut);
  const created = page.waitForResponse(r => /\/workflow-templates\/\d+\/instantiate$/.test(r.url()));
  await starters.getByRole("listitem").filter({ hasText: "PLS Regression Calibration" })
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
  const project = new URL(page.url()).searchParams.get("project_id");
  expect(project).toBeTruthy();
  const retained = await (await request.get(`/api/v1/runs/${run.run_id}?project_id=${project}`)).json();
  expect(retained.params_snapshot.data_1.experiment_id).toBe(walnutId);
  expect(retained.results_summary.data_1.default.shape).toEqual([136, 860]);
  const evidence = await (await request.get(`/api/v1/runs/${run.run_id}/evidence?project_id=${project}`)).json();
  const population = evidence.population_summary.sources.find((source: { node_id: string }) => source.node_id === "data_1");
  expect(population).toMatchObject({ availability: "available", source_count: 136, active_count: 136, excluded_count: 0 });
  expect(population.source_digest).toMatch(/^[a-f0-9]{64}$/);
});

// The provider search, job and spectra are synthetic. Use the real import, storage and plot.
test("HITRAN basket replaces the prior dataset preview after import and reload", async ({ page, request }) => {
  const { project, ids } = await projectWithBoth(request, "library");
  const name = "Synthetic CO2 selection";
  const axis = Array.from({ length: 1501 }, (_, i) => 2250 + i / 10);
  await page.route("**/synthesis/search?*", route => route.fulfill({ json: {
    components: [{ id: "hitran:2", name: "Carbon dioxide", formula: "CO2" }],
  } }));
  const temperatures: number[] = [];
  const spectrum = (peak: number) => ({
    component_id: "hitran:2", source: "hitran", name: "Carbon dioxide",
    wavenumber: axis, intensity: axis.map(x => 1e-22 * Math.exp(-((x - peak) ** 2))),
    y_quantity: "cross_section", y_units: "cm^2 molecule^-1", resolution_cm1: 0.1, apodization: "Voigt",
  });
  await page.route("**/synthesis/spectrum/load", route => {
    const temperature = route.request().postDataJSON().temperature_k;
    temperatures.push(temperature);
    return route.fulfill({ json: temperature === 293
      ? { queued: true, job_id: 77001 }
      : { queued: false, spectrum: spectrum(2320) } });
  });
  await page.route("**/jobs/77001", route => route.fulfill({ json: { status: "completed", progress: 100 } }));
  await page.route("**/synthesis/spectrum?*", route => route.fulfill({ json: spectrum(2350) }));
  await page.goto(`/data?project=${project.id}&section=my-dataset&experiment=${ids.iris}`);
  await expectShown(page, "iris");
  const expand = page.getByRole("button", { name: "Expand navigation", exact: true });
  if (await expand.isVisible()) await expand.click();
  await page.getByRole("button", { name: "Import", exact: true }).first().click();
  await page.getByRole("radio", { name: "Spectral library" }).click();
  await page.locator(".library-source-field .p-dropdown").click();
  await page.getByRole("option", { name: "HITRAN Line-by-Line" }).click();
  await page.locator("#library-wmin").fill("2250");
  await page.locator("#library-wmax").fill("2400");
  await page.getByPlaceholder("Search HITRAN species...").fill("CO2");
  await page.getByPlaceholder("Search HITRAN species...").press("Enter");
  await page.locator('[data-action="library_load_spectrum"]').first().click();
  await page.locator('[data-action="library_add_to_basket"]').first().click();
  // A second preview of CO2 must not replace the accepted 293 K spectrum.
  await page.locator("#library-temperature").fill("310");
  await page.locator("#library-temperature").press("Tab");
  const load = page.locator('[data-action="library_load_spectrum"]').first();
  await expect(load).toHaveText("Load spectrum");
  await load.click();
  await expect(load).toHaveText("Preview");
  expect(temperatures).toEqual([293, 310]);
  await page.locator("#library-dataset-name").fill(name);
  await page.getByRole("button", { name: "Add to My Dataset", exact: true }).first().click();
  for (const reload of [false, true]) {
    if (reload) await page.reload();
    await expect(page.getByRole("heading", { level: 1, name, exact: true })).toBeVisible();
    await expect(page.getByRole("checkbox", { name: "Preview " + name, exact: true }).first()).toBeChecked();
    await expect(preview(page, "iris")).not.toBeChecked();
    // A spectral plot may reverse the point order. Compare the complete axis
    // and its paired peak, so reversing only the x coordinates cannot pass.
    await expect.poll(() => page.locator(".plotly-canvas:visible").first().evaluate(el => {
      const trace = (el as HTMLElement & { data?: { x: number[]; y: number[] }[] }).data?.[0];
      if (!trace?.x || !trace.y) return null;
      const x = Array.from(trace.x);
      const peak = x[trace.y.indexOf(Math.max(...trace.y))];
      return { axis: x[0] > x[x.length - 1] ? x.reverse() : x, peak };
    })).toEqual({ axis, peak: 2350 });
  }
});
