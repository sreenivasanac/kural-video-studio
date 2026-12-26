import React, { useMemo, useState } from 'react';
import type {
  ActiveVideoPayload,
  ScriptView,
  StructuredSummary,
  SummaryTemplateId,
} from '../../types';
import { formatCompactDuration, formatTimestamp } from '../../shared/routing';
import {
  buildExtractiveSummary,
  getSegmentTextForScript,
  SAMPLE_DISCOURSES,
  SUMMARY_TEMPLATES,
} from '../../shared/sampleData';

interface ReadTabProps {
  video: ActiveVideoPayload;
  sampleId: 'dushyanth' | 'sarvapriyananda';
  onSelectSample: (id: 'dushyanth' | 'sarvapriyananda') => void;
  script: ScriptView;
  onChangeScript: (next: ScriptView) => void;
  templateId: SummaryTemplateId;
  onChangeTemplate: (next: SummaryTemplateId) => void;
  activeTimeMs: number;
  onSeek: (timeMs: number) => void;
  onRefreshLive: () => void;
}

const SCRIPTS: Array<{ id: ScriptView; label: string }> = [
  { id: 'codemix', label: 'Codemix' },
  { id: 'native', label: 'Native' },
  { id: 'translit', label: 'Translit' },
  { id: 'english', label: 'English' },
];

