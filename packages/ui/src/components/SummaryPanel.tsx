import { useState, type FormEvent } from 'react';
import { Tabs } from '@base-ui/react/tabs';
import { Send, SlidersHorizontal } from 'lucide-react';
import {
  formatTimestamp,
  type PromptTemplate,
  type QaAnswer,
  type Summary,
} from '@kural/shared-types';

export type InspectorTab = 'summary' | 'chapters' | 'keyterms' | 'qa';

export interface SummaryPanelProps {
  activeTab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  summary: Summary | null;
  templates: PromptTemplate[];
  selectedTemplateId: string;
  onTemplateChange: (templateId: string) => void;
  keyterms: string[];
  qaHistory: QaAnswer[];
  onAskQuestion: (question: string) => Promise<void> | void;
  onJumpToTimestamp: (startMs: number) => void;
  onOpenConfig?: () => void;
  isAsking?: boolean;
}

export function SummaryPanel({
  activeTab,
  onTabChange,
  summary,
  templates,
  selectedTemplateId,
  onTemplateChange,
  keyterms,
  qaHistory,
  onAskQuestion,
  onJumpToTimestamp,
  onOpenConfig,
  isAsking = false,
}: SummaryPanelProps) {
  const [questionInput, setQuestionInput] = useState('');

  const points = summary?.structured_json?.points ?? [];
  const chapters = summary?.structured_json?.chapters ?? [];
  const glossary = summary?.structured_json?.glossary ?? [];

  async function handleQaSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = questionInput.trim();
    if (!trimmed || isAsking) return;
    try {
      await onAskQuestion(trimmed);
      setQuestionInput((prev) => (prev.trim() === trimmed ? '' : prev));
    } catch {
      // Preserve draft question so user can retry without retyping.
    }
  }

  return (
    <Tabs.Root
      value={activeTab}
      onValueChange={(val) => onTabChange(val as InspectorTab)}
    >
      <Tabs.List className="kural-tabs-list" aria-label="Discourse insight tabs">
        <Tabs.Tab value="summary" className="kural-tab">
          Summary
        </Tabs.Tab>
        <Tabs.Tab value="chapters" className="kural-tab">
          Chapters
        </Tabs.Tab>
        <Tabs.Tab value="keyterms" className="kural-tab">
          Keyterms
        </Tabs.Tab>
        <Tabs.Tab value="qa" className="kural-tab">
          Q&amp;A
        </Tabs.Tab>
      </Tabs.List>

      <div style={{ padding: '16px 18px' }}>
        <Tabs.Panel value="summary">
          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            {templates.length > 0 && (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '10px' }}>
                <label
                  htmlFor="kural-summary-template-select"
                  style={{ fontSize: '12px', color: 'var(--ink-muted)', whiteSpace: 'nowrap' }}
                >
                  Prompt template
                </label>
                <select
                  id="kural-summary-template-select"
                  className="kural-select"
                  style={{ minHeight: '34px', padding: '4px 10px', maxWidth: '210px', fontSize: '12.5px' }}
                  value={selectedTemplateId}
                  onChange={(e) => onTemplateChange(e.target.value)}
                >
                  {templates.map((tpl) => (
                    <option key={tpl.id} value={tpl.id}>
                      {tpl.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {points.length > 0 ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                {points.map((pt, idx) => (
                  <div
                    key={`${pt.start_ms}-${idx}`}
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '48px minmax(0, 1fr)',
                      gap: '10px',
                      fontSize: '13.5px',
                      lineHeight: 1.55,
                      alignItems: 'baseline',
                    }}
                  >
                    <button
                      type="button"
                      className="kural-mono"
                      onClick={() => onJumpToTimestamp(pt.start_ms)}
                      style={{
                        border: 'none',
                        background: 'transparent',
                        padding: 0,
                        textAlign: 'left',
                        fontSize: '12px',
                        fontWeight: 500,
                        color: 'var(--accent)',
                      }}
                    >
                      {formatTimestamp(pt.start_ms)}
                    </button>
                    <span style={{ color: 'var(--ink)' }}>{pt.text}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p style={{ margin: 0, fontSize: '13.5px', color: 'var(--ink-secondary)' }}>
                {summary?.content_md ?? 'No structured summary generated yet.'}
              </p>
            )}
          </div>
        </Tabs.Panel>

        <Tabs.Panel value="chapters">
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            {chapters.length === 0 ? (
              <p style={{ margin: 0, fontSize: '13.5px', color: 'var(--ink-secondary)' }}>
                No chapter markers detected.
              </p>
            ) : (
              chapters.map((ch, idx) => (
                <button
                  key={`${ch.start_ms}-${idx}`}
                  type="button"
                  onClick={() => onJumpToTimestamp(ch.start_ms)}
                  className="kural-transcript-row"
                  style={{
                    gridTemplateColumns: '50px minmax(0, 1fr) auto',
                    padding: '10px 10px',
                    borderColor: 'var(--border)',
                    opacity: 1,
                  }}
                >
                  <span className="kural-ts-stamp kural-mono">
                    {formatTimestamp(ch.start_ms)}
                  </span>
                  <span style={{ fontSize: '13.5px', fontWeight: 500, color: 'var(--ink)' }}>
                    {ch.title}
                  </span>
                  {ch.duration_label && (
                    <span className="kural-ts-dur kural-mono">{ch.duration_label}</span>
                  )}
                </button>
              ))
            )}
          </div>
        </Tabs.Panel>

        <Tabs.Panel value="keyterms">
          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
              {keyterms.map((term) => (
                <span
                  key={term}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    padding: '4px 10px',
                    borderRadius: 'var(--radius-pill)',
                    border: '1px solid var(--border-strong)',
                    background: 'var(--ground)',
                    fontSize: '12.5px',
                    color: 'var(--ink)',
                  }}
                >
                  {term}
                </span>
              ))}
            </div>

            {glossary.length > 0 && (
              <div
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '8px',
                  paddingTop: '10px',
                  borderTop: '1px solid var(--border)',
                }}
              >
                {glossary.map((g) => (
                  <div key={g.term} style={{ fontSize: '13px', lineHeight: 1.45 }}>
                    <span style={{ fontWeight: 600 }}>{g.term}</span>
                    {g.script_hint && (
                      <span style={{ color: 'var(--ink-secondary)', marginLeft: '6px' }}>
                        {g.script_hint}
                      </span>
                    )}
                    <div style={{ color: 'var(--ink-secondary)', fontSize: '12.5px' }}>
                      {g.meaning}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {onOpenConfig && (
              <div>
                <button
                  type="button"
                  className="kural-btn-outline"
                  onClick={onOpenConfig}
                >
                  <SlidersHorizontal size={14} />
                  Edit keyterm pack
                </button>
              </div>
            )}
          </div>
        </Tabs.Panel>

        <Tabs.Panel value="qa">
          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {qaHistory.map((item) => (
                <div
                  key={item.id}
                  style={{
                    padding: '12px',
                    borderRadius: 'var(--radius-md)',
                    border: '1px solid var(--border)',
                    background: 'var(--ground)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '6px',
                  }}
                >
                  <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--ink)' }}>
                    {item.question}
                  </div>
                  <div style={{ fontSize: '13px', lineHeight: 1.55, color: 'var(--ink-secondary)' }}>
                    {item.answer}
                  </div>
                  {item.citations.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '2px' }}>
                      {item.citations.map((cit, i) => (
                        <button
                          key={`${cit.start_ms}-${i}`}
                          type="button"
                          onClick={() => onJumpToTimestamp(cit.start_ms)}
                          className="kural-mono"
                          style={{
                            border: '1px solid var(--accent-border)',
                            background: 'var(--accent-soft)',
                            color: 'var(--accent)',
                            borderRadius: 'var(--radius-sm)',
                            padding: '2px 7px',
                            fontSize: '11.5px',
                          }}
                        >
                          {formatTimestamp(cit.start_ms)}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>

            <form
              onSubmit={handleQaSubmit}
              style={{ display: 'flex', gap: '8px', alignItems: 'center' }}
            >
              <input
                type="text"
                className="kural-field"
                value={questionInput}
                onChange={(e) => setQuestionInput(e.target.value)}
                placeholder="Ask about a verse, term, or concept…"
                aria-label="Ask a question about this discourse"
              />
              <button
                type="submit"
                className="kural-btn-outline"
                disabled={!questionInput.trim() || isAsking}
                aria-label="Submit question"
              >
                <Send size={14} />
                Ask
              </button>
            </form>
          </div>
        </Tabs.Panel>
      </div>
    </Tabs.Root>
  );
}
