import { afterEach, describe, expect, it, vi } from "vitest";
import { mount } from "@vue/test-utils";
import DocumentationView from "@/views/DocumentationView.vue";
import ProviderLink from "@/components/ProviderLink.vue";
import { DESKTOP_DOCUMENTATION_DOWNLOAD } from "@/utils/documentation";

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
  it("downloads bundled documentation in the desktop and preserves web topic cards", () => {
    window.spectraDesktop = { chooseWatchFolder: vi.fn() };
    const desktop = mount(DocumentationView);
    expect(desktop.get("a[download]").attributes("href")).toBe(DESKTOP_DOCUMENTATION_DOWNLOAD);
    expect(desktop.text()).toContain("index.html");
    expect(desktop.find("a[target='_blank']").exists()).toBe(false);
    delete window.spectraDesktop;
    const browser = mount(DocumentationView);
    expect(browser.find("a[download]").exists()).toBe(false);
    expect(browser.findAll("a[target='_blank']").length).toBeGreaterThan(1);
  });
});
