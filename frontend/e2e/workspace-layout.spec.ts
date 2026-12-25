import { test, expect } from "@playwright/test";

// Run against an isolated local-mode backend serving the built frontend.
// Retained-run fixtures test navigation/layout without executing or changing user science.
const project = { id: 1, name: "Corn calibration", description: "Layout validation", metadata: {},
  experiments: [], workflows: [], models: [], scripts: [], children: [], advisor_channels: [], data_sources: [],
  experiment_count: 0, workflow_count: 1, model_count: 0, script_count: 0, children_count: 0,
  updated_at: new Date(Date.now() - 86_400_000).toISOString(), created_at: "2026-09-01T12:00:00Z" };
const run = { id: 42, project_id: 1, workflow_id: 7, name: "Corn PLS calibration", status: "completed",
  run_kind: "training", executed_at: "2026-10-02T12:00:00Z", labels: [], results_summary: {}, node_statuses: {},
  params_snapshot: {}, diagnostics: {}, produced_artifact_uids: [], attempted_artifact_uids: [], succeeded_artifact_uids: [] };
const secondRun = { ...run, id: 43, name: "Corn PLS repeat" };

test.beforeEach(async ({ page }) => {
  await page.route("**/api/v1/**", async route => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace("/api/v1", "");
    let data: unknown;
    if (path === "/projects") data = url.searchParams.get("archived") === "true" ? [{ ...project, id: 2, name: "Archived calibration" }] : [project];
    else if (path === "/projects/1") data = project;
    else if (path === "/runs") data = { runs: [run, secondRun], total: 2 };
    else if (path === "/runs/compare") data = {
      runs: [run, secondRun], metric_keys: [], diff: {}, rankable_metric_keys: [],
      result_pairs: [{ left_run_id: 42, right_run_id: 43, kind: "out_of_fold_evaluation",
        state: "ambiguous", requires_pairing: true, left: [], right: [], reason: "Multiple results" }],
    };
    else if (path === "/starter") data = {
      is_first_run: false, suggested_goal: "Smooth my spectra", last_goal: null, examples: [],
      model_planning_available: false,
    };
    else if (path === "/models") data = [];
    else if (path === "/experiments") data = [];
    else if (path === "/runs/42/evidence") data = {
      run, notes: "Retained calibration record", integrity_hash: "saved-workflow-revision", node_statuses: {},
      environment_snapshot: { python: "3.11.14", backend_build_commit: "recorded-build", packages: { numpy: "1.26.4" } },
      evidence: { qualification: "incomplete", outputs: { __workflow__: { definition: { state: "exact", storage: "file" } } } },
      evidence_gaps: [{ node_id: "pls", output: "scores", state: "missing", category: "storage_limit",
        reason: "Scores not retained", recovery: "Re-run the saved workflow to retain scores" }],
    };
    else if (path === "/runs/42/outputs/__workflow__/definition") data = { value: { schema_version: 1, nodes: [], edges: [] } };
    if (data !== undefined) return route.fulfill({ json: data });
    return route.continue();
  });
});

