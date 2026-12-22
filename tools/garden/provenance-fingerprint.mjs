// Impronte canoniche degli eventi. Pure: nessuna governance privata.
import {createHash} from 'node:crypto';

export function sourceFingerprint(e) {
  const canonical = [e.metric, e.source, e.id, e.occurred_at, e.time_quality];
  return createHash('sha256').update(JSON.stringify(canonical)).digest('hex');
}

export function localFingerprint(e) {
  const canonical = [e.event_id, e.occurred_at, e.project_slug, e.primary_type,
    e.evidence_state, e.source_path, e.source_section, e.evidence_reference];
  return createHash('sha256').update(JSON.stringify(canonical)).digest('hex');
}
