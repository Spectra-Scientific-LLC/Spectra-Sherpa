import { describe, expect, it } from "vitest";
import { heldOutHistoryWarning } from "@/utils/heldOutHistory";

describe("heldOutHistoryWarning", () => {
  it("warns about recycled and repeated held-out sets", () => {
    expect(heldOutHistoryWarning({ status: "recycled", held_out_previously_developed: 1 })).toContain(
      "1 held-out specimen was used to develop",
    );
    expect(heldOutHistoryWarning({ status: "previously_assessed", prior_assessments: 2 })).toContain(
      "already assessed in 2 earlier runs",
    );
    expect(heldOutHistoryWarning({ status: "not_recorded", reason: "specimen_identity_unavailable" })).toContain(
      "no specimen identifiers",
    );
  });

  it("stays silent without recorded reuse", () => {
    expect(heldOutHistoryWarning({ status: "no_prior_recorded_use" })).toBeNull();
    expect(heldOutHistoryWarning(undefined)).toBeNull();
    expect(heldOutHistoryWarning({ status: "not_recorded", reason: "recording_failed" })).toBeNull();
  });
});
