import { useEffect, useState, type FormEvent } from 'react';
import { Pause, Play, Plus, RotateCcw, Trash2 } from 'lucide-react';
import {
  formatMicrosUsd,
  usdToMicros,
  type BatchQueue,
  type BatchStage,
  type ChannelPreset,
} from '@kural/shared-types';

const ALL_STAGES: Array<{ id: BatchStage; label: string }> = [
  { id: 'ingest', label: 'Ingest' },
  { id: 'asr', label: 'ASR' },
  { id: 'summary', label: 'Summary' },
  { id: 'car_m4a', label: 'Car M4A' },
];

export interface QueueViewProps {
  queues: BatchQueue[];
  presets: ChannelPreset[];
  onCreateQueue: (draft: {
    name: string;
    source_type: 'playlist' | 'channel' | 'url_list';
    source_url: string;
    preset_id: string | null;
    stages: BatchStage[];
    maxItemUsd: number;
    maxTotalUsd: number;
  }) => Promise<boolean | void> | boolean | void;
  onToggleQueueStatus: (queueId: string) => void;
  onCancelQueue: (queueId: string) => void;
  onRetryQueue?: (queueId: string) => void;
}

export function QueueView({
  queues,
  presets,
  onCreateQueue,
  onToggleQueueStatus,
  onCancelQueue,
  onRetryQueue,
}: QueueViewProps) {
  const [sourceUrl, setSourceUrl] = useState('');
  const [queueName, setQueueName] = useState('');
  const [sourceType, setSourceType] = useState<'playlist' | 'channel' | 'url_list'>('playlist');
  const [presetId, setPresetId] = useState<string>('');
  const [stages, setStages] = useState<BatchStage[]>(['ingest', 'asr', 'summary', 'car_m4a']);
  const [maxItemUsd, setMaxItemUsd] = useState(0.5);
  const [maxTotalUsd, setMaxTotalUsd] = useState(3.0);
  const [submitting, setSubmitting] = useState(false);

  // Reset stale sample/deleted preset selections once live presets hydrate from SQLite.
  useEffect(() => {
    if (presetId !== '' && !presets.some((p) => p.id === presetId)) {
      setPresetId('');
    }
  }, [presetId, presets]);

  function toggleStage(stage: BatchStage) {
    setStages((prev) =>
      prev.includes(stage)
        ? prev.length > 1
          ? prev.filter((s) => s !== stage)
          : prev
        : [...prev, stage],
    );
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const url = sourceUrl.trim();
    if (!url || submitting) return;
    setSubmitting(true);
    try {
      const ok = await onCreateQueue({
        name: queueName.trim() || 'New Discourse Batch',
        source_type: sourceType,
        source_url: url,
        preset_id: presetId || null,
        stages,
        maxItemUsd,
        maxTotalUsd,
      });
      if (ok !== false) {
        setSourceUrl('');
        setQueueName('');
      }
    } catch {
      // Keep draft inputs intact so the user can fix or retry.
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      {/* Submit New Batch Queue */}
      <form className="kural-panel" onSubmit={handleSubmit}>
        <div className="kural-panel-head">
          <h2 className="kural-panel-title">Playlist &amp; Channel Batch Queue</h2>
          <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--ink-muted)' }}>
            Hard per-item &amp; per-queue dollar caps
          </span>
        </div>

        <div
          style={{
            padding: '18px',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: '14px',
          }}
        >
          <div style={{ gridColumn: '1 / -1', display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label htmlFor="queue-url" style={{ fontSize: '13px', fontWeight: 500 }}>
              YouTube playlist, channel URL, or newline-separated URLs
            </label>
            <input
              id="queue-url"
              type="text"
              className="kural-field"
              value={sourceUrl}
              disabled={submitting}
              onChange={(e) => setSourceUrl(e.target.value)}
              placeholder="https://www.youtube.com/playlist?list=PL..."
              required
            />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label htmlFor="queue-name" style={{ fontSize: '13px', fontWeight: 500 }}>
              Batch label
            </label>
            <input
              id="queue-name"
              type="text"
              className="kural-field"
              value={queueName}
              disabled={submitting}
              onChange={(e) => setQueueName(e.target.value)}
              placeholder="e.g. Margazhi Series 2026"
            />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label htmlFor="queue-source-type" style={{ fontSize: '13px', fontWeight: 500 }}>
              Source type
            </label>
            <select
              id="queue-source-type"
              className="kural-select"
              value={sourceType}
              onChange={(e) =>
                setSourceType(e.target.value as 'playlist' | 'channel' | 'url_list')
              }
            >
              <option value="playlist">YouTube Playlist</option>
              <option value="channel">YouTube Channel Feed</option>
              <option value="url_list">URL List</option>
            </select>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label htmlFor="queue-preset" style={{ fontSize: '13px', fontWeight: 500 }}>
              Channel preset
            </label>
            <select
              id="queue-preset"
              className="kural-select"
              value={presetId}
              onChange={(e) => setPresetId(e.target.value)}
            >
              <option value="">Auto-match by channel</option>
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label htmlFor="queue-item-cap" style={{ fontSize: '13px', fontWeight: 500 }}>
              Max spend per item (USD)
            </label>
            <input
              id="queue-item-cap"
              type="number"
              step="0.10"
              min="0"
              max="5"
              className="kural-field kural-mono"
              value={maxItemUsd}
              onChange={(e) => setMaxItemUsd(Math.max(0, Number(e.target.value)))}
            />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label htmlFor="queue-total-cap" style={{ fontSize: '13px', fontWeight: 500 }}>
              Max spend per queue (USD)
            </label>
            <input
              id="queue-total-cap"
              type="number"
              step="0.50"
              min="0"
              max="25"
              className="kural-field kural-mono"
              value={maxTotalUsd}
              onChange={(e) => setMaxTotalUsd(Math.max(0, Number(e.target.value)))}
            />
          </div>

          <div style={{ gridColumn: '1 / -1', display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <span style={{ fontSize: '13px', fontWeight: 500 }}>Pipeline stages</span>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
              {ALL_STAGES.map((st) => {
                const active = stages.includes(st.id);
                return (
                  <button
                    key={st.id}
                    type="button"
                    className="kural-btn-outline"
                    aria-pressed={active}
                    onClick={() => toggleStage(st.id)}
                    style={
                      active
                        ? {
                            background: 'var(--accent-soft)',
                            borderColor: 'var(--accent)',
                            color: 'var(--ink)',
                          }
                        : undefined
                    }
                  >
                    {st.label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        <div
          style={{
            padding: '14px 18px',
            borderTop: '1px solid var(--border)',
            background: 'var(--ground)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '10px',
          }}
        >
          <span style={{ fontSize: '12.5px', color: 'var(--ink-secondary)' }}>
            Items estimated over{' '}
            <span className="kural-mono">{formatMicrosUsd(usdToMicros(maxItemUsd))}</span> are skipped automatically before metered ASR/LLM runs.
          </span>
          <button type="submit" className="kural-btn-primary" disabled={submitting}>
            <Plus size={15} />
            {submitting ? 'Queuing…' : 'Queue batch'}
          </button>
        </div>
      </form>

      {/* Active & Historical Queues */}
      {queues.map((queue) => {
        const doneCount = queue.items.filter((i) => i.status === 'done').length;
        const pct =
          queue.items.length > 0 ? Math.round((doneCount / queue.items.length) * 100) : 0;
        const spentPct =
          queue.max_total_cost_micros > 0
            ? Math.min(100, Math.round((queue.spent_cost_micros / queue.max_total_cost_micros) * 100))
            : 0;
        const hasRetryable =
          queue.status !== 'cancelled' &&
          queue.items.some((i) => i.status === 'failed' || i.status === 'skipped_budget');

        return (
          <div key={queue.id} className="kural-panel">
            <div className="kural-panel-head">
              <div>
                <h3 className="kural-panel-title">{queue.name}</h3>
                <div style={{ display: 'flex', gap: '14px', fontSize: '12px', color: 'var(--ink-muted)', marginTop: '2px' }}>
                  <span>{queue.items.length} items</span>
                  <span>{doneCount} complete</span>
                </div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <span className="kural-mono" style={{ fontSize: '12.5px', color: 'var(--ink-secondary)' }}>
                  {formatMicrosUsd(queue.spent_cost_micros)} / {formatMicrosUsd(queue.max_total_cost_micros)} cap
                </span>
                {hasRetryable && onRetryQueue && (
                  <button
                    type="button"
                    className="kural-btn-outline"
                    onClick={() => onRetryQueue(queue.id)}
                  >
                    <RotateCcw size={14} />
                    Retry failed
                  </button>
                )}
                <button
                  type="button"
                  className="kural-btn-outline"
                  onClick={() => onToggleQueueStatus(queue.id)}
                >
                  {queue.status === 'running' ? <Pause size={14} /> : <Play size={14} />}
                  {queue.status === 'running' ? 'Pause' : 'Resume'}
                </button>
                <button
                  type="button"
                  className="kural-icon-btn"
                  aria-label={`Cancel ${queue.name}`}
                  onClick={() => onCancelQueue(queue.id)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>

            <div style={{ padding: '14px 18px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px' }}>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', marginBottom: '4px' }}>
                    <span style={{ color: 'var(--ink-muted)' }}>Item progress</span>
                    <span className="kural-mono">{pct}%</span>
                  </div>
                  <div style={{ height: '6px', borderRadius: 'var(--radius-pill)', background: 'var(--surface-subtle)', overflow: 'hidden' }}>
                    <div style={{ height: '100%', width: `${pct}%`, background: 'var(--jade)' }} />
                  </div>
                </div>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', marginBottom: '4px' }}>
                    <span style={{ color: 'var(--ink-muted)' }}>Budget used</span>
                    <span className="kural-mono">{spentPct}%</span>
                  </div>
                  <div style={{ height: '6px', borderRadius: 'var(--radius-pill)', background: 'var(--surface-subtle)', overflow: 'hidden' }}>
                    <div style={{ height: '100%', width: `${spentPct}%`, background: 'var(--accent)' }} />
                  </div>
                </div>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', borderTop: '1px solid var(--border)' }}>
                {queue.items.map((item) => {
                  const isException =
                    item.status === 'failed' || item.status === 'skipped_budget';
                  return (
                    <div
                      key={item.id}
                      style={{
                        padding: '10px 8px',
                        borderBottom: '1px solid var(--border)',
                        background: isException ? 'var(--warn-soft)' : 'transparent',
                        display: 'grid',
                        gridTemplateColumns: 'minmax(0, 1fr) auto auto',
                        gap: '12px',
                        alignItems: 'center',
                        fontSize: '13px',
                      }}
                    >
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {item.title ?? item.source_url}
                        </div>
                        {item.last_error && (
                          <div style={{ fontSize: '12px', color: 'var(--warn)', marginTop: '2px' }}>
                            {item.last_error}
                          </div>
                        )}
                      </div>
                      <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                        {item.actual_cost_micros > 0
                          ? formatMicrosUsd(item.actual_cost_micros)
                          : `est ${formatMicrosUsd(item.estimated_cost_micros)}`}
                      </span>
                      {isException ? (
                        <span className="kural-badge-exception">
                          {item.status === 'skipped_budget' ? 'Skipped cap' : 'Failed'}
                        </span>
                      ) : (
                        <span
                          className="kural-mono"
                          style={{
                            fontSize: '12px',
                            color: item.status === 'done' ? 'var(--jade)' : 'var(--ink-muted)',
                            fontWeight: item.status === 'done' ? 600 : 400,
                          }}
                        >
                          {item.status}
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
