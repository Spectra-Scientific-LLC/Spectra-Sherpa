import { afterEach, describe, expect, it, vi } from "vitest";
import { mount } from "@vue/test-utils";
import DocumentationView from "@/views/DocumentationView.vue";
import ProviderLink from "@/components/ProviderLink.vue";
import { DESKTOP_DOCUMENTATION_BASE } from "@/utils/documentation";

afterEach(() => { delete window.spectraDesktop; });
describe("desktop reference access", () => {
  it("shows a selectable provider address without opening a blocked popup", async () => {
    window.spectraDesktop = { chooseWatchFolder: vi.fn() };
    const page = mount(ProviderLink, { props: { url: "https://provider.example/corn" } });
    const input = page.get("input");
    expect((input.element as HTMLInputElement).value).toBe("https://provider.example/corn");
    expect(input.attributes("readonly")).toBeDefined();
    expect(page.find("a").exists()).toBe(false);
    const select = vi.spyOn(input.element as HTMLInputElement, "select");
    await input.trigger("focus");
    expect(select).toHaveBeenCalledOnce();
  });
  it("keeps browser provider navigation available", () => {
    const page = mount(ProviderLink, { props: { url: "https://provider.example/corn" } });
    expect(page.get("a").attributes("href")).toBe("https://provider.example/corn");
    expect(page.get("a").attributes("rel")).toContain("noopener");
  });
  it("reads installed topics inside Sherpa and preserves web topic cards", async () => {
    window.spectraDesktop = { chooseWatchFolder: vi.fn() };
    const desktop = mount(DocumentationView, { global: { stubs: { Button: true } } });
    const href = DESKTOP_DOCUMENTATION_BASE + "/chemometrics/pls/";
    await desktop.get(`a[href="${href}"]`).trigger("click");
    expect(desktop.get("iframe").attributes("src")).toBe(href);
    await desktop.get("button-stub").trigger("click");
    expect(desktop.find("iframe").exists()).toBe(false);
    delete window.spectraDesktop;
    const browser = mount(DocumentationView);
    expect(browser.find("a[download]").exists()).toBe(false);
    expect(browser.findAll("a[target='_blank']").length).toBeGreaterThan(1);
  });
});
