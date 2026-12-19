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
    expect(wrapper.findAll('section > details > summary').map(s => s.text())).toEqual(['Other ways to connect', 'MCP Connections', 'Communications Log']);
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
    await wrapper.get('button[aria-label="Renew access for Claude · Project 1"]').trigger('click');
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

describe('Managed project grants', () => {
  const pair = { assistant: 'Claude', pairing_id: '12345678-1111-4444-8888-123456789abc' };
  it('identifies same-name pairings across grants, log filters and project actions', async () => {
    const other = { ...pair, pairing_id: '87654321-1111-4444-8888-123456789abc' };
    const left = { ...connection, pairing_id: pair.pairing_id };
    const right = { ...connection, client_id: 'client-b', pairing_id: other.pairing_id };
    const second = { ...right, project_id: 2, client_id: 'client-c' };
    const projects = [{ id: 1, name: 'First', connections: [left, right] },
      { id: 2, name: 'Second', connections: [second] }];
    mocks.get.mockImplementation(async (url: string) => {
      if (url === '/inspection-setup') return { data: setup };
      if (url === '/inspection-pairings') return { data: [pair, other] };
      if (url === '/inspection-projects') return { data: projects };
      if (url === '/inspection-log') return { data: [{ ...right, id: 3, project_name: 'First', operation: 'list_models' }] };
      return { data: [] };
    });
    const wrapper = mountSettings();
    await flushPromises();
    const log = wrapper.get('details.log');
    const filter = log.findAll('select')[1];
    expect(filter.findAll('option').map(o => o.text())).toEqual([
      'All connections', 'Claude · 12345678 · 1', 'Claude · 87654321 · 1', 'Claude · 87654321 · 2',
    ]);
    await filter.setValue(right.client_id);
    await log.get('form').trigger('submit');
    await flushPromises();
    expect(mocks.get).toHaveBeenCalledWith('/inspection-log', expect.objectContaining({
      params: expect.objectContaining({ client_id: right.client_id }),
    }));
    expect(log.get('tbody').text()).toContain('Claude · 87654321');
    expect(wrapper.get('article').findAll('strong').map(el => el.text())).toEqual(['Claude · 12345678', 'Claude · 87654321']);
    await wrapper.get('button[aria-label="Renew access for Claude · 87654321 · Project 2"]').trigger('click');
    await flushPromises();
    expect(mocks.post).toHaveBeenCalledWith('/projects/2/inspection-clients/client-c/renew', expect.anything(), expect.anything());
    await wrapper.get('button[aria-label="Revoke Claude · 87654321 · Project 1"]').trigger('click');
    await flushPromises();
    expect(mocks.delete).toHaveBeenCalledTimes(1);
    expect(mocks.delete).toHaveBeenCalledWith('/projects/1/inspection-clients/client-b', expect.anything());
    expect(wrapper.html()).not.toContain(connection.credential);
    wrapper.unmount();
  });
  it('keeps colliding short IDs distinct and identifies duplicate fixed grants', async () => {
    const other = { ...pair, pairing_id: '12345678-2222-4444-8888-123456789abc' };
    const grants = [
      { ...connection, client_id: 'managed-a', pairing_id: pair.pairing_id },
      { ...connection, client_id: 'managed-b', pairing_id: other.pairing_id },
      { ...connection, client_id: 'aaaaaaaa-1000', client_label: 'Shared' },
      { ...connection, client_id: 'bbbbbbbb-2000', client_label: 'Shared' },
    ];
    mocks.get.mockImplementation(async (url: string) => {
      if (url === '/inspection-setup') return { data: setup };
      if (url === '/inspection-pairings') return { data: [pair, other] };
      return { data: [{ id: 1, name: 'First', connections: grants }] };
    });
    const wrapper = mountSettings();
    await flushPromises();
    expect(wrapper.get('article').findAll('strong').map(el => el.text())).toEqual([
      'Claude · ' + pair.pairing_id, 'Claude · ' + other.pairing_id, 'Shared · aaaaaaaa', 'Shared · bbbbbbbb',
    ]);
    const servers = wrapper.findAll('[data-snippet="protected"]').map(el => Object.keys(JSON.parse(el.text()).mcpServers)[0]);
    expect(new Set(servers).size).toBe(2);
    wrapper.unmount();
  });
  it('uses the chosen project and never renders a managed credential', async () => {
    let paired = false;
    mocks.get.mockImplementation(async (url: string) => {
      if (url === '/inspection-setup') return { data: setup };
      if (url === '/inspection-pairings') return { data: paired ? [pair] : [] };
      if (url === '/inspection-projects') return { data: [
        { id: 1, name: 'First', connections: [] },
        { id: 2, name: 'Second', connections: paired ? [{ ...connection, project_id: 2, pairing_id: pair.pairing_id }] : [] },
      ] };
      return { data: [] };
    });
    mocks.post.mockImplementation(async () => { paired = true; return { data: pair }; });
    mocks.delete.mockResolvedValue({ data: { credential_removed: false } });
    const wrapper = mountSettings();
    await flushPromises();
    await wrapper.get('[aria-label="Connection method"]').setValue('new');
    await wrapper.get('[aria-label="Grant project"]').setValue('2');
    await issue(wrapper);
    await flushPromises();
    expect(mocks.post).toHaveBeenCalledWith('/projects/2/inspection-pairings', {
      assistant: 'Claude', pairing_id: null, access: 'results', ttl_seconds: 86400, confirm_external_provider: true,
    }, expect.anything());
    const config = JSON.parse(wrapper.get('[data-snippet="protected"]').text());
    expect(config.mcpServers['sherpa-12345678']).toEqual({
      command: setup.command, args: [...setup.args, '--pairing-id', pair.pairing_id],
    });
    expect(wrapper.html()).not.toContain(connection.credential);
    await wrapper.get('[aria-label="Grant project"]').setValue('1');
    await issue(wrapper, 'summaries');
    await flushPromises();
    expect(mocks.post).toHaveBeenLastCalledWith('/projects/1/inspection-pairings',
      expect.objectContaining({ pairing_id: pair.pairing_id, access: 'summaries' }), expect.anything());
    await wrapper.get('.pair button').trigger('click');
    expect(mocks.delete).not.toHaveBeenCalled();
    await wrapper.get('.pair button').trigger('click');
    await flushPromises();
    expect(mocks.delete).toHaveBeenCalledWith('/inspection-pairings/' + pair.pairing_id, expect.anything());
    expect(wrapper.text()).toContain('Access revoked for all projects. Sherpa could not confirm removal');
    wrapper.unmount();
  });
  it('keeps access closed if protected storage fails', async () => {
    mocks.post.mockRejectedValueOnce({ response: { status: 503 } });
    const wrapper = mountSettings();
    await flushPromises();
    await wrapper.get('[aria-label="Connection method"]').setValue('new');
    await issue(wrapper);
    await flushPromises();
    expect(wrapper.text()).toContain('Protected storage is unavailable');
    expect(mocks.post).toHaveBeenCalledTimes(1);
    expect(wrapper.find('input[readonly]').exists()).toBe(false);
    wrapper.unmount();
  });
});
