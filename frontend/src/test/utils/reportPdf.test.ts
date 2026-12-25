import { describe, expect, it, vi, afterEach } from "vitest";

import * as downloads from "@/utils/download";
import { exportDesktopPdf, openReportPdfExport } from "@/utils/reportPdf";

afterEach(() => {
  delete window.spectraDesktop;
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("openReportPdfExport", () => {
  it("opens a print window with the report title set from the PDF filename", () => {
    vi.useFakeTimers();
    const fakeWindow = {
      document: {
        readyState: "complete",
        open: vi.fn(),
        write: vi.fn(),
        close: vi.fn(),
      },
      focus: vi.fn(),
      print: vi.fn(),
      addEventListener: vi.fn(),
    };
    vi.spyOn(window, "open").mockReturnValue(fakeWindow as unknown as Window);

    const opened = openReportPdfExport(
      "<html><head><title>Old</title></head><body>Report</body></html>",
      "method_validation_report.pdf",
    );

    expect(opened).toBe(true);
    expect(fakeWindow.document.write).toHaveBeenCalledWith(
      expect.stringContaining("<title>method_validation_report</title>"),
    );

    vi.runAllTimers();
    expect(fakeWindow.focus).toHaveBeenCalled();
    expect(fakeWindow.print).toHaveBeenCalled();
  });

  it("reports failure when the browser blocks the print window", () => {
    vi.spyOn(window, "open").mockReturnValue(null);

    expect(openReportPdfExport("<html></html>", "blocked.pdf")).toBe(false);
  });
});

describe("desktop PDF export", () => {
  it("sends the exact report to the native renderer and uses the file download path", async () => {
    const html = "<html>RMSEP 1.05</html>";
    const renderReportPdf = vi.fn().mockResolvedValue(new Uint8Array([37, 80, 68, 70]));
    window.spectraDesktop = { chooseWatchFolder: vi.fn(), renderReportPdf };
    const open = vi.spyOn(window, "open");
    const download = vi.spyOn(downloads, "downloadBlob").mockImplementation(() => {});
    await exportDesktopPdf(html, "run.pdf");
    expect(renderReportPdf).toHaveBeenCalledWith(html);
    expect(download).toHaveBeenCalledWith(
      expect.objectContaining({ type: "application/pdf", size: 4 }),
      "run.pdf",
    );
    expect(open).not.toHaveBeenCalled();
  });

  it("never falls back to a popup or partial download on renderer failure", async () => {
    const renderReportPdf = vi.fn().mockRejectedValue(new Error("failed"));
    window.spectraDesktop = { chooseWatchFolder: vi.fn(), renderReportPdf };
    const open = vi.spyOn(window, "open");
    const download = vi.spyOn(downloads, "downloadBlob");
    await expect(exportDesktopPdf("<html/>", "run.pdf")).rejects.toThrow("failed");
    expect(download).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  });
});
