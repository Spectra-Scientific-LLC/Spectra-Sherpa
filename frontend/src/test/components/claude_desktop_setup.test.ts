import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PrimeVue from 'primevue/config';
import ClaudeDesktopSetup from '@/views/settings/ClaudeDesktopSetup.vue';

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('@/api/client', () => ({ default: mocks }));

const options = [
  { value: 'catalog' as const, label: 'Methods only.', detail: '' },
  { value: 'results' as const, label: 'Run results.', detail: '' },
];
const grant = (extra = {}) => ({
  id: 1, name: 'Corn', connections: [{
    client_id: 'g', project_id: 1, client_label: 'Claude', pairing_id: 'pair', project_summaries: true, retained_results: true,
    expires_at: new Date(Date.now() + 3_600_000).toISOString(), revoked_at: null, last_success: null, ...extra,
  }],
});
const projects = [{ id: 1, name: 'Corn', connections: [] }, { id: 2, name: 'Wheat', connections: [] }];
const open = (props = {}) => mount(ClaudeDesktopSetup, {
  props: { projectId: 1 as number | null, adapterInstalled: true, command: '/Users/me/My Env/bin/python', options, directory: projects, headers: { 'X-Spectra-Workbench': 'inspection' }, ...props },
  global: { plugins: [PrimeVue] },
});
const button = (wrapper: ReturnType<typeof open>, text: string) => wrapper.findAll('button').find(b => b.text().includes(text))!;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  mocks.get.mockReset().mockImplementation(async (url: string) => ({ headers: { 'x-spectra-grant': 'none' }, data: url.endsWith('/inspection-attributes') ? { attributes: [] } : { state: 'not_configured' } }));
  mocks.post.mockReset().mockResolvedValue({ data: { state: 'configured', pairing_id: 'pair' } });
});
afterEach(() => { vi.useRealTimers(); });

