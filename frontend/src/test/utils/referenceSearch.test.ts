import { describe, expect, it } from "vitest";
import { matchesReference, referenceTerms } from "@/utils/referenceSearch";

describe("reference dataset search", () => {
  const terms = referenceTerms({
    source: "builtin",
    label: "Spectra · 532 nm",
    name: "prepared-source",
    attribution: "Kögler, Martin. https://example.org/melanges",
    target_fields: ["Glucose"],
    study_citations: ["Lange et al. (2025)"],
  });

  it("combines citation, coauthor, target and instrument in any order", () => {
    expect(matchesReference(terms, "2025 Kogler 532 GLUCOSE Lange")).toBe(true);
    expect(matchesReference(terms, "Lange 785")).toBe(false);
    expect(matchesReference(terms, "  ")).toBe(true);
  });

  it("does not infer an author from an unrelated URL", () => {
    const unrelated = referenceTerms({
      source: "builtin", name: "oil", label: "Oil",
      attribution: "GRAPPE. https://example.org/melanges",
    });
    expect(matchesReference(unrelated, "Lange")).toBe(false);
    expect(matchesReference(unrelated, "grappe")).toBe(true);
  });
});
