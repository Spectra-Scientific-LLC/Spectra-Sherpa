import { test, expect, type Locator } from "@playwright/test";
import { createDataset, instantiate, runWorkflow } from "./journeys";

test("new measured tables use Settings format and large plates have one keyboard entry", async ({ page, request }) => {
  const dataset = await createDataset(request, "Plate preference", { source: "sklearn", name: "iris" });
  const preferences = await request.put("/api/v1/acquisition-preferences", { data: { default_plate_format_id: "plate-1536" } });
  expect(preferences.ok(), await preferences.text()).toBeTruthy();
  await page.goto(`/data?project=${dataset.project.id}&experimentId=${dataset.experiment.id}&fileId=${dataset.files[0].id}&tab=my-dataset`);
  await page.getByRole("checkbox", { name: "Preview sklearn_iris.csv", exact: true }).check();
  // Parsed sample-label context is added asynchronously to this file's
  // accessible name. Match the exact basename with its optional description.
  await page.getByRole("button", { name: /^sklearn_iris\.csv(?:\.|$)/ }).click();
  const focused = page.locator(".focused-dataset-details");
  if (await focused.getAttribute("open") === null) await focused.locator(":scope > summary").click();
  await page.getByRole("button", { name: "Edit measured samples", exact: true }).click();
  const editor = page.getByRole("dialog", { name: "Measured samples", exact: true });
  await expect(editor.locator("#plate-format")).toContainText("1536-well plate");
  await expect(editor.locator("#plate-end")).toContainText("AF48");
  await editor.getByRole("button", { name: "Assign", exact: true }).click();
  const plate = editor.locator(".plate-viewport");
  await expect(plate.locator('.well[tabindex="0"]')).toHaveCount(1);
  await plate.locator(".well").first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(plate.locator(".well:focus .well-position")).toHaveText("B01");
  await page.keyboard.press("Control+End");
  await expect(plate.locator(".well:focus .well-position")).toHaveText("D06");
  await expect(plate.locator('.well[tabindex="0"]')).toHaveCount(1);
  await editor.getByRole("button", { name: "Cancel", exact: true }).click();
  await request.put("/api/v1/acquisition-preferences", { data: { default_plate_format_id: "plate-96" } });
});

