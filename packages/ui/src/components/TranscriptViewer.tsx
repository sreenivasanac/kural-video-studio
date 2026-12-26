import { useId, useMemo } from 'react';
import { motion, useReducedMotion } from 'motion/react';
import { Search, X } from 'lucide-react';
import {
  formatTimestamp,
  type ScriptView,
  type TranscriptSegment,
} from '@kural/shared-types';

const SCRIPT_OPTIONS: Array<{ id: ScriptView; label: string }> = [
  { id: 'codemix', label: 'Codemix' },
  { id: 'native', label: 'Native' },
  { id: 'translit', label: 'Translit' },
  { id: 'english', label: 'English' },
];

export function getSegmentText(
  segment: TranscriptSegment,
  script: ScriptView,
): string {
  switch (script) {
    case 'native':
      return segment.text_native || segment.text_codemix;
    case 'translit':
      return segment.text_translit || segment.text_codemix;
    case 'english':
      return segment.text_english || segment.text_codemix;
    case 'codemix':
    default:
      return segment.text_codemix;
  }
}

export interface TranscriptViewerProps {
  segments: TranscriptSegment[];
  script: ScriptView;
  onScriptChange: (script: ScriptView) => void;
  activeSegmentIdx: number;
  onSelectSegment: (index: number, segment: TranscriptSegment) => void;
  searchQuery?: string;
  onSearchChange?: (query: string) => void;
  showSearch?: boolean;
  title?: string;
  compact?: boolean;
  layoutIdPrefix?: string;
}

export function TranscriptViewer({
  segments,
  script,
  onScriptChange,
  activeSegmentIdx,
  onSelectSegment,
  searchQuery = '',
  onSearchChange,
  showSearch = true,
  title = 'Synchronized Transcript',
  compact = false,
  layoutIdPrefix,
}: TranscriptViewerProps) {
  const autoId = useId();
  const pillLayoutId = `${layoutIdPrefix ?? autoId}-script-pill`;
  const reduceMotion = useReducedMotion();

  const normalizedQuery = searchQuery.trim().toLowerCase();

  const filtered = useMemo(() => {
    return segments
      .map((segment, index) => ({
        segment,
        index,
        text: getSegmentText(segment, script),
      }))
      .filter(({ segment, text }) => {
        if (!normalizedQuery) return true;
        return (
          text.toLowerCase().includes(normalizedQuery) ||
          segment.text_codemix.toLowerCase().includes(normalizedQuery) ||
          (segment.text_english ?? '').toLowerCase().includes(normalizedQuery)
        );
      });
  }, [segments, script, normalizedQuery]);

  return (
    <div>
      <div className="kural-panel-head">
        <h2 className="kural-panel-title">{title}</h2>
        <div
          className="kural-seg-group"
          role="group"
          aria-label="Transcript script mode"
          style={compact ? { width: '100%', display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)' } : undefined}
        >
          {SCRIPT_OPTIONS.map((opt) => {
            const active = script === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                className="kural-seg-btn"
                aria-pressed={active}
                onClick={() => onScriptChange(opt.id)}
              >
                {active && (
                  <motion.span
                    layoutId={pillLayoutId}
                    className="kural-seg-pill"
                    transition={
                      reduceMotion
                        ? { duration: 0.01 }
                        : { duration: 0.18, ease: [0.23, 1, 0.32, 1] }
                    }
                  />
                )}
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      {showSearch && onSearchChange && (
        <div
          style={{
            padding: '10px 16px',
            borderBottom: '1px solid var(--border)',
            background: 'var(--ground)',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          <Search
            size={15}
            aria-hidden="true"
            style={{ color: 'var(--ink-muted)', flexShrink: 0 }}
          />
          <input
            type="search"
            className="kural-search-input"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Filter transcript (Tamil, Devanagari, English)…"
            aria-label="Search transcript"
            style={{
              flex: 1,
              border: 'none',
              background: 'transparent',
              outline: 'none',
              fontSize: '13.5px',
              minHeight: '28px',
            }}
          />
          {searchQuery && (
            <>
              <span
                className="kural-mono"
                style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}
              >
                {filtered.length}/{segments.length}
              </span>
              <button
                type="button"
                className="kural-icon-btn"
                style={{ width: '28px', height: '28px', minHeight: '28px' }}
                aria-label="Clear transcript search"
                onClick={() => onSearchChange('')}
              >
                <X size={14} />
              </button>
            </>
          )}
        </div>
      )}

      <div className="kural-transcript-list" role="list">
        {filtered.length === 0 ? (
          <div
            style={{
              padding: '28px 16px',
              textAlign: 'center',
              color: 'var(--ink-secondary)',
              fontSize: '13.5px',
            }}
          >
            No clauses matched “{searchQuery}”.
          </div>
        ) : (
          filtered.map(({ segment, index, text }) => {
            const isActive = index === activeSegmentIdx;
            const durSec = Math.max(
              1,
              Math.round((segment.end_ms - segment.start_ms) / 1000),
            );
            return (
              <button
                key={segment.id}
                type="button"
                role="listitem"
                aria-current={isActive ? 'true' : undefined}
                className={`kural-transcript-row ${isActive ? 'is-active' : 'is-dimmed'}`}
                onClick={() => onSelectSegment(index, segment)}
                style={
                  compact
                    ? { gridTemplateColumns: '48px minmax(0, 1fr)', padding: '10px 12px' }
                    : undefined
                }
              >
                <span className="kural-ts-stamp kural-mono">
                  {formatTimestamp(segment.start_ms)}
                </span>
                <span
                  className="kural-ts-text"
                  style={compact ? { fontSize: '13.5px', lineHeight: 1.55 } : undefined}
                >
                  {text}
                </span>
                {!compact && (
                  <span className="kural-ts-dur kural-mono">{durSec}s</span>
                )}
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
