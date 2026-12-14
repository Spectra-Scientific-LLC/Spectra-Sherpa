import { describe, expect, it } from "vitest";
import { libraryCategory, nodeCategoryLabel } from "@/utils/nodeCatalogTaxonomy";

describe("libraryCategory", () => {
  it("shelves the Anton 532 publication replay with validation, not feature selection", () => {
    const replay = { node_type: "selection.anton_publisher_replay", category: "selection" };
    expect(libraryCategory(replay)).toBe("validation");
    expect(nodeCategoryLabel(libraryCategory(replay))).toBe("Validation & Diagnostics");
  });

  it("keeps every other node in its registry category", () => {
    expect(libraryCategory({ node_type: "selection.vip", category: "selection" })).toBe("selection");
    expect(libraryCategory({ node_type: "preprocess.snv", category: "preprocessing" })).toBe("preprocessing");
  });
});
