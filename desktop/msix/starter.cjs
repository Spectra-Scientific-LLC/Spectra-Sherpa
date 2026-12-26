'use strict';
const {Backend} = require('../electron/backend.cjs');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const assert = require('node:assert/strict');
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'kaiser-rehearsal-'));
const credentialKey = require('node:crypto').randomBytes(32).toString('base64url') + '=';
async function session(fn) {
  const backend = new Backend(process.argv[2], [...process.argv.slice(3), '--data-dir', profile], {credentialKey});
  try {
    const base = await backend.start();
    return await fn(async (route, data) => {
      const r = await fetch(base + '/api/v1/' + route, {
        headers: {'X-Spectra-Desktop-Token': backend.secret, 'content-type': 'application/json', Origin: base},
        method: data ? 'POST' : 'GET', body: JSON.stringify(data)
      });
      assert(r.ok, route + ' HTTP ' + r.status);
      return r.json();
    });
  } finally { await backend.stop(); }
}
async function main() {
  const slug = 'pub-lange-2025-glucose-kaiser';
  const result = await session(async api => {
    await api('workflow-templates/compatibility-matrix');
    const {templates} = await api('workflow-templates?limit=200');
    const starter = templates.find(t => t.slug === slug);
    assert(starter);
    const project = await api('projects', {name: 'Kaiser rehearsal'});
    const workflow = await api('workflow-templates/' + starter.id + '/instantiate',
      {project_id: project.id, workflow_name: starter.name, launch_mode: 'example'});
    const run = await api('workflows/' + workflow.id + '/execute', {});
    assert.equal(run.status, 'completed');
    return 'runs/' + run.run_id + '/outputs/cv_1/default?project_id=' + project.id;
  });
  const {value} = await session(api => api(result));
  assert.equal(value.n_samples, 102);
  assert.equal(value.folds, 5);
  assert(Math.abs(value.selected.q2 - 0.908) <= 0.002);
  console.log(JSON.stringify({slug, reopened: true, n: value.n_samples, folds: value.folds, q2: value.selected.q2}));
}
main().catch(e => { console.error(e); process.exitCode = 1; });
