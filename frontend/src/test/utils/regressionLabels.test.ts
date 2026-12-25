import { expect, it } from "vitest";
import { metricDisplayName, regressionErrorName } from "@/utils/metricNames";
import { r2Name, rmseName } from "@/utils/modelSummary";
import { scientificFieldLabel } from "@/utils/scientificDisplay";
import { keyResultRows } from "@/utils/scientificReportSummary";

it("keeps CV R² distinct from explicit Q² across saved fields, model summaries and reports", () => {
  for (const label of [metricDisplayName, scientificFieldLabel]) {
    expect(label("r2_cv")).toBe("R² (CV)");
    expect(label("q2")).toBe("Q²");
  }
  expect(r2Name("cross_validation")).toBe("R² (CV)");
  expect(keyResultRows({ r2_cv: 0.87, q2: 0.71 })).toEqual([
    ["R² (CV)", "0.87"], ["Q²", "0.71"],
  ]);
});

it("only labels known evaluation populations with their specific error statistic", () => {
  expect(rmseName("calibration")).toBe("RMSEC");
  expect(rmseName("cross_validation")).toBe("RMSECV");
  expect(rmseName("held_out_test")).toBe("RMSEP");
  expect(regressionErrorName("unknown")).toBe("RMSE");
});
