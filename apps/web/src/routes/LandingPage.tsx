import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Chrome, ExternalLink } from 'lucide-react';
import {
  DEFAULT_EFFECTIVE_CONFIG,
  SAMPLE_DATA_LABEL,
  SAMPLE_TRANSCRIPTS,
  SAMPLE_VIDEOS,
  estimatePacedDuration,
  formatDuration,
  type ScriptView,
} from '@kural/shared-types';
import {
  KuralMark,
  TranscriptViewer,
  VadCadenceRibbon,
} from '@kural/ui';

export function LandingPage() {
  const [selectedVideoId, setSelectedVideoId] = useState(SAMPLE_VIDEOS[0].id);
  const [script, setScript] = useState<ScriptView>('codemix');
  const [activeIdx, setActiveIdx] = useState(1);
  const [pauseFloorMs, setPauseFloorMs] = useState(250);
  const [breathPadMs, setBreathPadMs] = useState(80);

  const video =
    SAMPLE_VIDEOS.find((v) => v.id === selectedVideoId) ?? SAMPLE_VIDEOS[0];
  const transcript = SAMPLE_TRANSCRIPTS[video.id];
  const pacing = {
    ...DEFAULT_EFFECTIVE_CONFIG.pacing,
    pause_floor_ms: pauseFloorMs,
    breath_pad_ms: breathPadMs,
  };
  const estimate = estimatePacedDuration(video.duration_sec ?? 5040, pacing);

  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      {/* Oxide-Verdigris Top Navigation */}
      <header className="landing-nav">
        <div className="landing-nav-inner">
          <Link
            to="/"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '10px',
              textDecoration: 'none',
              whiteSpace: 'nowrap',
              flexShrink: 0,
            }}
          >
            <span className="brand-mark-box">
              <KuralMark size={16} />
            </span>
            <span style={{ fontWeight: 600, fontSize: '15px', letterSpacing: '-0.015em' }}>
              Kural Video Studio
            </span>
          </Link>

          <nav
            aria-label="Primary navigation"
            style={{ display: 'flex', alignItems: 'center', gap: '16px', fontSize: '13.5px', flexShrink: 0 }}
          >
            <a href="#interactive-demo" className="landing-nav-hide-mobile" style={{ color: 'var(--rail-muted)', textDecoration: 'none', whiteSpace: 'nowrap' }}>
              Live Demo
            </a>
            <a href="#extension-guide" className="landing-nav-hide-mobile" style={{ color: 'var(--rail-muted)', textDecoration: 'none', whiteSpace: 'nowrap' }}>
              Extension
            </a>
            <a
              href="https://github.com/sreenivasanac/kural-video-studio"
              target="_blank"
              rel="noreferrer"
              style={{
                color: 'var(--rail-muted)',
                textDecoration: 'none',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '5px',
                whiteSpace: 'nowrap',
              }}
            >
              GitHub
              <ExternalLink size={13} aria-hidden="true" />
            </a>
            <Link
              to="/login"
              style={{
                color: 'var(--rail-ink)',
                textDecoration: 'none',
                padding: '6px 12px',
                borderRadius: 'var(--radius-md)',
                border: '1px solid rgba(242, 247, 246, 0.25)',
                fontWeight: 500,
                whiteSpace: 'nowrap',
              }}
            >
              Sign in
            </Link>
          </nav>
        </div>
      </header>

      <main style={{ flex: 1 }}>
        {/* Hero */}
        <section style={{ padding: '48px 0 36px' }}>
          <div className="landing-container">
            <div style={{ maxWidth: '720px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
              <h1
                style={{
                  margin: 0,
                  fontSize: 'clamp(30px, 4.4vw, 44px)',
                  fontWeight: 600,
                  lineHeight: 1.15,
                  letterSpacing: '-0.028em',
                  color: 'var(--ink)',
                }}
              >
                Multilingual transcripts, cadence-honest pacing, and opt-in voice control for long-form talks.
              </h1>
              <p
                style={{
                  margin: 0,
                  fontSize: '16.5px',
                  lineHeight: 1.6,
                  color: 'var(--ink-secondary)',
                  maxWidth: '58ch',
                }}
              >
                Ingest any YouTube or X discourse once. Read in Codemix, Native Tamil or Devanagari, Transliteration, or English; compress dead air without cutting natural breaths; and run summaries with strictly ToS-safe BYOK or local models.
              </p>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '12px',
                  paddingTop: '6px',
                }}
              >
                <Link to="/app" className="kural-btn-primary" style={{ minHeight: '44px', padding: '0 20px' }}>
                  Open Studio
                  <ArrowRight size={16} aria-hidden="true" />
                </Link>
                <a
                  href="https://github.com/sreenivasanac/kural-video-studio"
                  target="_blank"
                  rel="noreferrer"
                  className="kural-btn-outline"
                  style={{ minHeight: '44px', padding: '0 16px' }}
                >
                  MIT Source on GitHub
                  <ExternalLink size={14} aria-hidden="true" />
                </a>
                <Link
                  to="/states"
                  className="kural-btn-ghost"
                  style={{ minHeight: '44px' }}
                >
                  Inspect UI states
                </Link>
              </div>
            </div>
          </div>
        </section>

        {/* Zero-Cost Interactive Static Discourse Demo */}
        <section id="interactive-demo" style={{ padding: '12px 0 48px' }}>
          <div className="landing-container" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'flex-end',
                justifyContent: 'space-between',
                gap: '16px',
                flexWrap: 'wrap',
              }}
            >
              <div>
                <h2
                  style={{
                    margin: 0,
                    fontSize: '22px',
                    fontWeight: 600,
                    letterSpacing: '-0.02em',
                  }}
                >
                  Try the workspace with zero API spend
                </h2>
                <p style={{ margin: '4px 0 0', fontSize: '14px', color: 'var(--ink-secondary)' }}>
                  Switch scripts across Tamil, Devanagari, and English, or drag the pause floor to compare original vs. compressed cadence.
                </p>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <span className="kural-badge-sample">{SAMPLE_DATA_LABEL}</span>
                {SAMPLE_VIDEOS.map((item) => {
                  const active = item.id === video.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className="kural-btn-outline"
                      aria-pressed={active}
                      onClick={() => {
                        setSelectedVideoId(item.id);
                        setActiveIdx(1);
                      }}
                      style={
                        active
                          ? {
                              background: 'var(--rail-bg)',
                              color: 'var(--rail-ink)',
                              borderColor: 'var(--rail-bg)',
                            }
                          : undefined
                      }
                    >
                      {item.channel_name}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="landing-demo-grid">
              <div className="kural-panel">
                <TranscriptViewer
                  segments={transcript.segments}
                  script={script}
                  onScriptChange={setScript}
                  activeSegmentIdx={activeIdx}
                  onSelectSegment={(idx) => setActiveIdx(idx)}
                  showSearch={false}
                  title={video.title}
                  layoutIdPrefix="landing-demo"
                />
              </div>

              <div className="kural-panel">
                <div className="kural-panel-head">
                  <h3 className="kural-panel-title">Live Cadence Preview</h3>
                  <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--jade)', fontWeight: 600 }}>
                    {formatDuration(estimate.original_sec)} → {formatDuration(estimate.paced_sec)} (-{estimate.saved_pct}%)
                  </span>
                </div>
                <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
                  <VadCadenceRibbon
                    pacing={pacing}
                    origSec={video.duration_sec ?? 5040}
                    activeSegmentIdx={activeIdx}
                  />

                  <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', paddingTop: '8px', borderTop: '1px solid var(--border)' }}>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', fontWeight: 500 }}>
                        <label htmlFor="landing-pause-slider">Pause floor threshold</label>
                        <span className="kural-mono">{(pauseFloorMs / 1000).toFixed(2)}s</span>
                      </div>
                      <input
                        id="landing-pause-slider"
                        className="kural-range"
                        type="range"
                        min={150}
                        max={500}
                        step={50}
                        value={pauseFloorMs}
                        onChange={(e) => setPauseFloorMs(Number(e.target.value))}
                      />
                    </div>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', fontWeight: 500 }}>
                        <label htmlFor="landing-breath-slider">Preserved breath padding</label>
                        <span className="kural-mono">{breathPadMs}ms</span>
                      </div>
                      <input
                        id="landing-breath-slider"
                        className="kural-range"
                        type="range"
                        min={40}
                        max={160}
                        step={20}
                        value={breathPadMs}
                        onChange={(e) => setBreathPadMs(Number(e.target.value))}
                      />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Architecture & Modes Summary Table */}
        <section style={{ padding: '24px 0 44px' }}>
          <div className="landing-container">
            <div className="kural-panel">
              <div className="kural-panel-head">
                <h2 className="kural-panel-title">One pipeline feeding three decoupled modes</h2>
                <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--ink-muted)' }}>
                  Ingest once, reuse everywhere
                </span>
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table
                  style={{
                    width: '100%',
                    borderCollapse: 'collapse',
                    fontSize: '13.5px',
                    textAlign: 'left',
                  }}
                >
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border)', background: 'var(--ground)' }}>
                      <th style={{ padding: '11px 18px', fontWeight: 600 }}>Mode</th>
                      <th style={{ padding: '11px 18px', fontWeight: 600 }}>Primary Engine</th>
                      <th style={{ padding: '11px 18px', fontWeight: 600 }}>What It Produces</th>
                      <th style={{ padding: '11px 18px', fontWeight: 600 }}>Typical Cost</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr style={{ borderBottom: '1px solid var(--border)' }}>
                      <td style={{ padding: '13px 18px', fontWeight: 600 }}>Read</td>
                      <td style={{ padding: '13px 18px', color: 'var(--ink-secondary)' }}>
                        Sarvam saaras:v4 codemix + 50-term glossaries, Gemini, local IndicConformer
                      </td>
                      <td style={{ padding: '13px 18px', color: 'var(--ink-secondary)' }}>
                        4-script transcript, timestamped summaries, chapters, Q&amp;A, Markdown/SRT/VTT
                      </td>
                      <td className="kural-mono" style={{ padding: '13px 18px', color: 'var(--jade)', fontWeight: 600 }}>
                        $0 captions / ~$0.31/hr Indic
                      </td>
                    </tr>
                    <tr style={{ borderBottom: '1px solid var(--border)' }}>
                      <td style={{ padding: '13px 18px', fontWeight: 600 }}>Pace</td>
                      <td style={{ padding: '13px 18px', color: 'var(--ink-secondary)' }}>
                        Silero VAD ONNX live in browser + sonic / signalsmith-stretch on M4 Pro
                      </td>
                      <td style={{ padding: '13px 18px', color: 'var(--ink-secondary)' }}>
                        Live browser pacing, -16 LUFS Car M4A, private podcast RSS, paused-cut MP4
                      </td>
                      <td className="kural-mono" style={{ padding: '13px 18px', color: 'var(--jade)', fontWeight: 600 }}>
                        $0.00 local
                      </td>
                    </tr>
                    <tr>
                      <td style={{ padding: '13px 18px', fontWeight: 600 }}>Voice</td>
                      <td style={{ padding: '13px 18px', color: 'var(--ink-secondary)' }}>
                        ElevenLabs VC v2, Sarvam Dub, Krisp, Fish S2.1 Pro, opt-in MuseTalk 1.5 GPU
                      </td>
                      <td style={{ padding: '13px 18px', color: 'var(--ink-secondary)' }}>
                        Accent-smoothed audio or lip-synced video behind mandatory 30s preview &amp; cap gate
                      </td>
                      <td className="kural-mono" style={{ padding: '13px 18px', color: 'var(--warn)', fontWeight: 600 }}>
                        Explicit confirmation
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </section>

        {/* Chrome / Comet MV3 Extension Install Guide */}
        <section id="extension-guide" style={{ padding: '0 0 64px' }}>
          <div className="landing-container">
            <div className="kural-panel">
              <div className="kural-panel-head">
                <h2 className="kural-panel-title" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
                  <Chrome size={17} aria-hidden="true" />
                  Chrome &amp; Comet Side Panel Extension
                </h2>
                <div className="kural-mono" style={{ display: 'flex', gap: '12px', fontSize: '12px', color: 'var(--ink-muted)' }}>
                  <span>MV3</span>
                  <span>Read + $0 Live Pace</span>
                </div>
              </div>
              <div
                style={{
                  padding: '20px 18px',
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                  gap: '20px',
                }}
              >
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  <h3 style={{ margin: 0, fontSize: '14.5px', fontWeight: 600 }}>
                    Install unpacked in Chrome or Comet
                  </h3>
                  <ol
                    style={{
                      margin: 0,
                      paddingLeft: '18px',
                      fontSize: '13.5px',
                      lineHeight: 1.65,
                      color: 'var(--ink-secondary)',
                    }}
                  >
                    <li>
                      Build the extension with{' '}
                      <code className="kural-mono">pnpm build:ext</code>.
                    </li>
                    <li>
                      Open <code className="kural-mono">chrome://extensions</code> and enable Developer Mode.
                    </li>
                    <li>
                      Click Load Unpacked and select{' '}
                      <code className="kural-mono">apps/extension/dist</code>.
                    </li>
                    <li>
                      Mint a scoped Personal Access Token in Studio Settings and paste it in the side panel.
                    </li>
                  </ol>
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  <h3 style={{ margin: 0, fontSize: '14.5px', fontWeight: 600 }}>
                    Browser-first ingestion beats cloud IP blocks
                  </h3>
                  <p style={{ margin: 0, fontSize: '13.5px', lineHeight: 1.6, color: 'var(--ink-secondary)' }}>
                    The 380px side panel extracts YouTube <code className="kural-mono">json3</code> and X WebVTT captions directly from your active tab at $0, runs Silero VAD live pacing locally, and hands off full Car M4A or Voice renders to this Studio with one click.
                  </p>
                  <div style={{ paddingTop: '6px' }}>
                    <Link to="/app?mode=settings" className="kural-btn-outline">
                      Open Extension PAT Settings
                    </Link>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer
        style={{
          borderTop: '1px solid var(--border)',
          background: 'var(--surface)',
          padding: '20px 0',
          fontSize: '13px',
          color: 'var(--ink-secondary)',
        }}
      >
        <div
          className="landing-container"
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '12px',
          }}
        >
          <span>Kural Video Studio — Open-source MIT License</span>
          <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap' }}>
            <Link to="/app">Studio</Link>
            <Link to="/login">Sign in</Link>
            <Link to="/states">UI States</Link>
            <a
              href="https://github.com/sreenivasanac/kural-video-studio"
              target="_blank"
              rel="noreferrer"
            >
              GitHub
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
