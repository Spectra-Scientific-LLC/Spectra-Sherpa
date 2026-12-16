import { flushPromises, mount } from '@vue/test-utils';
import { reactive, nextTick } from 'vue';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PrimeVue from 'primevue/config';
import InspectionSettingsSection from '@/views/settings/InspectionSettingsSection.vue';

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), delete: vi.fn(), project: { currentProjectId: 1, currentProject: { name: "" } }, auth: { user: { id: 1 }, sessionRevision: 0 } }));
vi.mock('@/api/client', () => ({ default: mocks }));
vi.mock('@/stores/project', () => ({ useProjectStore: () => mocks.project }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => mocks.auth }));
const connection = { client_id: 'client-a', project_id: 1, client_label: 'Claude', project_summaries: true, retained_results: true, expires_at: '2026-12-01T00:00:00Z', revoked_at: null, credential: 'ssmcp_secret' };
const setup = { workbench_url: 'http://127.0.0.1:8791', command: '/Users/me/Application Support/env/bin/python', args: ['-m', 'spectra_sherpa', 'mcp'], credential_env: 'SPECTRA_INSPECTION_CREDENTIAL', adapter_installed: true };

beforeEach(() => {
  vi.clearAllMocks();
  mocks.project = reactive({ currentProjectId: 1, currentProject: { name: 'First' } });
  mocks.auth = reactive({ user: { id: 1 }, sessionRevision: 0 });
  mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup' ? setup : [] }));
  mocks.post.mockResolvedValue({ data: connection });
  mocks.delete.mockResolvedValue({});
});

function mountSettings() {
  return mount(InspectionSettingsSection, { global: { plugins: [PrimeVue] } });
}

async function issue(wrapper: ReturnType<typeof mount>, access = 'results') {
  await flushPromises();
  await wrapper.get(`input[name=access_level][value=${access}]`).setValue(true);
  await wrapper.get('form').trigger('submit');
}