test("Dashboard, Data and Runs preserve workspace flow", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/dashboard");
  const dashboard = page.locator(".simplified-dashboard");
  const sidebar = page.getByRole("navigation", { name: "Workspace navigation" });
  const sections = (workspace: string) => sidebar.getByRole("list", { name: workspace + " sections" });
  const section = (workspace: string, name: string) =>
    sections(workspace).getByRole("button", { name, exact: true });
  const archive = section("Dashboard", "Archive");
  await expect(sections("Dashboard").getByRole("button")).toHaveText(["Starter", "My Project", "Archive"]);
  await expect(dashboard.getByRole("heading", { level: 1 })).toHaveText("Projects");
  const actions = dashboard.locator(".workspace-header");
  await expect(actions.getByRole("button", { name: "New Analysis", exact: true })).toBeVisible();
  await expect(dashboard.locator(".workspace-context")).toHaveCount(0);
  await archive.click();
  await expect(page).toHaveURL(/#archive$/);
  await expect(dashboard.getByText("Archived calibration", { exact: true })).toBeVisible();
  await page.reload();
  await expect(archive).toHaveAttribute("aria-current", "true");

  await page.goto("/data?project=1");
  const dataset = section("Data", "My Dataset");
  await expect(dataset).toBeVisible();
  await expect(dataset).toHaveAttribute("aria-current", "true");
  await expect(page.getByRole("heading", { name: "My Dataset", exact: true })).toBeVisible();

  await page.goto("/runs?project=1&tab=run_history");
  const runs = page.locator(".models-content");
  const history = section("Runs", "History");
  const inspect = section("Runs", "Inspect");
  const runLink = runs.getByRole("button", { name: `${run.name} · Run #${run.id}`, exact: true });
  const title = runs.getByRole("heading", { name: run.name, level: 1 });
  const menu = runs.getByRole("button", { name: "Actions", exact: true });
  await expect(sections("Runs").getByRole("button")).toHaveText(["History", "Inspect", "Compare", "Models", "Batch"]);
  await expect(history).toHaveAttribute("aria-current", "true");
  await runLink.click();
  await expect(page).toHaveURL(/\/runs\/42\?/);
  await expect(inspect).toHaveAttribute("aria-current", "true");
  await expect(title).toBeVisible();
  await menu.click();
  await expect(page.getByRole("menuitem", { name: "History" })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: "Workflow" })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: "Export" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(runs.getByRole("region", { name: "Incomplete durable evidence" })).toContainText("Scores not retained");
  const rename = runs.getByText("Rename run", { exact: true });
  const expectNameRow = async () => {
    await rename.click();
    const label = runs.getByText("Run name", { exact: true });
    const input = runs.getByRole("textbox", { name: "Run name", exact: true });
    await expect(input).toBeVisible();
    const a = await label.boundingBox();
    const b = await input.boundingBox();
    expect(b!.x - a!.x - a!.width).toBeGreaterThanOrEqual(8);
    expect(Math.abs(a!.y + a!.height / 2 - b!.y - b!.height / 2)).toBeLessThan(2);
  };
  await expectNameRow();
  await page.screenshot({ path: test.info().outputPath("inspect-desktop.png"), fullPage: true });
  await rename.click();
  await history.click();
  await expect(page).toHaveURL(/\/runs\?/);
  await expect(runLink).toBeVisible();
  await inspect.click();
  await expect(title).toBeVisible();
  await page.reload();
  await expect(inspect).toHaveAttribute("aria-current", "true");
  await menu.click();
  await page.getByRole("menuitem", { name: "History" }).click();
  await expect(history).toHaveAttribute("aria-current", "true");
  await page.goBack();
  await expect(inspect).toHaveAttribute("aria-current", "true");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(title).toBeVisible();
  await expectNameRow();
  const overflow = await runs.locator(".run-detail").evaluate(node => {
    const right = node.getBoundingClientRect().right;
    return [...node.querySelectorAll('*')].filter(child => child.getBoundingClientRect().right > right + 1)
      .map(child => ({ tag: child.tagName, class: child.className, text: child.textContent?.slice(0, 60) }));
  });
  expect(overflow).toEqual([]);
  await runs.locator('.run-detail').screenshot({ path: test.info().outputPath("inspect-mobile.png") });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await history.click();
  await runs.getByRole('row').filter({ hasText: run.name }).getByRole('checkbox').check();
  await runs.getByRole('row').filter({ hasText: secondRun.name }).getByRole('checkbox').check();
  await page.locator('.workspace-page-header').getByRole('button', { name: 'Compare 2 runs', exact: true }).click();
  await expect(section("Runs", "Compare")).toHaveAttribute('aria-current', 'true');
  const comparison = runs.getByRole("table").filter({
    has: page.getByRole("columnheader", { name: "Measure", exact: true }),
  });
  await expect(comparison).toBeVisible();
  for (const record of [run, secondRun]) {
    await expect(comparison.getByRole("columnheader", { name: record.name })).toBeVisible();
  }
  await expect(runs.getByText('Result pairing', { exact: true })).toHaveCount(0);
  await expect(runs.locator('.result-correspondence')).toHaveCount(0);
  await expect(runs.getByRole("status").filter({ hasText: "Differences are arithmetic only" })).toContainText('ranking requires matching evaluation evidence');
  expect(errors).toEqual([]);
});

test("Projects keeps header spacing above search on desktop and narrow screens", async ({ page }) => {
  await page.goto("/dashboard");
  const header = page.locator(".simplified-dashboard .workspace-page-header");
  const search = page.locator(".simplified-dashboard").getByPlaceholder("Search", { exact: true });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(header).toBeVisible();
    await expect(search).toBeVisible();
    await expect.poll(async () => {
      const top = await header.boundingBox();
      const field = await search.boundingBox();
      return field && top ? field.y - top.y - top.height : 0;
    }).toBeGreaterThanOrEqual(12);
  }
});

test("Run filters keep each label beside its control at both widths", async ({ page }) => {
  await page.goto("/runs?project=1&tab=run_history");
  const role = page.locator(".run-kind-filter");
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(role).toBeVisible();
    // Measure the same frame after the responsive sidebar has settled.
    await expect(async () => {
      const { gap, misalignment, clipped } = await role.evaluate(el => {
        const label = el.querySelector("label")!.getBoundingClientRect();
        const dropdown = el.querySelector(".p-dropdown")!.getBoundingClientRect();
        const value = el.querySelector(".p-dropdown-label")!;
        return {
          gap: dropdown.left - label.right,
          misalignment: Math.abs(dropdown.y + dropdown.height / 2 - label.y - label.height / 2),
          clipped: value.scrollWidth > value.clientWidth + 1,
        };
      });
      expect(gap).toBeCloseTo(12, 0);
      expect(misalignment).toBeLessThan(2);
      expect(clipped).toBe(false);
    }).toPass({ timeout: 3000 });
    await role.locator(".p-dropdown").click();
    const name = width === 1440 ? "Data" : "All";
    await page.getByRole("option", { name, exact: true }).click();
    await expect(role).toContainText(name);
    const trainingRun = page.getByRole("button", { name: `${run.name} · Run #${run.id}`, exact: true });
    await expect(trainingRun).toBeVisible({ visible: name === "All" });
  }
});

test("New Analysis keeps project and dataset controls beside their labels on reopen", async ({ page }) => {
  await page.goto("/dashboard");
  const dialog = page.getByRole("dialog", { name: "New Analysis" });
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.getByRole("button", { name: "New Analysis", exact: true }).click();
    const projectName = dialog.getByRole("textbox", { name: "Project name", exact: true });
    await expect(projectName).toHaveValue("");
    await projectName.fill("Iris calibration with independent validation");
    for (const id of ["new-analysis-project-name", "analysis-dataset"]) {
      const label = dialog.locator(`label[for="${id}"]`);
      const control = dialog.locator(`label[for="${id}"] + *`);
      await expect(control).toBeVisible();
      await expect.poll(async () => {
        const a = await label.boundingBox();
        const b = await control.boundingBox();
        return a && b ? Math.round(b.x - a.x - a.width) : null;
      }).toBe(12);
    }
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  }
});
