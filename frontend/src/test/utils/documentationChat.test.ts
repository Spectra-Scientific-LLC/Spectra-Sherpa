import { afterEach, describe, expect, it, vi } from "vitest";
import { withDocumentationContext } from "@/utils/documentationChat";

describe("documentation chat context", () => {
  afterEach(() => document.body.replaceChildren());

  it("reads the open article again on each question and drops it when closed", () => {
    const frame = document.createElement("iframe");
    frame.dataset.sherpaDocumentation = "";
    document.body.append(frame);
    const article = document.createElement("article");
    article.className = "md-content__inner";
    const guide = {
      location: new URL("/desktop-help/chemometrics/pls/", location.origin),
      querySelector: () => article,
      getSelection: () => null,
    };
    vi.spyOn(frame, "contentDocument", "get").mockReturnValue(guide as unknown as Document);
    article.innerHTML = "<h1>PLS Calibration</h1><p>Choosing latent variables</p>";
    expect(withDocumentationContext("How?")).toContain("Choosing latent variables");
    article.innerHTML = "<h1>PCA</h1><p>Inspect score plots</p>";
    expect(withDocumentationContext("How?")).toContain("Inspect score plots");
    expect(withDocumentationContext("How?")).not.toContain("latent variables");
    guide.location = new URL("/settings", location.origin);
    expect(withDocumentationContext("How?")).toBe("How?");
    frame.remove();
    expect(withDocumentationContext("How?")).toBe("How?");
  });
});