describe('Claude Desktop setup', () => {
  it('connects only after an explicit access choice, then waits for a real read', async () => {
    const wrapper = open();
    await flushPromises();
    expect(button(wrapper, 'Agree and connect').attributes('disabled')).toBeDefined();
    expect(wrapper.text()).toContain('to Anthropic');
    await wrapper.get('input[value=results]').setValue(true);
    await button(wrapper, 'Agree and connect').trigger('click');
    await flushPromises();
    expect(mocks.post).toHaveBeenCalledWith('/projects/1/claude-desktop',
      { access: 'results', ttl_seconds: 86400, confirm_external_provider: true }, expect.anything());
    expect(wrapper.emitted('changed')).toHaveLength(1);

    // A success from before this setup is not proof that it works.
    await wrapper.setProps({ directory: [grant({ last_success: new Date(Date.now() - 60_000).toISOString() })] });
    expect(wrapper.text()).toContain('quit and reopen Claude Desktop');
    expect(wrapper.text()).toContain('Use Spectra Sherpa Local to list my projects');
    expect(wrapper.text()).toContain('Access granted');
    expect(wrapper.text()).not.toContain('Restart Claude');
    vi.advanceTimersByTime(5000);
    expect(wrapper.emitted('changed')).toHaveLength(2);
    await wrapper.setProps({ directory: [grant({ last_success: new Date(Date.now() + 1000).toISOString() })] });
    expect(wrapper.text()).toContain('Access granted');
    expect(wrapper.text()).not.toContain('quit and reopen');
    wrapper.unmount();
  });

  it.each([
    ['not_installed', 'was not found'], ['invalid', 'has an error'],
    ['conflict', 'different setup'], ['not_writable', 'Quit Claude Desktop'],
    ['unstable_location', 'Move it to Applications'], ['changed', 'changed while Sherpa'],
  ])('explains %s and can check again', async (problem, text) => {
    mocks.get.mockResolvedValueOnce({ data: { state: 'blocked', problem } });
    const wrapper = open();
    await flushPromises();
    expect(wrapper.text()).toContain(text);
    expect(wrapper.text()).toContain('Nothing was shared or changed');
    expect(wrapper.find('input').exists()).toBe(false);
    await button(wrapper, 'Check again').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('Choose what Claude can read');
    wrapper.unmount();
  });

  it('sends identity names as codes by default and keeps each tick', async () => {
    mocks.get.mockImplementation(async (url: string) => url.endsWith('/inspection-attributes')
      ? { headers: { 'x-spectra-grant': 'none' }, data: { attributes: [
        { name: 'chamber_name', default: 'open', current: null },
        { name: 'cultivar', default: 'coded', current: null, grouped: true },
        { name: 'wafer_id', default: 'coded', current: null },
      ] } }
      : { data: { state: 'not_configured' } });
    const wrapper = open();
    await flushPromises();
    await wrapper.get('input[value=results]').setValue(true);
    const ticks = wrapper.findAll('fieldset.attributes input[type=checkbox]');
    expect(ticks.map(t => (t.element as HTMLInputElement).checked)).toEqual([false, true, true]);
    expect(wrapper.text()).toContain('only as codes');
    await wrapper.get('input[aria-label="Send wafer_id only as codes"]').setValue(false);
    await button(wrapper, 'Agree and connect').trigger('click');
    await flushPromises();
    expect(mocks.post).toHaveBeenCalledWith('/projects/1/claude-desktop', {
      access: 'results', ttl_seconds: 86400, confirm_external_provider: true,
      attributes: { cultivar: 'coded', wafer_id: 'open' },
    }, expect.anything());
    wrapper.unmount();
  });

  it('shows a refusal during setup without claiming access', async () => {
    mocks.post.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'changed' } } });
    const wrapper = open();
    await flushPromises();
    await wrapper.get('input[value=catalog]').setValue(true);
    await button(wrapper, 'Agree and connect').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('Nothing was shared or changed');
    expect(wrapper.emitted('changed')).toBeUndefined();
    wrapper.unmount();
  });

  it('suggests methods without requesting projects or runs for catalog-only grants', async () => {
    mocks.get.mockResolvedValue({ data: { state: 'configured', pairing_id: 'pair' } });
    const wrapper = open({ directory: [grant({ project_summaries: false, retained_results: false })] });
    await flushPromises();
    expect(wrapper.text()).toContain('Use Spectra Sherpa Local to list available analysis methods');
    expect(wrapper.text()).not.toContain('list my projects');
    wrapper.unmount();
  });

  it('ignores expired, revoked and other-project access', async () => {
    mocks.get.mockResolvedValue({ data: { state: 'configured', pairing_id: 'pair' } });
    for (const directory of [[grant({ expires_at: '2020-01-01T00:00:00Z' })], [grant({ revoked_at: '2026-01-01T00:00:00Z' })], [{ id: 1, name: 'Corn', connections: [] }, { ...grant(), id: 2 }]]) {
      const wrapper = open({ directory });
      await flushPromises();
      expect(wrapper.text()).toContain('Let Claude read Corn');
      wrapper.unmount();
    }
  });

  it('lets the scientist choose a project when none is open', async () => {
    const wrapper = open({ projectId: null });
    await flushPromises();
    expect(wrapper.text()).not.toContain('Agree and connect');
    await wrapper.get('select[aria-label="Project for Claude"]').findAll('option')[2].setValue();
    await wrapper.get('input[value=results]').setValue(true);
    await button(wrapper, 'Agree and connect').trigger('click');
    await flushPromises();
    expect(mocks.post.mock.calls[0][0]).toBe('/projects/2/claude-desktop');
    wrapper.unmount();
  });

  it('shows the install command only when the adapter is missing', async () => {
    const wrapper = open({ adapterInstalled: false });
    await flushPromises();
    expect(wrapper.get('pre').text()).toBe('"/Users/me/My Env/bin/python" -m pip install "spectra-sherpa[mcp]"');
    expect(wrapper.text()).toContain('Adapter missing');
    await wrapper.setProps({ adapterInstalled: true });
    expect(wrapper.find('pre').exists()).toBe(false);
    wrapper.unmount();
  });

  it('drops a late answer after the project changes', async () => {
    let finish!: (value: unknown) => void;
    mocks.post.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
    const wrapper = open();
    await flushPromises();
    await wrapper.get('input[value=results]').setValue(true);
    await button(wrapper, 'Agree and connect').trigger('click');
    await wrapper.setProps({ projectId: 2 });
    finish({ data: { state: 'configured', pairing_id: 'pair' } });
    await flushPromises();
    expect(wrapper.text()).toContain('Let Claude read Wheat');
    expect(wrapper.emitted('changed')).toBeUndefined();
    wrapper.unmount();
  });
});

