import assert from 'node:assert/strict';
import {test} from 'node:test';
import {pages, validateRegistry, runCollector} from '../collector-run.mjs';
import {requireRepository} from '../des-repository.mjs';

const REPOS = {
  'BeerBelgio/Digital-EcoSystem': {id: 1478953693, full_name: 'BeerBelgio/Digital-EcoSystem', private: false},
  'BeerBelgio/index-html': {id: 1383674086, full_name: 'BeerBelgio/index-html', private: false},
  'BeerBelgio/b4-m4l': {id: 1427040556, full_name: 'BeerBelgio/b4-m4l', private: false},
  'BeerBelgio/beerbelgio.github.io': {id: 1366402920, full_name: 'BeerBelgio/beerbelgio.github.io', private: false},
};

function makeTransport(routes) {
  const calls = [];
  async function transport(url) {
    const u = new URL(String(url));
    calls.push(u.pathname + u.search);
    const parts = u.pathname.split('/').filter(Boolean);
    const locator = parts[1] + '/' + parts[2];
    const rest = '/' + parts.slice(3).join('/');
    if (rest === '/') return Response.json(REPOS[locator]);
    const value = routes[locator + rest];
    if (value === undefined) return new Response('not found', {status: 404});
    return Response.json(typeof value === 'function' ? value(u) : value);
  }
  transport.calls = calls;
  return transport;
}

test('pages pagina finché la pagina non è piena e si ferma', async () => {
  const transport = makeTransport({
    'BeerBelgio/index-html/releases': (u) =>
      u.searchParams.get('page') === '1' ? Array.from({length: 100}, (_, i) => ({tag_name: 'v' + i})) : [{tag_name: 'x'}],
  });
  const rows = await pages(transport, 'https://api.github.com', '/repos/BeerBelgio/index-html/releases');
  assert.equal(rows.length, 101);
  assert.equal(transport.calls.length, 2);
  assert.match(transport.calls[0], /per_page=100/);
});

test('validateRegistry rifiuta eventi parziali o ID duplicati', () => {
  assert.throws(() => validateRegistry({events: [{event_id: 'a', primary_type: 'x', evidence_state: 'PARTIAL'}]}), /Partial/);
  assert.throws(() => validateRegistry({events: [
    {event_id: 'a', primary_type: 'x', evidence_state: 'VERIFIED'},
    {event_id: 'a', primary_type: 'y', evidence_state: 'VERIFIED'}]}), /Duplicate/);
  assert.equal(validateRegistry({events: [{event_id: 'a', primary_type: 'x', evidence_state: 'VERIFIED'}]}).length, 1);
});

const routes = {
  'BeerBelgio/index-html/releases': [{tag_name: 'v1', draft: false, prerelease: false, published_at: '2026-12-01'}],
  'BeerBelgio/index-html/commits': [{sha: 'a', author: {login: 'matte'}, commit: {author: {name: 'Matte'}, committer: {date: '2026-12-01'}}}],
  'BeerBelgio/index-html/pulls': [],
  'BeerBelgio/index-html/actions/runs': {workflow_runs: [{name: 'pages build and deployment', status: 'completed', conclusion: 'success', head_branch: 'main', head_sha: 'x', run_started_at: '2026-12-01'}]},
  'BeerBelgio/b4-m4l/releases': [], 'BeerBelgio/b4-m4l/commits': [], 'BeerBelgio/b4-m4l/pulls': [], 'BeerBelgio/b4-m4l/actions/runs': {workflow_runs: []},
  'BeerBelgio/beerbelgio.github.io/releases': [], 'BeerBelgio/beerbelgio.github.io/commits': [], 'BeerBelgio/beerbelgio.github.io/pulls': [], 'BeerBelgio/beerbelgio.github.io/actions/runs': {workflow_runs: []},
  'BeerBelgio/Digital-EcoSystem/releases': [], 'BeerBelgio/Digital-EcoSystem/commits': [], 'BeerBelgio/Digital-EcoSystem/pulls': [{number: 1, merged_at: '2026-12-01'}],
};

const previous = {as_of: '2026-12-21', visibility: 'PUBLIC', public_export_allowed: true,
  active_event_counts: {verified: 0, partial: 0, excluded_after_review: 13}, metrics: {}};
const registry = {events: [{event_id: 'e1', primary_type: 'test_session', evidence_state: 'VERIFIED'}]};
const des = {projects: 10, activities: 8, projects_with_artifact: 10, projects_with_release: 4, changelog_sections: 85};
const names = ['beerbelgio.github.io', 'index-html', 'b4-m4l', 'Digital-EcoSystem'];

test('runCollector orchestra identità, raccolta, sintesi e scrittura', async () => {
  const transport = makeTransport(routes);
  let written = null;
  const out = await runCollector({transport, owner: 'BeerBelgio', names,
    desLocator: 'BeerBelgio/Digital-EcoSystem', requireRepository, registry,
    previous, des, asOf: '2026-12-22', write: s => { written = s; }});
  assert.equal(out.changed, true);
  assert.equal(out.written, true);
  assert.equal(written.metrics['github.releases'].value, 1);
  assert.equal(written.metrics['github.successful_deploys'].value, 1);
  assert.equal(written.metrics['des.merged_prs'].value, 1);
  assert.equal(out.summary.github.merges, 1);
  assert.equal(transport.calls.some(c => c.startsWith('/repos/BeerBelgio/Digital-EcoSystem/actions/runs')), false);
});

test('runCollector non riscrive se nulla di significativo cambia', async () => {
  const transport = makeTransport(routes);
  let writes = 0;
  const first = await runCollector({transport, owner: 'BeerBelgio', names,
    desLocator: 'BeerBelgio/Digital-EcoSystem', requireRepository, registry,
    previous, des, asOf: '2026-12-22', write: () => { writes++; }});
  const second = await runCollector({transport, owner: 'BeerBelgio', names,
    desLocator: 'BeerBelgio/Digital-EcoSystem', requireRepository, registry,
    previous: first.snapshot, des, asOf: '2026-12-23', write: () => { writes++; }});
  assert.equal(second.changed, false);
  assert.equal(writes, 1);
});
