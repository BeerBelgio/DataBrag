// Nucleo puro del collector Garden, estratto da collect-metrics.mjs del DES
// privato storico (22/12/2026). Nessuna rete, nessuna scrittura.
import {meaningfulSnapshotChanged} from './metric-change.mjs';

const BOT = /\[bot\]/i;

// Riduce le risposte GitHub di una repository ai contatori e alla timeline.
export function summarizeRepository(name, {releases = [], commits = [], prs = [], runs = []}) {
  const published = releases.filter(x => !x.draft && !x.prerelease);
  const humans = commits.filter(x =>
    !BOT.test((x.author?.login || '') + ' ' + (x.commit?.author?.name || '')));
  const merged = prs.filter(x => x.merged_at);
  const successful = runs.filter(x => x.name === 'pages build and deployment' &&
    x.status === 'completed' && x.conclusion === 'success' &&
    x.head_branch === 'main' && x.head_sha);
  const deployments = new Map();
  for (const x of successful) {
    const value = {id: x.head_sha, date: x.run_started_at || x.created_at || null};
    const old = deployments.get(value.id);
    if (!old || (!old.date && value.date) || (old.date && value.date && value.date < old.date))
      deployments.set(value.id, value);
  }
  return {
    name,
    main_commits: humans,
    merged_prs: merged,
    releases: new Set(published.map(x => x.tag_name)).size,
    commits: new Set(humans.map(x => x.sha)).size,
    merged: new Set(merged.map(x => x.number)).size,
    deployed: new Set(successful.map(x => x.head_sha)).size,
    timeline: {
      releases: published.map(x => ({id: x.tag_name, date: x.published_at || null})),
      commits: humans.map(x => ({id: x.sha, date: x.commit?.committer?.date || null})),
      merges: merged.map(x => ({id: x.number, date: x.merged_at})),
      deploys: [...deployments.values()],
    },
  };
}

// Compone le metriche sul record precedente. Restituisce anche se è cambiato
// qualcosa di significativo (i timestamp non contano).
export function assembleMetrics({previous, results, events, des, asOf, owner, names}) {
  const snapshot = structuredClone(previous);
  const m = snapshot.metrics;
  const make = (value, source, quality = 'DIRECT_VERIFIED', extra = {}) =>
    ({value, source, quality, observed_at: asOf, ...extra});
  const total = (key) => results.reduce((n, x) => n + x[key], 0);
  const desResult = results.find(x => x.name === 'Digital-EcoSystem');

  m['github.releases'] = make(total('releases'), 'GitHub Releases (all 4 authorized repositories)');
  m['github.human_commits'] = make(total('commits'), 'GitHub main branch, bot authors excluded');
  m['des.merged_prs'] = make(desResult.merged, 'GitHub merged PRs in DES');

  const deployRepos = names.filter(n => n !== 'Digital-EcoSystem');
  const byRepo = Object.fromEntries(deployRepos.map(r =>
    [owner + '/' + r, results.find(x => x.name === r).deployed]));
  const deploys = total('deployed');
  m['github.successful_deploys'] = make(deploys,
    'GitHub Pages successful main head SHA, unique per repository',
    'DIRECT_VERIFIED', {by_repository: byRepo});

  const unique = events.filter(x => x.primary_type === 'build_delivered');
  const localOnly = unique.filter(x =>
    ['index-html-bridge', 'bridge', 'consequence-of-time'].includes(x.project_slug));
  const unresolved = unique.length - localOnly.length;
  m['collab.builds_delivered'] = make(unique.length, 'METRIC-EVENTS.json',
    'VERIFIED_ONLY_DOCUMENTED_LOWER_BOUND', {verified_count: unique.length, partial_count: 0});
  m['builds.local_only'] = make(localOnly.length, 'Verified separate Max for Live device archives');
  m['builds.unresolved'] = make(unresolved, 'Website candidates require commit-to-deploy link',
    'EXCLUDED_UNRESOLVED');
  m['builds.total_visualized'] = make(deploys + localOnly.length,
    'Successful Pages deployments + independent device builds',
    'CONSERVATIVE_DEDUPLICATED',
    {deploys, local_only: localOnly.length, unresolved_excluded: unresolved});

  const types = {
    local_patch_revision: 'collab.local_patch_revisions',
    test_session: 'collab.test_sessions',
    technical_handoff: 'collab.technical_handoffs',
    milestone: 'collab.milestones',
  };
  for (const [kind, key] of Object.entries(types)) {
    const n = events.filter(x => x.primary_type === kind).length;
    m[key] = make(n, 'METRIC-EVENTS.json',
      'VERIFIED_ONLY_DOCUMENTED_LOWER_BOUND', {verified_count: n, partial_count: 0});
  }

  for (const [key, value, source] of [
    ['des.projects', des.projects, 'DES Control Room: STATUS'],
    ['des.activities', des.activities, 'DES Control Room: NEXT-STEPS task IDs'],
    ['des.projects_with_artifact', des.projects_with_artifact, 'DES Control Room: artifact ref'],
    ['des.projects_with_release', des.projects_with_release, 'DES Control Room: release ref'],
  ]) m[key] = make(value, source, 'DERIVED_DES_DASHBOARD');
  m['des.changelog_sections'] = make(des.changelog_sections, 'PROJECTS changelog headings',
    'DOCUMENTARY_SECTION_COUNT');

  snapshot.public_export_allowed = false;
  snapshot.visibility = 'PRIVATE';
  snapshot.active_event_counts = {verified: events.length, partial: 0, excluded_after_review: 13};

  const changed = meaningfulSnapshotChanged(previous, snapshot);
  if (changed) snapshot.as_of = asOf;
  return {snapshot, changed};
}