describe('Local AI connection setup and history', () => {
  it('warns when an adapter path depends on the mounted Mac volume', async () => {
    const command = '/Volumes/SpectraSherpa/SpectraSherpa.app/Contents/Resources/backend/SpectraSherpa';
    mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup'
      ? { ...setup, command, args: ['mcp'] } : [] }));
    const wrapper = mountSettings();
    await flushPromises();
    expect(wrapper.text()).toContain('Open Spectra Sherpa from Applications');
    expect(wrapper.text()).not.toContain('The adapter is installed');
    wrapper.unmount();
  });

  it('installs the current project directly and retries without minting another grant', async () => {
    mocks.project.currentProjectId = 2;
    mocks.post.mockResolvedValue({ data: { ...connection, project_id: 2 } });
    const install = vi.fn().mockRejectedValueOnce(new Error('Update ChatGPT Desktop')).mockResolvedValueOnce(undefined);
    window.spectraDesktop = { chooseWatchFolder: vi.fn(), installChatGptProject: install };
    const wrapper = mountSettings();
    try {
      await flushPromises();
      await wrapper.get('input[value=ChatGPT]').setValue(true);
      expect(wrapper.get('button[type=submit]').text()).toContain('install ChatGPT plugin for Project 2');
      expect(wrapper.find('pre[data-snippet=plugin]').exists()).toBe(false);
      await issue(wrapper);
      await flushPromises();
      expect(install).toHaveBeenCalledWith(2, connection.client_id, connection.credential);
      expect(wrapper.text()).toContain('Update ChatGPT Desktop');
      expect(wrapper.find('input[readonly]').exists()).toBe(false);
      await wrapper.findAll('button').find(b => b.text().includes('Retry plugin installation'))!.trigger('click');
      await flushPromises();
      expect(mocks.post).toHaveBeenCalledTimes(1);
      expect(wrapper.text()).toContain('Installed Sherpa Project 2');
    } finally { wrapper.unmount(); delete window.spectraDesktop; }
  });
  it('shows independent collapsed sections and keeps log access when setup is disabled', async () => {
    const wrapper = mountSettings();
    expect(wrapper.findAll('section > details > summary').map(s => s.text())).toEqual(['Set up Connection', 'MCP Connections', 'Communications Log']);
    expect(wrapper.findAll('section > details[open]')).toHaveLength(1);
    await wrapper.setProps({ setupEnabled: false });
    expect(wrapper.findAll('section > details > summary').map(s => s.text())).toEqual(['MCP Connections', 'Communications Log']);
    expect(wrapper.get('section > details').text()).toContain('MCP Connections');
    wrapper.unmount();
  });
  it('shows projects without grants and queries the database for a selected period and operation', async () => {
    mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup'
      ? { ...setup, previous_port: 5678 } : url === '/inspection-projects'
        ? [{ id: 2, name: 'Corn M5', connections: [] }] : [] }));
    const wrapper = mountSettings();
    await flushPromises();
    expect(wrapper.text()).toContain('Corn M5 · Project 2');
    expect(wrapper.text()).toContain('previous port 5678 was unavailable');
    const log = wrapper.get('details.log');
    await log.get('select').setValue('2');
    await log.get('input[placeholder="e.g. list_node_types"]').setValue('list_node_types');
    await log.get('form').trigger('submit');
    await flushPromises();
    expect(mocks.get).toHaveBeenCalledWith('/inspection-log', expect.objectContaining({
      params: expect.objectContaining({ project_id: 2, operation: 'list_node_types', since: expect.any(String) }),
    }));
    expect(log.text()).toContain('No recorded requests match');
    wrapper.unmount();
  });
  it('renews the selected grant for the chosen period with one click', async () => {
    mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup' ? setup :
      url === '/inspection-projects' ? [{ id: 1, name: 'Corn', connections: [connection] }] : [] }));
    const wrapper = mountSettings();
    await flushPromises();
    await wrapper.findAll('label').find(l => l.text().startsWith('Renew access for'))!.get('select').setValue('604800');
    await wrapper.get('button[aria-label="Renew access for Claude"]').trigger('click');
    await flushPromises();
    expect(mocks.post).toHaveBeenCalledWith('/projects/1/inspection-clients/client-a/renew',
      { ttl_seconds: 604800 }, expect.anything());
    expect(wrapper.text()).toContain('Claude access renewed');
    wrapper.unmount();
  });
  it('offers project-specific ChatGPT setup and the verified new-chat path', async () => {
    const wrapper = mountSettings();
    await flushPromises();
    await wrapper.get('input[value=ChatGPT]').setValue(true);
    expect(wrapper.text()).toContain('+ → Sherpa Project 1');
    expect(wrapper.get('pre[data-snippet=plugin]').text()).toContain("$projectId = '1'");
    await issue(wrapper);
    await flushPromises();
    expect(mocks.post.mock.calls[0][1].client_label).toBe('ChatGPT');
    expect(wrapper.text()).toContain('Save project configuration');
    expect(wrapper.find('pre[data-snippet=desktop]').exists()).toBe(false);
    await wrapper.get('input[value=Claude]').setValue(true);
    expect(wrapper.find('input[readonly]').exists()).toBe(false);
    wrapper.unmount();
  });
  it('requires one explicit access choice and clears the secret on project switch', async () => {
    const wrapper = mountSettings();
    await flushPromises();
    expect(wrapper.findAll('form input[type=checkbox]')).toHaveLength(0);
    expect(wrapper.findAll('input[name=access_level]:checked')).toHaveLength(0);
    expect(wrapper.get('button[type=submit]').attributes('disabled')).toBeDefined();
    await issue(wrapper);
    await flushPromises();
    expect((wrapper.get('input[readonly]').element as HTMLInputElement).value).toBe(connection.credential);
    expect(mocks.post.mock.calls[0][1]).toEqual({ client_label: 'Claude', confirm_external_provider: true, ttl_seconds: 86400, project_summaries: true, retained_results: true });
    expect(wrapper.findAll('input[name=access_level]:checked')).toHaveLength(0);
    mocks.project.currentProjectId = 2;
    await nextTick();
    expect(wrapper.find('input[readonly]').exists()).toBe(false);
    wrapper.unmount();
  });
  it.each([
    ['catalog', false, false],
    ['summaries', true, false],
    ['results', true, true],
  ])('maps the %s level to the existing consents', async (access, projectSummaries, retainedResults) => {
    const wrapper = mountSettings();
    await issue(wrapper, access);
    await flushPromises();
    expect(mocks.post.mock.calls[0][1]).toMatchObject({ project_summaries: projectSummaries, retained_results: retainedResults });
    wrapper.unmount();
  });
  it('fills the client ID, credential and launch command into both Claude configurations', async () => {
    const wrapper = mountSettings();
    expect(wrapper.find('pre[data-snippet=desktop]').exists()).toBe(false);
    await issue(wrapper);
    await flushPromises();
    const desktop = JSON.parse(wrapper.get('pre[data-snippet=desktop]').text());
    const example = JSON.parse(wrapper.get('pre[data-snippet=merge]').text());
    expect(Object.keys(example.mcpServers)).toEqual(['existing-server', 'spectra-sherpa-project-1']);
    expect(desktop).toEqual({ mcpServers: { 'spectra-sherpa-project-1': {
      command: setup.command,
      args: ['-m', 'spectra_sherpa', 'mcp', '--workbench-url', 'http://127.0.0.1:8791', '--project-id', '1', '--client-id', 'client-a'],
      env: { SPECTRA_INSPECTION_CREDENTIAL: 'ssmcp_secret' },
    } } });
    expect(wrapper.get('pre[data-snippet=code]').text()).toBe(
      'claude mcp add --transport stdio --scope user --env SPECTRA_INSPECTION_CREDENTIAL=ssmcp_secret spectra-sherpa-project-1 -- '
      + '"/Users/me/Application Support/env/bin/python" -m spectra_sherpa mcp --workbench-url http://127.0.0.1:8791 --project-id 1 --client-id client-a',
    );
    await wrapper.get('button.done').trigger('click');
    expect(wrapper.find('pre[data-snippet=desktop]').exists()).toBe(false);
    wrapper.unmount();
  });
  it('shows the install command only when the adapter is missing', async () => {
    mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup' ? { ...setup, adapter_installed: false } : [] }));
    const wrapper = mountSettings();
    await flushPromises();
    expect(wrapper.get('pre[data-snippet=install]').text()).toBe('"/Users/me/Application Support/env/bin/python" -m pip install "spectra-sherpa[mcp]"');
    wrapper.unmount();
  });
  it('does not display a late issued credential after A to B to A', async () => {
    let resolve!: (value: unknown) => void;
    mocks.post.mockImplementation(() => new Promise((done) => { resolve = done; }));
    const wrapper = mountSettings();
    await issue(wrapper);
    mocks.project.currentProjectId = 2;
    await nextTick();
    mocks.project.currentProjectId = 1;
    await nextTick();
    resolve({ data: connection });
    await flushPromises();
    expect(wrapper.find('input[readonly]').exists()).toBe(false);
    wrapper.unmount();
  });
  it('clears a revealed credential on account-session change', async () => {
    const wrapper = mountSettings();
    await issue(wrapper);
    await flushPromises();
    mocks.auth.sessionRevision++;
    await nextTick();
    expect(wrapper.find('input[readonly]').exists()).toBe(false);
    wrapper.unmount();
  });
});