export const ReadTab: React.FC<ReadTabProps> = ({
  video,
  sampleId,
  onSelectSample,
  script,
  onChangeScript,
  templateId,
  onChangeTemplate,
  activeTimeMs,
  onSeek,
  onRefreshLive,
}) => {
  const [subView, setSubView] = useState<'transcript' | 'summary'>('transcript');
  const [query, setQuery] = useState('');

  const filteredSegments = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    if (!trimmed) return video.segments;
    return video.segments.filter((seg) => {
      const display = getSegmentTextForScript(seg, script).toLowerCase();
      const codemix = seg.text_codemix.toLowerCase();
      const english = (seg.text_english ?? '').toLowerCase();
      return (
        display.includes(trimmed) ||
        codemix.includes(trimmed) ||
        english.includes(trimmed)
      );
    });
  }, [video.segments, query, script]);

  const activeSegmentId = useMemo(() => {
    if (video.segments.length === 0) return null;
    for (let i = video.segments.length - 1; i >= 0; i -= 1) {
      if (activeTimeMs >= video.segments[i].start_ms) {
        return video.segments[i].id;
      }
    }
    return video.segments[0].id;
  }, [video.segments, activeTimeMs]);

  const summary: StructuredSummary = useMemo(() => {
    if (video.isDemo) {
      return SAMPLE_DISCOURSES[sampleId].summaries[templateId];
    }
    return buildExtractiveSummary(video.segments, templateId, script);
  }, [video.isDemo, video.segments, sampleId, templateId, script]);

  return (
    <>
      {/* Active Video Header / Clearly-Labeled Sample Demo Fallback */}
      <section className="video-card" aria-label="Active video details">
        <div className="video-card-top">
          <div className="video-badges">
            <span className="pill">
              {video.platform === 'x' ? 'X Video' : 'YouTube'}
            </span>
            {video.isDemo ? (
              <span className="pill pill-demo">Sample demo data</span>
            ) : (
              <span className="pill pill-jade">
                {video.timestampGranularity === 'word'
                  ? 'Word timings'
                  : 'Caption chunks'}
              </span>
            )}
          </div>
          {!video.isDemo && (
            <button
              type="button"
              className="pill"
              onClick={onRefreshLive}
              title="Re-read captions from active tab"
            >
              Sync
            </button>
          )}
        </div>

        <h1 className="video-title" title={video.title}>
          {video.title}
        </h1>

        <div className="video-meta-row">
          <span
            style={{
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {video.channelName}
          </span>
          <span
            className="mono"
            style={{
              flexShrink: 0,
              display: 'inline-flex',
              alignItems: 'center',
              gap: '10px',
            }}
          >
            <span>
              {video.durationSec > 0 ? formatCompactDuration(video.durationSec) : 'Live'}
            </span>
            <span>{video.segments.length} cues</span>
          </span>
        </div>

        {video.isDemo && (
          <div className="demo-switcher" role="group" aria-label="Sample discourses">
            {(['dushyanth', 'sarvapriyananda'] as const).map((id) => {
              const disc = SAMPLE_DISCOURSES[id];
              return (
                <button
                  key={id}
                  type="button"
                  className="demo-chip"
                  aria-pressed={sampleId === id}
                  onClick={() => onSelectSample(id)}
                >
                  <div>{disc.label}</div>
                  <div style={{ fontSize: 10.5, color: 'var(--ink-muted)' }}>
                    {disc.langBadge}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Script Switcher (Codemix / Native / Translit / English) */}
      <div
        className="seg-group seg-group-4"
        role="group"
        aria-label="Transcript script view"
      >
        {SCRIPTS.map((item) => (
          <button
            key={item.id}
            type="button"
            className="seg-btn"
            aria-pressed={script === item.id}
            onClick={() => onChangeScript(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {/* Sub-view Switcher: Transcript vs Eightify-style Structured Summary */}
      <div
        className="seg-group seg-group-2"
        role="tablist"
        aria-label="Read mode view"
      >
        <button
          type="button"
          role="tab"
          className="seg-btn"
          aria-pressed={subView === 'transcript'}
          aria-selected={subView === 'transcript'}
          onClick={() => setSubView('transcript')}
        >
          Transcript ({video.segments.length})
        </button>
        <button
          type="button"
          role="tab"
          className="seg-btn"
          aria-pressed={subView === 'summary'}
          aria-selected={subView === 'summary'}
          onClick={() => setSubView('summary')}
        >
          Summary ({summary.points.length})
        </button>
      </div>

      {subView === 'transcript' ? (
        <>
          <div className="search-row">
            <svg
              className="search-icon"
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <circle cx="11" cy="11" r="8" />
              <line x1="21" y1="21" x2="16.65" y2="16.65" />
            </svg>
            <input
              type="search"
              className="search-input"
              placeholder="Search timestamps, terms, Tamil / Sanskrit…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Search transcript"
            />
            {query && (
              <div className="search-meta">
                <span className="mono">{filteredSegments.length}</span>
                <button
                  type="button"
                  className="search-clear"
                  onClick={() => setQuery('')}
                  aria-label="Clear search"
                >
                  ×
                </button>
              </div>
            )}
          </div>

          {filteredSegments.length === 0 ? (
            <div className="empty-note">
              {video.segments.length === 0
                ? 'No native captions found on this video yet. Click “Open in Studio ↗” to run Sarvam saaras:v4 Indic ASR.'
                : `No cues matching “${query}”.`}
            </div>
          ) : (
            <div className="transcript-list" role="list">
              {filteredSegments.map((seg) => {
                const isActive = seg.id === activeSegmentId;
                return (
                  <button
                    key={seg.id}
                    type="button"
                    role="listitem"
                    className={`transcript-row ${isActive ? 'active' : ''}`}
                    onClick={() => onSeek(seg.start_ms)}
                  >
                    <span className="ts-stamp mono">
                      {formatTimestamp(seg.start_ms)}
                    </span>
                    <span className="ts-text">
                      {seg.speaker && !video.isDemo && (
                        <span className="ts-speaker">{seg.speaker}</span>
                      )}
                      {getSegmentTextForScript(seg, script)}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </>
      ) : (
        <section className="summary-card" aria-label="Structured video summary">
          <div className="template-picker">
            <label htmlFor="kuralTemplateSelect" className="section-label">
              Template
            </label>
            <select
              id="kuralTemplateSelect"
              className="field-select"
              style={{ maxWidth: 210 }}
              value={templateId}
              onChange={(e) => onChangeTemplate(e.target.value as SummaryTemplateId)}
            >
              {SUMMARY_TEMPLATES.map((tpl) => (
                <option key={tpl.id} value={tpl.id}>
                  {tpl.label}
                </option>
              ))}
            </select>
          </div>

          {summary.points.length === 0 ? (
            <div className="empty-note">
              Open a captioned YouTube or X video, or send this video to Studio for full LLM notes.
            </div>
          ) : (
            <div className="summary-points">
              {summary.points.map((point, idx) => (
                <button
                  key={`${point.ts_ms}-${idx}`}
                  type="button"
                  className="summary-point-btn"
                  onClick={() => onSeek(point.ts_ms)}
                >
                  <span className="summary-ts mono">{point.ts_label}</span>
                  <span className="summary-text">{point.text}</span>
                </button>
              ))}
            </div>
          )}

          {summary.chapters.length > 0 && (
            <>
              <div className="section-label" style={{ marginTop: 4 }}>
                Chapters
              </div>
              <div className="summary-points">
                {summary.chapters.map((ch, idx) => (
                  <button
                    key={`${ch.start_ms}-${idx}`}
                    type="button"
                    className="summary-point-btn"
                    onClick={() => onSeek(ch.start_ms)}
                  >
                    <span className="summary-ts mono">
                      {formatTimestamp(ch.start_ms)}
                    </span>
                    <span className="summary-text">
                      {ch.title}
                      {ch.duration_label && (
                        <span
                          className="mono"
                          style={{
                            marginLeft: 6,
                            fontSize: 11,
                            color: 'var(--ink-muted)',
                          }}
                        >
                          ({ch.duration_label})
                        </span>
                      )}
                    </span>
                  </button>
                ))}
              </div>
            </>
          )}

          {summary.keyterms.length > 0 && (
            <>
              <div className="section-label" style={{ marginTop: 4 }}>
                Keyterms
              </div>
              <div className="keyterm-wrap">
                {summary.keyterms.map((term) => (
                  <button
                    key={term}
                    type="button"
                    className="keyterm-chip"
                    onClick={() => {
                      setQuery(term);
                      setSubView('transcript');
                    }}
                    title={`Filter transcript by ${term}`}
                  >
                    {term}
                  </button>
                ))}
              </div>
            </>
          )}
        </section>
      )}
    </>
  );
};