it('waits for a verified policy and retries without silently resetting choices', async () => {
  let reject!: (error: Error) => void;
  mocks.get.mockResolvedValueOnce({ data: { state: 'configured', pairing_id: 'pair' } })
    .mockReturnValueOnce(new Promise((_, fail) => { reject = fail; }));
  const w = open({ directory: [grant()] });
  await flushPromises();
  await w.get('input[value=results]').setValue(true);
  const update = () => button(w, 'Agree and update');
  expect(update().attributes('disabled')).toBeDefined();
  reject(new Error('Offline'));
  await flushPromises();
  expect(update().attributes('disabled')).toBeDefined();
  expect(mocks.post).not.toHaveBeenCalled();
  mocks.get.mockResolvedValueOnce({ headers: { 'x-spectra-grant': 'g' }, data: { attributes: [{ name: 'supplier', default: 'open', current: 'coded' }] } });
  await button(w, 'Check again').trigger('click');
  await flushPromises();
  expect((w.get('input[type=checkbox]').element as HTMLInputElement).checked).toBe(true);
  await update().trigger('click');
  expect(mocks.post.mock.calls[0][1].attributes).toBeUndefined();
  w.unmount();
});

it('sends only explicit overrides for a wide dataset', async () => {
  mocks.get.mockResolvedValueOnce({ data: { state: 'not_configured' } })
    .mockResolvedValueOnce({ headers: { 'x-spectra-grant': 'none' }, data: { attributes: Array.from({ length: 257 }, (_, i) =>
      ({ name: 'column' + i, default: 'open' })) } });
  const w = open();
  await flushPromises();
  await w.get('input[value=results]').setValue(true);
  await w.get('input[aria-label="Send column256 only as codes"]').setValue(true);
  await button(w, 'Agree and connect').trigger('click');
  expect(mocks.post.mock.calls[0][1].attributes).toEqual({ column256: 'coded' });
  w.unmount();
});

it('refreshes stale choices on a conflicting grant and never retries a consent automatically', async () => {
  mocks.get.mockImplementation(async (url: string) => url.endsWith('/inspection-attributes')
    ? { headers: { 'x-spectra-grant': 'g' }, data: { attributes: [
      { name: 'wafer_id', default: 'coded', current: 'open' },
    ] } } : { data: { state: 'configured', pairing_id: 'pair' } });
  mocks.post.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'Grant changed' } } });
  const w = open({ directory: [grant()] });
  await flushPromises();
  await w.get('input[value=results]').setValue(true);
  await button(w, 'Agree and update').trigger('click');
  await flushPromises();
  expect(mocks.post).toHaveBeenCalledOnce();
  expect(mocks.post.mock.calls[0][1].attributes).toEqual({ wafer_id: 'open' });
  expect(mocks.post.mock.calls[0][2].headers['X-Spectra-Grant']).toBe('g');
  expect(button(w, 'Agree and update').attributes('disabled')).toBeDefined();
  expect(mocks.get.mock.calls.filter(([url]) => url.endsWith('/inspection-attributes'))).toHaveLength(2);
  w.unmount();
});

it('refuses data access if the browser cannot read the reviewed grant header', async () => {
  mocks.get.mockResolvedValueOnce({ data: { state: 'configured', pairing_id: 'pair' } })
    .mockResolvedValueOnce({ data: { attributes: [{ name: 'supplier', default: 'open', current: 'coded' }] } });
  const w = open({ directory: [grant()] });
  await flushPromises();
  await w.get('input[value=results]').setValue(true);
  expect(button(w, 'Agree and update').attributes('disabled')).toBeDefined();
  expect(mocks.post).not.toHaveBeenCalled();
  w.unmount();
});

const conflict = { state: 'blocked', problem: 'conflict', reset_revision: 'a'.repeat(64) };

it('resets in one click and returns to setup without granting access', async () => {
  mocks.get.mockResolvedValueOnce({ data: { ...conflict, reset_revokes_access: true } });
  mocks.post.mockResolvedValueOnce({ data: { credential_removed: true } });
  const w = open();
  await flushPromises();
  expect(w.text()).toContain('all projects');
  expect(mocks.post).not.toHaveBeenCalled();
  await button(w, 'Reset connection').trigger('click');
  await flushPromises();
  expect(mocks.post).toHaveBeenCalledOnce();
  expect(mocks.post).toHaveBeenCalledWith('/claude-desktop/reset',
    { revision: conflict.reset_revision }, { headers: { 'X-Spectra-Workbench': 'inspection' } });
  expect(w.emitted('changed')).toHaveLength(1);
  expect(w.text()).toContain('Connection reset');
  expect(button(w, 'Agree and connect').attributes('disabled')).toBeDefined();
  w.unmount();
});

