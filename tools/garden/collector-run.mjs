// Orchestrazione del collector Garden, portata dal DES privato storico.
// Tutte le dipendenze esterne sono iniettate: nessuna rete, nessun token,
// nessuna scrittura implicita.
import {summarizeRepository, assembleMetrics} from './collect-core.mjs';
import {temporalArtifacts, writeIfChanged} from './temporal-model.mjs';

export const API = 'https://api.github.com';

export async function pages(transport, api, route) {
  const all = [];
  for (let p = 1; p <= 30; p++) {
    const url = new URL(api + route);
    url.searchParams.set('per_page', '100');
    url.searchParams.set('page', p);
    const res = await transport(url);
    if (!res.ok) throw Error('GitHub ' + res.status + ': ' + route);
    const body = await res.json();
    const rows = Array.isArray(body) ? body : body.workflow_runs;
    if (!Array.isArray(rows)) throw Error('Unexpected GitHub response for ' + route);
    all.push(...rows);
    if (rows.length < 100) return all;
  }
  throw Error('Pagination exceeded 3000 items: ' + route);
}

export function validateRegistry(registry) {
  if (!registry || !Array.isArray(registry.events)) throw Error('Missing verified event registry');
  const events = registry.events;
  if (events.some(x => x.evidence_state !== 'VERIFIED'))
    throw Error('Partial event in active registry');
  if (events.some(x => !x.event_id || !x.primary_type) ||
      new Set(events.map(x => x.event_id)).size !== events.length)
    throw Error('Duplicate/invalid event ID or type');
  return events;
}

export async function inspectRepository({transport, api, owner, name, desLocator,
  requireRepository}) {
  const locator = name === 'Digital-EcoSystem' ? desLocator : owner + '/' + name;
  await requireRepository(transport, locator);
  const r = '/repos/' + locator + '/';
  const [releases, commits, prs, runs] = await Promise.all([
    pages(transport, api, r + 'releases'),
    pages(transport, api, r + 'commits?sha=main'),
    pages(transport, api, r + 'pulls?state=closed'),
    name === 'Digital-EcoSystem'
      ? Promise.resolve([]) : pages(transport, api, r + 'actions/runs'),
  ]);
  return summarizeRepository(name, {releases, commits, prs, runs});
}

export async function runCollector({transport, api = API, owner, names, desLocator,
  requireRepository, registry, previous, des, asOf, write, temporal}) {
  if (previous?.active_event_counts?.partial !== 0)
    throw Error('PARTIAL counter nonzero');
  const events = validateRegistry(registry);
  const results = await Promise.all(names.map(name =>
    inspectRepository({transport, api, owner, name, desLocator, requireRepository})));
  const {snapshot, changed} = assembleMetrics({
    previous, results, events, des, asOf, owner, names,
  });
  let written = false;
  if (changed && write) {
    write(snapshot);
    written = true;
  }
  const total = (key) => results.reduce((n, x) => n + x[key], 0);
  let temporalChanged = null;
  if (temporal) {
    const artifacts = temporalArtifacts({
      results, registry,
      previousLedger: temporal.previousLedger,
      previousArchive: temporal.previousArchive,
      root: temporal.root, asOf, metrics: snapshot.metrics,
    });
    temporalChanged = {
      events: writeIfChanged(temporal.paths.events, artifacts.archive),
      activities: writeIfChanged(temporal.paths.activities, artifacts.ledger),
      snapshot: writeIfChanged(temporal.paths.snapshot, artifacts.snapshot),
    };
  }
  return {
    changed,
    written,
    snapshot,
    temporalChanged,
    results,
    summary: {
      changed,
      github: {
        releases: total('releases'),
        human_commits: total('commits'),
        merges: results.find(x => x.name === 'Digital-EcoSystem').merged,
        deploys: total('deployed'),
      },
      events: events.length,
    },
  };
}
