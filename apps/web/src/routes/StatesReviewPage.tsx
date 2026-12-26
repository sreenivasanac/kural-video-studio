import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  KeyRound,
  Lock,
  Plus,
  ServerOff,
  ShieldAlert,
} from 'lucide-react';
import { KuralMark, VoiceStudioPanel } from '@kural/ui';

function EmptyLibraryContent({ compact = false }: { compact?: boolean }) {
  return (
    <div style={{ padding: compact ? '16px' : '24px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
      <h3 style={{ margin: 0, fontSize: compact ? '16px' : '18px', fontWeight: 600 }}>
        Your discourse library is empty
      </h3>
      <p style={{ margin: 0, fontSize: '13.5px', color: 'var(--ink-secondary)', maxWidth: '52ch' }}>
        Paste any YouTube or X link to ingest once, or open the Chrome/Comet side panel while watching to capture captions at $0.
      </p>
      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
        <input
          type="url"
          readOnly
          value=""
          placeholder="https://www.youtube.com/watch?v=..."
          aria-label="Sample empty ingest input"
          className="kural-field"
          style={{ flex: 1, minWidth: '180px' }}
        />
        <Link to="/app" className="kural-btn-primary">
          <Plus size={14} />
          Ingest URL
        </Link>
        <Link to="/app" className="kural-btn-outline">
          Load sample discourse
        </Link>
      </div>
    </div>
  );
}

function LoadingSkeletonContent({ compact = false }: { compact?: boolean }) {
  return (
    <div
      style={{
        padding: compact ? '14px' : '20px',
        display: 'grid',
        gridTemplateColumns: compact ? '1fr' : 'minmax(0, 1.5fr) minmax(240px, 1fr)',
        gap: '16px',
      }}
      aria-label="Single-shape loading skeleton"
    >
      <div className="kural-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div className="kural-skeleton" style={{ width: '170px', height: '18px' }} />
          <div className="kural-skeleton" style={{ width: '140px', height: '28px' }} />
        </div>
        {[0, 1, 2, 3].map((row) => (
          <div
            key={row}
            style={{
              display: 'grid',
              gridTemplateColumns: '52px minmax(0, 1fr)',
              gap: '12px',
              padding: '10px 0',
            }}
          >
            <div className="kural-skeleton" style={{ height: '22px' }} />
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <div className="kural-skeleton" style={{ height: '14px', width: '96%' }} />
              <div className="kural-skeleton" style={{ height: '14px', width: '74%' }} />
            </div>
          </div>
        ))}
      </div>

      {!compact && (
        <div className="kural-panel" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div className="kural-skeleton" style={{ width: '100%', aspectRatio: '16 / 9' }} />
          <div className="kural-skeleton" style={{ height: '14px', width: '88%' }} />
          <div className="kural-skeleton" style={{ height: '14px', width: '72%' }} />
          <div className="kural-skeleton" style={{ height: '14px', width: '80%' }} />
        </div>
      )}
    </div>
  );
}

function YoutubeBlockedContent({ compact = false }: { compact?: boolean }) {
  return (
    <div
      style={{
        padding: compact ? '16px' : '20px',
        background: 'var(--warn-soft)',
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
        <span style={{ fontWeight: 600, color: 'var(--warn)', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
          <ShieldAlert size={16} aria-hidden="true" />
          YouTube blocked Hetzner cloud IP (HTTP 429)
        </span>
        <span className="kural-badge-exception">Ingest Blocked</span>
      </div>
      <p style={{ margin: 0, fontSize: '13.5px', color: 'var(--ink)', lineHeight: 1.5 }}>
        Datacenter requests to YouTube are rate-limited. Recover immediately with one of these three ingestion paths:
      </p>
      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
        <Link to="/app?mode=settings" className="kural-btn-outline">
          Wake Mac M4 Pro Daemon ($0)
        </Link>
        <Link to="/#extension-guide" className="kural-btn-outline">
          Capture in Comet Side Panel ($0)
        </Link>
        <button type="button" className="kural-btn-outline">
          Use Supadata Fallback (~1 cr)
        </button>
      </div>
    </div>
  );
}

function MissingSarvamKeyContent({ compact = false }: { compact?: boolean }) {
  return (
    <div
      style={{
        padding: compact ? '16px' : '20px',
        background: 'var(--warn-soft)',
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
        <span style={{ fontWeight: 600, color: 'var(--warn)', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
          <KeyRound size={16} aria-hidden="true" />
          Missing SARVAM_API_KEY for Indic codemix ASR
        </span>
        <span className="kural-badge-exception">Key Required</span>
      </div>
      <p style={{ margin: 0, fontSize: '13.5px', color: 'var(--ink)', lineHeight: 1.5 }}>
        Add <code className="kural-mono">SARVAM_API_KEY</code> to your server <code className="kural-mono">.env</code> to run <code className="kural-mono">sarvam:saaras:v4</code> with 50-term glossaries, or fall back to local IndicConformer ($0).
      </p>
      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
        <Link to="/app?mode=settings" className="kural-btn-outline">
          Open ASR Router Settings
        </Link>
        <button type="button" className="kural-btn-outline">
          Run Local IndicConformer ($0)
        </button>
      </div>
    </div>
  );
}

function DaemonOfflineContent({ compact = false }: { compact?: boolean }) {
  return (
    <div
      style={{
        padding: compact ? '16px' : '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
        <span style={{ fontWeight: 600, color: 'var(--ink)', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
          <ServerOff size={16} aria-hidden="true" />
          Local Mac M4 Pro Daemon Offline — Auto-Fallback Active
        </span>
        <span className="kural-badge-exception">Last seen 18m ago</span>
      </div>
      <p style={{ margin: 0, fontSize: '13.5px', color: 'var(--ink-secondary)', lineHeight: 1.5 }}>
        Car M4A audio renders automatically route to Hetzner CX33 CPU. Heavy 1080p Pause-Cut MP4 jobs stay queued as <code className="kural-mono">waiting_daemon</code> so shared server CPU is never overloaded.
      </p>
      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
        <Link to="/app?mode=settings" className="kural-btn-outline">
          Check Tailscale Daemon
        </Link>
        <button type="button" className="kural-btn-outline">
          Render Car M4A on Hetzner Now
        </button>
      </div>
    </div>
  );
}

function ExpiredSessionContent({ compact = false }: { compact?: boolean }) {
  return (
    <div
      style={{
        padding: compact ? '16px' : '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '12px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        <Lock size={16} style={{ color: 'var(--warn)' }} aria-hidden="true" />
        <span style={{ fontWeight: 600, fontSize: '15px' }}>Session expired</span>
      </div>
      <p style={{ margin: 0, fontSize: '13.5px', color: 'var(--ink-secondary)', lineHeight: 1.5 }}>
        Your HttpOnly Studio session expired after inactivity. Sign in again to resume on the exact discourse and timestamp you were viewing.
      </p>
      <div>
        <Link to="/login?next=/app" className="kural-btn-outline">
          Sign in again
        </Link>
      </div>
    </div>
  );
}

interface StateSection {
  id: string;
  title: string;
  render: (compact: boolean) => React.ReactNode;
}

const STATE_SECTIONS: StateSection[] = [
  {
    id: 'empty-library',
    title: 'Empty Library',
    render: (compact) => <EmptyLibraryContent compact={compact} />,
  },
  {
    id: 'loading-skeleton',
    title: 'Single-Shape Loading Skeleton',
    render: (compact) => <LoadingSkeletonContent compact={compact} />,
  },
  {
    id: 'youtube-ip-blocked',
    title: 'YouTube IP-Blocked Error',
    render: (compact) => <YoutubeBlockedContent compact={compact} />,
  },
  {
    id: 'missing-sarvam-key',
    title: 'Missing Sarvam Key',
    render: (compact) => <MissingSarvamKeyContent compact={compact} />,
  },
  {
    id: 'daemon-offline',
    title: 'Local Mac Daemon Offline Auto-Fallback',
    render: (compact) => <DaemonOfflineContent compact={compact} />,
  },
  {
    id: 'voice-over-budget',
    title: 'Voice Cost Gate Over-Budget Warning',
    render: () => <VoiceStudioPanel perJobCostCapUsd={1.0} initialLipsync />,
  },
  {
    id: 'expired-session',
    title: 'Expired Session',
    render: (compact) => <ExpiredSessionContent compact={compact} />,
  },
];

export function StatesReviewPage() {
  return (
    <div style={{ minHeight: '100vh', background: 'var(--ground)' }}>
      <header className="landing-nav">
        <div className="landing-nav-inner">
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <span className="brand-mark-box">
              <KuralMark size={16} />
            </span>
            <div>
              <div style={{ fontWeight: 600, fontSize: '15px' }}>
                Kural UI States Review
              </div>
              <div style={{ fontSize: '12px', color: 'var(--rail-muted)' }}>
                Desktop &amp; 390px Mobile Verification Frames
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <Link
              to="/app"
              style={{
                color: 'var(--rail-ink)',
                textDecoration: 'none',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '6px',
                fontSize: '13.5px',
              }}
            >
              <ArrowLeft size={14} />
              Back to Studio
            </Link>
          </div>
        </div>
      </header>

      <main
        className="landing-container"
        style={{ paddingTop: '28px', paddingBottom: '64px', display: 'flex', flexDirection: 'column', gap: '32px' }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: '26px', fontWeight: 600, letterSpacing: '-0.02em' }}>
            All Application States
          </h1>
          <p style={{ margin: '6px 0 0', fontSize: '14px', color: 'var(--ink-secondary)' }}>
            Every empty, loading, error, offline-fallback, budget-gate, and expired-session state inspected side by side at desktop and 390px phone widths.
          </p>
        </div>

        {STATE_SECTIONS.map((sec) => (
          <section
            key={sec.id}
            id={sec.id}
            style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}
          >
            <h2
              style={{
                margin: 0,
                fontSize: '18px',
                fontWeight: 600,
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              {sec.id === 'voice-over-budget' && (
                <AlertTriangle size={16} style={{ color: 'var(--warn)' }} aria-hidden="true" />
              )}
              {sec.title}
            </h2>

            <div className="states-pair">
              <div className="states-frame">
                <div className="states-frame-head">
                  <span>Desktop Frame</span>
                  <span className="kural-mono">1440px layout</span>
                </div>
                {sec.render(false)}
              </div>

              <div className="states-frame">
                <div className="states-frame-head">
                  <span>Phone Frame</span>
                  <span className="kural-mono">390px width</span>
                </div>
                {sec.render(true)}
              </div>
            </div>
          </section>
        ))}
      </main>
    </div>
  );
}