it('refreshes if Claude changed the entry and never retries automatically', async () => {
  mocks.get.mockImplementation(async () => ({ data: conflict }));
  mocks.post.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'changed' } } });
  const w = open();
  await flushPromises();
  expect(w.text()).toContain('Other connections keep their access');
  await button(w, 'Reset connection').trigger('click');
  await flushPromises();
  expect(mocks.post).toHaveBeenCalledOnce();
  expect(w.text()).toContain('changed while');
  expect(button(w, 'Confirm reset')).toBeUndefined();
  expect(button(w, 'Reset connection')).toBeDefined();
  w.unmount();
});

it('keeps the last status when a refresh fails and never blames Claude', async () => {
  mocks.get.mockResolvedValue({ data: { state: 'configured', pairing_id: 'pair' } });
  const w = open({ directory: [grant()] });
  await flushPromises();
  mocks.get.mockRejectedValueOnce(new Error('timeout'));
  vi.advanceTimersByTime(5000);
  await flushPromises();
  expect(w.text()).toContain('Access granted');
  expect(w.text()).toContain('Could not refresh');
  expect(w.text()).not.toContain('settings changed');
  expect(w.emitted('pairing')).toEqual([['pair']]);
  await button(w, 'Check again').trigger('click');
  await flushPromises();
  expect(w.text()).not.toContain('Could not refresh');
  w.unmount();
});

it('reports a finished reset even if the refresh after it fails', async () => {
  mocks.get.mockResolvedValueOnce({ data: conflict });
  mocks.post.mockResolvedValueOnce({ data: { credential_removed: true } });
  const w = open();
  await flushPromises();
  mocks.get.mockRejectedValue(new Error('timeout'));
  await button(w, 'Reset connection').trigger('click');
  await flushPromises();
  expect(w.text()).toContain('Connection reset');
  expect(w.text()).toContain('Could not refresh');
  expect(w.text()).not.toContain('settings changed');
  expect(button(w, 'Reset connection')).toBeUndefined();
  w.unmount();
});

it('offers a retry when the first status request fails', async () => {
  mocks.get.mockImplementation(async () => { throw new Error('timeout'); });
  const w = open();
  await flushPromises();
  expect(w.text()).toContain('Could not load the connection status');
  expect(w.text()).not.toContain('No access');
  expect(w.find('input').exists()).toBe(false);
  mocks.get.mockResolvedValue({ data: conflict });
  await button(w, 'Check again').trigger('click');
  await flushPromises();
  expect(w.text()).not.toContain('Could not load');
  expect(button(w, 'Reset connection')).toBeDefined();
  w.unmount();
});

it('does not ask to reconnect when the other installation still has access', async () => {
  let reset = false;
  mocks.get.mockImplementation(async (url: string) => url === '/claude-desktop'
    ? { data: reset ? { state: 'configured', pairing_id: 'pair' } : conflict }
    : { data: { attributes: [] }, headers: { 'x-spectra-grant': 'g' } });
  mocks.post.mockImplementationOnce(async () => {
    reset = true;
    return { data: { credential_removed: true } };
  });
  const w = open({ directory: [grant({ last_success: new Date().toISOString() })] });
  await flushPromises();
  await button(w, 'Reset connection').trigger('click');
  await flushPromises();
  expect(w.text()).toContain('Access granted');
  expect(w.text()).not.toContain('reconnect');
  w.unmount();
});

it('removes old project entries without resetting a working connection', async () => {
  let removed = false;
  mocks.get.mockImplementation(async (url: string) => url === '/claude-desktop'
    ? { data: { state: 'configured', pairing_id: 'pair', reset_revision: removed ? null : conflict.reset_revision } }
    : { data: { attributes: [] }, headers: { 'x-spectra-grant': 'g' } });
  mocks.post.mockImplementationOnce(async () => {
    removed = true;
    return { data: { credential_removed: true } };
  });
  const w = open({ directory: [grant()] });
  await flushPromises();
  await button(w, 'Remove old connections').trigger('click');
  await flushPromises();
  expect(mocks.post).toHaveBeenCalledOnce();
  expect(button(w, 'Remove old connections')).toBeUndefined();
  expect(w.text()).toContain('Old connections removed');
  const requests = mocks.get.mock.calls.length;
  await vi.advanceTimersByTimeAsync(10000);
  await flushPromises();
  expect(mocks.get.mock.calls.length).toBeGreaterThan(requests);
  expect(w.text()).toContain('Quit and reopen Claude Desktop');
  expect(w.text()).toContain('Access granted');
  expect(w.text()).not.toContain('reconnect');
  w.unmount();
});