for (const alias of ["project", "project_id"]) {
  test(`Data ${alias} link yields to explicit project selection across reload and Back`, async ({ page, request }) => {
    const first = await createDataset(request, `Copy first ${alias}`, { source: "sklearn", name: "iris" });
    const second = await createDataset(request, `Copy second ${alias}`, { source: "sklearn", name: "iris" });
    await page.goto(`/data?${alias}=${first.project.id}&tab=upload`);
    await expect(page.locator(".project-value")).toHaveText(first.project.name);
    await expect(page.locator(".workspace-page-header").getByRole("button", { name: "Choose files or ZIP", exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Add scientific files", exact: true })).toHaveCount(0);
    await page.locator(".project-dropdown").click();
    await page.getByRole("option", { name: new RegExp(second.project.name) }).click();
    await expect(page.locator(".project-value")).toHaveText(second.project.name);
    await expect.poll(() => new URL(page.url()).searchParams.has(alias)).toBe(false);
    await page.reload();
    await expect(page.locator(".project-value")).toHaveText(second.project.name);
    await page.getByRole("link", { name: "Documentation", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Documentation", exact: true })).toBeVisible();
    await page.goBack();
    await expect(page.locator(".project-value")).toHaveText(second.project.name);
    await expect.poll(() => new URL(page.url()).searchParams.has(alias)).toBe(false);
  });
}

test("Project Provenance stays with the explicitly selected project", async ({ page, request }) => {
  const first = await createDataset(request, "Provenance first project", { source: "sklearn", name: "iris" });
  const second = await createDataset(request, "Provenance second project", { source: "sklearn", name: "iris" });
  await page.goto(`/project/provenance?project_id=${first.project.id}`);
  await expect(page.locator(".project-value")).toHaveText(first.project.name);
  const verify = page.getByRole("button", { name: "Recheck evidence", exact: true });
  await expect(verify).toBeVisible();
  await page.locator(".project-dropdown").click();
  await page.getByRole("option", { name: second.project.name }).click();
  await expect(page.locator(".project-value")).toHaveText(second.project.name);
  await expect.poll(() => new URL(page.url()).searchParams.get("project")).toBe(String(second.project.id));
  await expect(verify).toBeVisible();
  await page.reload();
  await expect(page.locator(".project-value")).toHaveText(second.project.name);
  await page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("link", { name: "Runs", exact: true }).click();
  await expect.poll(() => new URL(page.url()).searchParams.get("project")).toBe(String(second.project.id));
  await expect(page.locator(".project-value")).toHaveText(second.project.name);
});

test("workspace sections keep actions and context without duplicate introductions", async ({ page, request }, testInfo) => {
  const { project } = await createDataset(request, "Copy layout", { source: "sklearn", name: "iris" });
  for (const [tab, removed] of [
    ["upload", "Add scientific files"], ["import", "Reference Datasets"],
    ["library", "Reference Library"], ["multi-well", "Multi-well experiment"],
    ["synthesis", "FTIR Synthesis"],
  ]) {
    await page.goto(`/data?project=${project.id}&tab=${tab}`);
    await expect(page.getByRole("heading", { name: ({ upload: "Import spectra", import: "Example datasets", library: "Import spectra", "multi-well": "Multi-well acquisition", synthesis: "Synthetic mixtures" } as Record<string, string>)[tab], exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: removed, exact: true })).toHaveCount(0);
    const header = page.locator(".workspace-page-header");
    await expect(header.getByRole("button", { name: "My Dataset", exact: true })).toHaveCount(0);
    await expect(header.getByRole("button", { name: "Workflow", exact: true })).toHaveCount(0);
    if (tab === "upload") {
      await expect(header.getByRole("button", { name: "Choose files or ZIP", exact: true })).toBeVisible();
      await expect(page.getByText("Files, folders or ZIPs.", { exact: true })).toHaveCount(0);
      await testInfo.attach("upload-reduced", { body: await page.screenshot(), contentType: "image/png" });
    }
    if (tab === "library") {
      await header.getByRole("button", { name: "Actions", exact: true }).click();
      await expect(page.getByRole("menuitem", { name: "Library help", exact: true })).toBeVisible();
      await expect(page.getByRole("menuitem", { name: "Loaded files", exact: true })).toBeVisible();
      await page.keyboard.press("Escape");
    }
    if (tab === "synthesis") {
      await expect(header.getByRole("button", { name: "Guide", exact: true })).toHaveCount(0);
    }
    if (tab === "multi-well") {
      await expect(header.locator(".workspace-page-identity")).toContainText("0 wells configured");
      await expect(page.getByRole("button", { name: "Save acquisition plan", exact: true })).toHaveCount(0);
    }
  }
  await page.goto("/runs?tab=batch");
  await expect(page.getByRole("heading", { name: "Batch", exact: true })).toHaveCount(0);
  await expect(page.getByRole("radio", { name: "Apply trained model — no refit" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Run workflow — train/evaluate" })).toBeVisible();
  await page.goto("/runs?tab=inspect");
  await expect(page.getByRole("heading", { name: "Inspect", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open History", exact: true })).toBeVisible();
  const inspect = page.getByRole("region", { name: "Inspect", exact: true }).locator(".workspace-state--page");
  // Inspect replaces its empty state during the asynchronous latest-run lookup.
  // Sample the current DOM in one turn; a detached/loading element is not a
  // style baseline, and two empty style snapshots must never qualify parity.
  const expectedStyle = { padding: "32px 0px", gap: "8px", size: "16px", weight: "500" };
  async function expectPageStyle(surface: Locator, text: string) {
    await expect.poll(() => surface.evaluateAll((elements, expectedText) => {
      const element = elements.length === 1 ? elements[0] : null;
      const message = element?.querySelector("p");
      if (!element?.isConnected || !message || element.getAttribute("aria-busy") !== "false"
        || message.textContent !== expectedText) return null;
      const bounds = element.getBoundingClientRect();
      const state = getComputedStyle(element), messageStyle = getComputedStyle(message);
      if (bounds.width <= 0 || bounds.height <= 0 || state.visibility !== "visible") return null;
      return { padding: state.padding, gap: state.gap, size: messageStyle.fontSize, weight: messageStyle.fontWeight };
    }, text)).toEqual(expectedStyle);
  }
  await expectPageStyle(inspect, "Choose a run in History.");
  await page.getByRole("button", { name: "Compare", exact: true }).click();
  const compare = page.getByRole("region", { name: "Compare", exact: true }).locator(".workspace-state--page");
  await expectPageStyle(compare, "No saved runs in this project yet.");
  await page.getByRole("button", { name: "Models", exact: true }).click();
  for (const section of ["Local Model History", "Saved Models", "Imported Models"]) {
    await expect(page.getByRole("button", { name: section, exact: true })).toBeVisible();
  }
  await page.goto("/report?tab=preview");
  await expect(page.getByText("Choose inputs in Setup, then generate the report.", { exact: true })).toBeVisible();
  await expect(page.getByText("Select a workflow to generate a report", { exact: true })).toHaveCount(0);
});

test("Inspect opens its exact fitted model under Models without promoting it @smoke", async ({ page, request }) => {
  const dataset = await createDataset(request, "Model navigation", { source: "sklearn", name: "iris" });
  const workflow = await instantiate(request, dataset, "pca");
  const result = await runWorkflow(page, workflow, dataset.project);
  const evidence = await request.get(`/api/v1/runs/${result.run_id}/evidence`, { params: { project_id: dataset.project.id } });
  expect(evidence.ok(), await evidence.text()).toBeTruthy();
  const { run } = await evidence.json();
  expect(run.produced_artifact_uids).toHaveLength(1);
  const uid = run.produced_artifact_uids[0];
  const modelResponse = await request.get(`/api/v1/models/${encodeURIComponent(uid)}`);
  expect(modelResponse.ok(), await modelResponse.text()).toBeTruthy();
  const model = await modelResponse.json();
  await page.goto(`/runs/${result.run_id}?tab=inspect&project=${dataset.project.id}`);
  const inspect = page.getByRole("region", { name: "Inspect", exact: true });
  const header = page.locator('.workspace-page-header');
  await expect(inspect.getByRole("button", { name: "Review for promotion", exact: true })).toHaveCount(0);
  await expect(inspect.getByRole("button", { name: "Open model", exact: true })).toHaveCount(0);
  await expect(header.getByRole('heading', { name: run.display_name || run.name, exact: true })).toBeVisible();
  await expect(header.getByText('Development', { exact: true })).toBeVisible();
  await expect(header.getByRole('button', { name: 'Add to report', exact: true })).toBeEnabled();
  await header.getByRole('button', { name: 'Actions', exact: true }).click();
  await expect(page.getByRole('menuitem', { name: 'Report', exact: true })).toHaveCount(0);
  for (const action of ['History', 'Workflow', 'Open Deploy', 'Open model']) {
    await expect(page.getByRole('menuitem', { name: action, exact: true })).toBeVisible();
  }
  await page.keyboard.press('Escape');
  await expect(inspect.locator('.plotly-canvas .main-svg').first()).toBeVisible();
  const panels = inspect.locator('.p-panel');
  expect(await panels.evaluateAll(elements => new Set(elements.map(element => element.getBoundingClientRect().left)).size)).toBe(1);
  await test.info().attach('inspect-sections.png', { body: await page.screenshot(), contentType: 'image/png' });
  await expect(inspect.getByRole('button', { name: 'Results', exact: true })).toHaveAttribute('aria-expanded', 'true');
  const nav = page.getByRole("navigation", { name: "Run views" });
  await nav.getByRole("link", { name: "Steps", exact: true }).click();
  await expect(page).toHaveURL(/view=steps/);
  await expect(inspect.getByRole('button', { name: 'Results', exact: true })).toHaveAttribute('aria-expanded', 'true');
  await expect(inspect.getByRole('button', { name: 'Validation', exact: true })).toHaveAttribute('aria-expanded', 'false');
  await inspect.getByRole('button', { name: 'Validation', exact: true }).click();
  await expect(inspect.getByRole('button', { name: 'Results', exact: true })).toHaveAttribute('aria-expanded', 'true');
  await expect(inspect.getByRole('button', { name: 'Validation', exact: true })).toHaveAttribute('aria-expanded', 'true');
  await inspect.getByRole('button', { name: 'Summary', exact: true }).click();
  await expect(inspect.getByRole('button', { name: 'Summary', exact: true })).toHaveAttribute('aria-expanded', 'true');
  await nav.getByRole("link", { name: "Provenance", exact: true }).click();
  await expect(page.getByRole("region", { name: "Identifiers", exact: true })).toContainText("Workflow SHA-256");
  expect(new URL(page.url()).pathname).toBe(`/runs/${result.run_id}`);
  await page.goBack();
  await expect(page.getByRole("region", { name: "Identifiers", exact: true })).toHaveCount(0);
  await page.setViewportSize({ width: 700, height: 1000 });
  await header.getByRole('button', { name: 'Actions', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Open model', exact: true }).click();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await expect.poll(() => new URL(page.url()).searchParams.get("artifact")).toBe(uid);
  expect(new URL(page.url()).pathname).toBe("/runs");
  for (let reopen = 0; reopen < 2; reopen++) {
    if (reopen) await page.reload();
    await expect(page.getByRole("button", { name: "Models", exact: true })).toHaveAttribute("aria-current", "true");
    await expect(page.locator("#selected-model-detail")).toBeVisible();
    await expect(page.getByRole("textbox", { name: "Model name", exact: true })).toHaveValue(model.display_name || model.name);
    await expect(page.locator("#selected-model-detail").getByRole("button", { name: model.is_deploy_ready ? "Withdraw deploy-ready" : "Make Application", exact: true })).toBeVisible();
    await expect(page.locator("#selected-model-detail").getByRole("button", { name: "Review for promotion", exact: true })).toHaveCount(0);
  }
  await page.setViewportSize({ width: 390, height: 1000 });
  const content = page.locator("main.content");
  await expect.poll(() => content.evaluate(el => el.clientWidth)).toBeGreaterThanOrEqual(316);
  await expect(content.locator(".object-row__main small").filter({ hasText: /\bPCs?\b/ })).toBeVisible();
  await expect.poll(() => content.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await page.setViewportSize({ width: 1440, height: 1000 });
  const after = await request.get(`/api/v1/models/${encodeURIComponent(uid)}`);
  expect((await after.json()).is_deploy_ready).toBe(model.is_deploy_ready);
  await page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("button", { name: "History", exact: true }).click();
  await expect(page.locator(".workspace-page-header").getByRole("button", { name: "Compare runs", exact: true })).toBeDisabled();
  expect(new URL(page.url()).searchParams.has("artifact")).toBe(false);
});
