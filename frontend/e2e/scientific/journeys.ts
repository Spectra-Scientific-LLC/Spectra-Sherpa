import { fetchTemplateCatalog } from "../../src/composables/useTemplateProvenanceFilter";
import { readFileSync } from "node:fs";
import { expect, type APIRequestContext, type Page } from "@playwright/test";

// Execution includes fitting and durable persistence. Reuse its existing
// budget for intercepted requests, distinct from the 15 s UI-action budget.
export const EXECUTION_TIMEOUT_MS = 60_000;

// The top bar shows the selected project as "Project <id> · <name>" so a user
// can pair an MCP client with the right project. Options keep the name as
// their accessible label.
export function projectLabel(project: { id: number; name: string }): string {
  return `Project ${project.id} · ${project.name}`;
}

export async function createDataset(
  request: APIRequestContext,
  name: string,
  source?: { source: string; name: string } | { csv: string },
  projectLabel: string = name,
) {
  const created = await request.post("/api/v1/projects", {
    data: { name: `Acceptance — ${projectLabel}` },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const project = await created.json();
  const response = await request.post("/api/v1/experiments", {
    data: { name, project_id: project.id },
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  const experiment = await response.json();
  const reference = source && "source" in source;
  const imported = reference
    ? await request.post(`/api/v1/experiments/${experiment.id}/import-reference`, {
        data: { datasets: [source] },
      })
    : await request.post(`/api/v1/experiments/${experiment.id}/files`, {
        multipart: {
          stage: "raw",
          file: {
            name: `${name}.csv`,
            mimeType: "text/csv",
            buffer: source ? Buffer.from(source.csv) : readFileSync(new URL(`./fixtures/${name}.csv`, import.meta.url)),
          },
        },
      });
  expect(imported.ok(), await imported.text()).toBeTruthy();
  const payload = await imported.json();
  const files = reference ? payload.files : [payload];
  return { project, experiment, files };
}

export async function instantiate(
  request: APIRequestContext,
  dataset: Awaited<ReturnType<typeof createDataset>>,
  slug: string,
) {
  const catalog = await fetchTemplateCatalog<{ id: number; slug: string }>(async (params) => {
    const response = await request.get("/api/v1/workflow-templates", { params });
    expect(response.ok()).toBeTruthy();
    return { data: await response.json() };
  });
  const template = catalog.templates.find(item => item.slug === slug);
  if (!template) throw new Error(`Required template ${slug} is missing from the catalog`);
  const preview = await request.post("/api/v1/workflow-templates/binding-compatibility-preview", {
    data: {
      project_id: dataset.project.id,
      use_saved_analysis_selection: true,
      binding: {
        source: "experiment",
        experiment_id: dataset.experiment.id,
        file_ids: dataset.files.map((file: { id: number }) => file.id),
        stage: "raw",
      },
    },
  });
  expect(preview.ok(), await preview.text()).toBeTruthy();
  const { binding } = await preview.json();
  const created = await request.post(`/api/v1/workflow-templates/${template.id}/instantiate`, {
    data: {
      workflow_name: `${dataset.experiment.name} ${slug} acceptance`,
      project_id: dataset.project.id,
      data_bindings: { data_1: binding },
    },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  return created.json();
}

export async function runWorkflow(page: Page, workflow: { id: number }, project: { id: number }) {
  await page.goto(`/workflow?workflow_id=${workflow.id}&project_id=${project.id}`);
  const executed = page.waitForResponse(
    (r) => r.url().endsWith(`/workflows/${workflow.id}/execute`) && r.request().method() === "POST",
    { timeout: EXECUTION_TIMEOUT_MS },
  );
  await page
    .getByRole("button", { name: /^Run(?:\s|$)/ })
    .first()
    .click();
  const response = await executed;
  expect(response.ok(), await response.text()).toBeTruthy();
  const result = await response.json();
  expect(result.status, result.error).toBe("completed");
  expect(result.run_id).toBeGreaterThan(0);
  return result;
}
