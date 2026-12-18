import { flushPromises, mount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import ExternalMcpLight from '@/components/ExternalMcpLight.vue';

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/api/client', () => ({ default: { get } }));

describe('external MCP readiness', () => {
  it.each([
    [false, true, true, 'success', 'Access off'],
    [true, false, true, 'success', 'Adapter required'],
    [true, true, false, 'success', 'Set up a project connection'],
    [true, true, true, '', 'Ready for first request'],
    [true, true, true, 'success', 'Last request: success'],
    [true, true, true, 'privacy_denied', 'Last request: privacy_denied'],
  ] as const)('reports actual project state (%s, %s, %s, %s)', async (enabled, adapter, active, outcome, expected) => {
    get.mockImplementation(async (url: string) => {
      if (url.endsWith('/defaults')) return { data: {allow_llm_chat: true, allow_external_mcp: enabled} };
      if (url.endsWith('/inspection-setup')) return { data: {adapter_installed: adapter} };
      if (url.endsWith('/inspection-clients')) return { data: [{client_id:'id', expires_at:new Date(Date.now() + (active ? 60000 : -60000)).toISOString()}] };
      return { data: outcome ? [{client_id:'id', outcome, created_at:new Date().toISOString()}] : [] };
    });
    const wrapper = mount(ExternalMcpLight, { props: { projectId:2, sessionRevision:1, online:true } });
    await flushPromises();
    expect(wrapper.attributes('title')).toContain(expected);
    expect(wrapper.attributes('aria-label')).toBe(wrapper.attributes('title'));
    expect(wrapper.text()).toBe('');
    await wrapper.setProps({ projectId: null });
    expect(wrapper.attributes('title')).toContain('Select a project');
    wrapper.unmount();
  });
});
