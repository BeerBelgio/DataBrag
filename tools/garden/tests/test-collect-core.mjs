import assert from 'node:assert/strict';
import {test} from 'node:test';
import {summarizeRepository, assembleMetrics} from '../collect-core.mjs';

const releases = [
  {tag_name: 'v1', draft: false, prerelease: false, published_at: '2026-12-01'},
  {tag_name: 'v2', draft: true, prerelease: false, published_at: '2026-12-02'},
  {tag_name: 'v3', draft: false, prerelease: true, published_at: '2026-12-03'},
];
const commits = [
  {sha: 'a', author: {login: 'matte'}, commit: {author: {name: 'Matte'}, committer: {date: '2026-12-01'}}},
  {sha: 'b', author: {login: 'dependabot[bot]'}, commit: {author: {name: 'dependabot[bot]'}, committer: {date: '2026-12-02'}}},
  {sha: 'a', author: {login: 'matte'}, commit: {author: {name: 'Matte'}, committer: {date: '2026-12-01'}}},
];
const prs = [{number: 1, merged_at: '2026-12-01'}, {number: 2, merged_at: null}];
const runs = [
  {name: 'pages build and deployment', status: 'completed', conclusion: 'success', head_branch: 'main', head_sha: 'x', run_started_at: '2026-12-05'},
  {name: 'pages build and deployment', status: 'completed', conclusion: 'success', head_branch: 'main', head_sha: 'x', run_started_at: '2026-12-01'},
  {name: 'pages build and deployment', status: 'completed', conclusion: 'failure', head_branch: 'main', head_sha: 'y'},
  {name: 'other', status: 'completed', conclusion: 'success', head_branch: 'main', head_sha: 'z'},
];

test('summarizeRepository conta solo ciò che è pubblicato e verificato', () => {
  const s = summarizeRepository('index-html', {releases, commits, prs, runs});
  assert.equal(s.releases, 1);
  assert.equal(s.commits, 1);
  assert.equal(s.merged, 1);
  assert.equal(s.deployed, 1);
  assert.deepEqual(s.timeline.deploys, [{id: 'x', date: '2026-12-01'}]);
  assert.deepEqual(s.timeline.releases, [{id: 'v1', date: '2026-12-01'}]);
});

const previous = {
  as_of: '2026-12-21', visibility: 'PUBLIC', public_export_allowed: true,
  active_event_counts: {verified: 0, partial: 0, excluded_after_review: 13}, metrics: {},
};
const results = [
  summarizeRepository('beerbelgio.github.io', {runs}),
  summarizeRepository('index-html', {runs}),
  summarizeRepository('b4-m4l', {runs}),
  summarizeRepository('Digital-EcoSystem', {prs}),
];
const events = [
  {primary_type: 'build_delivered', project_slug: 'bridge'},
  {primary_type: 'build_delivered', project_slug: 'index-html-bridge'},
  {primary_type: 'build_delivered', project_slug: 'altro'},
  {primary_type: 'test_session', project_slug: 'x'},
  {primary_type: 'milestone', project_slug: 'x'},
];
const des = {projects: 10, activities: 8, projects_with_artifact: 10,
  projects_with_release: 4, changelog_sections: 85};

test('assembleMetrics compone contatori, scomposizione e metriche DES', () => {
  const {snapshot, changed} = assembleMetrics({previous, results, events, des,
    asOf: '2026-12-22', owner: 'BeerBelgio',
    names: ['beerbelgio.github.io', 'index-html', 'b4-m4l', 'Digital-EcoSystem']});
  const m = snapshot.metrics;
  assert.equal(changed, true);
  assert.equal(m['github.releases'].value, 0);
  assert.equal(m['github.human_commits'].value, 0);
  assert.equal(m['des.merged_prs'].value, 1);
  assert.equal(m['github.successful_deploys'].value, 3);
  assert.deepEqual(m['github.successful_deploys'].by_repository,
    {'BeerBelgio/beerbelgio.github.io': 1, 'BeerBelgio/index-html': 1, 'BeerBelgio/b4-m4l': 1});
  assert.equal(m['collab.builds_delivered'].value, 3);
  assert.equal(m['builds.local_only'].value, 2);
  assert.equal(m['builds.unresolved'].value, 1);
  assert.equal(m['builds.total_visualized'].value, 5);
  assert.equal(m['builds.total_visualized'].unresolved_excluded, 1);
  assert.equal(m['collab.test_sessions'].value, 1);
  assert.equal(m['collab.milestones'].value, 1);
  assert.equal(m['des.projects'].value, 10);
  assert.equal(m['des.changelog_sections'].value, 85);
  assert.equal(snapshot.visibility, 'PRIVATE');
  assert.equal(snapshot.active_event_counts.verified, 5);
});

test('un cambio di soli timestamp non riscrive lo snapshot', () => {
  const first = assembleMetrics({previous, results, events, des, asOf: '2026-12-22',
    owner: 'BeerBelgio', names: ['beerbelgio.github.io', 'index-html', 'b4-m4l', 'Digital-EcoSystem']});
  const second = assembleMetrics({previous: first.snapshot, results, events: [...events], des,
    asOf: '2026-12-23', owner: 'BeerBelgio',
    names: ['beerbelgio.github.io', 'index-html', 'b4-m4l', 'Digital-EcoSystem']});
  assert.equal(second.changed, false);
});
