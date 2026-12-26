import { test, expect } from "@playwright/test";

for (const [slug, node] of [
  ["pub-flanagan-2025-pharmaceutical-peaks", "peaks_1"],
  ["pub-lange-2025-glucose-kaiser", "cv_1"],
  ["pub-peng-2021-walnut-moisture", "eval_1"],
]) {
  test(`reopen publication results for ${slug}`, async ({ page, request }, info) => {
    const catalog = await (await request.get("/api/v1/workflow-templates?limit=200")).json();
    const template = catalog.templates.find((item: { slug: string }) => item.slug === slug);
    const project = await (await request.post("/api/v1/projects", { data: { name: slug } })).json();
    const created = await request.post(`/api/v1/workflow-templates/${template.id}/instantiate`, {
      data: { workflow_name: slug, project_id: project.id, launch_mode: "example" },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const workflow = await created.json();
    const result = await (
      await request.post(`/api/v1/workflows/${workflow.id}/execute`, { data: {}, timeout: 90000 })
    ).json();
    expect(result.status, result.error).toEqual("completed");
    const url = `/runs/${result.run_id}?project=${project.id}&tab=inspect&node=${node}&view=results`;
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.goto(url);
      const results = page.getByRole("region", { name: "Results", exact: true });
      await expect(results).toBeVisible();
      await results.scrollIntoViewIfNeeded();
      await expect(page.getByTestId("publication-summary")).toContainText(
        template.template_data.publication.result,
      );
      await expect(page.getByText("Incomplete durable evidence")).toHaveCount(0);
      if (node === "peaks_1") {
        const picker = page.getByRole("combobox", { name: "Spectrum", exact: true });
        await expect(picker.locator("option")).toHaveCount(32);
        await expect(picker).toHaveValue("1,3-Dimethyl-2-imidazolidinone");
        await expect(results.locator(".scatterlayer .trace")).toHaveCount(2);
        await picker.selectOption("Acetone");
        await expect(picker).toHaveValue("Acetone");
        await expect(results.locator(".shapelayer path")).toHaveCount(0);
      } else {
        await expect(page.getByText("RMSECV", { exact: true }).first()).toBeVisible();
        if (node === "cv_1")
          await expect(page.locator(".study-design")).toContainText(
            "MSC → Savitzky–Golay smoothing → PLS regression",
          );
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      const chart = results.locator(".plotly-chart").first();
      await expect(chart.locator(".main-svg").first()).toBeVisible();
      await chart.scrollIntoViewIfNeeded();
      await page.screenshot({ path: info.outputPath(`${width}-results.png`) });
      const comparison = page.getByTestId("publication-summary");
      await comparison.scrollIntoViewIfNeeded();
      await page.screenshot({ path: info.outputPath(`${width}-comparison.png`) });
    }
  });
}
