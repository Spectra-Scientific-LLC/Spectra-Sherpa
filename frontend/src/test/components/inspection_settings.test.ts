import { flushPromises, mount } from '@vue/test-utils';
import { reactive } from 'vue';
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

describe('Local AI connection setup and history', () => {
  it('shows independent collapsed sections and keeps log access when setup is disabled', async () => {
    const wrapper = mountSettings();
    const panels = () => wrapper.findAll('.panel-head h3, .inspection-settings > details > summary').map(s => s.text());
    expect(panels()).toEqual(['Connected apps', 'Activity']);
    expect(wrapper.findAll('section > details[open]')).toHaveLength(0);
    await wrapper.setProps({ setupEnabled: false });
    expect(panels()).toEqual(['Connected apps', 'Activity']);
    wrapper.unmount();
  });
  it('shows projects without grants and queries the database for a selected period and operation', async () => {
    mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup'
      ? { ...setup, previous_port: 5678 } : url === '/inspection-projects'
        ? [{ id: 2, name: 'Corn M5', connections: [] }] : [] }));
    const wrapper = mountSettings();
    await flushPromises();
    expect(wrapper.text()).toContain('No app can read your projects');
    expect(wrapper.text()).toContain('previous port 5678 was unavailable');
    const log = wrapper.get('details.log');
    await log.get('select').setValue('2');
    await log.findAll('select')[2].setValue('7');
    await log.get('input[placeholder="e.g. list_node_types"]').setValue('list_node_types');
    await log.get('form').trigger('submit');
    await flushPromises();
    expect(mocks.get).toHaveBeenCalledWith('/inspection-log', expect.objectContaining({
      params: expect.objectContaining({ project_id: 2, operation: 'list_node_types', since: expect.any(String) }),
    }));
    expect(log.text()).toContain('No recorded requests match');
    wrapper.unmount();
  });
  it('separates state from actions and puts ended access away', async () => {
    const ended = { ...connection, client_id: 'old', revoked_at: '2026-01-01T00:00:00Z' };
    mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup' ? setup :
      url === '/inspection-projects' ? [{ id: 1, name: 'Corn', connections: [{ ...connection, expires_at: '2099-01-01T00:00:00Z' }, ended] }, { id: 2, name: 'Empty', connections: [] }] : [] }));
    const wrapper = mountSettings();
    await flushPromises();
    const rows = () => wrapper.findAll('.grants tbody tr');
    expect(rows()).toHaveLength(1);
    expect(rows()[0].findAll('td').slice(0, 4).every(cell => !cell.find('button').exists())).toBe(true);
    expect(rows()[0].get('.row-actions').findAll('button').map(b => b.text())).toEqual(['Renew', 'Revoke']);
    expect(wrapper.get('.panel-head').text()).toContain('1 active');
    expect(wrapper.get('.grants').text()).not.toContain('Empty');
    await wrapper.findAll('button').find(b => b.text() === 'Show 1 ended')!.trigger('click');
    expect(rows()).toHaveLength(2);
    expect(rows()[1].text()).toContain('Revoked');
    expect(rows()[1].find('button').exists()).toBe(false);
    wrapper.unmount();
  });
  it('shows requests from before this start of Sherpa and marks where it began', async () => {
    const row = (id: number, created_at: string, outcome: string) => ({ ...connection, id, project_name: 'Corn', operation: 'list_runs', outcome, response_bytes: 1, created_at });
    mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup' ? { ...setup, started_at: '2026-12-19T12:00:00Z' } :
      url === '/inspection-log' ? [row(3, '2026-12-19T12:05:00Z', 'revoked'), row(2, '2026-12-18T09:00:00Z', 'success'), row(1, '2026-10-01T09:00:00Z', 'success')] : [] }));
    const wrapper = mountSettings();
    await flushPromises();
    const log = wrapper.get('details.log');
    await log.get('form').trigger('submit');
    await flushPromises();
    expect(mocks.get).toHaveBeenLastCalledWith('/inspection-log', expect.objectContaining({ params: expect.objectContaining({ since: undefined }) }));
    const rows = log.findAll('tbody tr').map(r => r.text());
    expect(rows).toHaveLength(5);
    expect(rows[0]).toContain('This session, since');
    expect(rows[1]).toContain('revoked');
    expect(rows[2]).toBe('Earlier sessions');
    wrapper.unmount();
  });
  it('offers Claude Desktop as the only way to connect', async () => {
    const wrapper = mountSettings();
    await flushPromises();
    expect(wrapper.html()).not.toMatch(/ChatGPT|Other ways to connect|Claude Code|mcpServers/);
    wrapper.unmount();
  });
  it('asks before disconnecting and reports what remains', async () => {
    const pair = { assistant: 'Claude', pairing_id: '12345678-1111-4444-8888-123456789abc' };
    mocks.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/inspection-setup' ? setup : url === '/inspection-pairings' ? [pair] : [] }));
    mocks.delete.mockResolvedValue({ data: { credential_removed: false } });
    const wrapper = mountSettings();
    await flushPromises();
    await wrapper.get('.pair button').trigger('click');
    expect(mocks.delete).not.toHaveBeenCalled();
    await wrapper.get('.pair button').trigger('click');
    await flushPromises();
    expect(mocks.delete).toHaveBeenCalledWith('/inspection-pairings/' + pair.pairing_id, expect.anything());
    expect(wrapper.text()).toContain('Access revoked for all projects. Sherpa could not confirm removal');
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
    expect(wrapper.get('.grants').findAll('strong').map(el => el.text())).toEqual(['Claude · 12345678', 'Claude · 87654321', 'Claude · 87654321']);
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
    expect(wrapper.get('.grants').findAll('strong').map(el => el.text())).toEqual([
      'Claude · ' + pair.pairing_id, 'Claude · ' + other.pairing_id, 'Shared · aaaaaaaa', 'Shared · bbbbbbbb',
    ]);
    wrapper.unmount();
  });
});
