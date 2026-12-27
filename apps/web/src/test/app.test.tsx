import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import {
  DEFAULT_EFFECTIVE_CONFIG,
  EffectiveVideoConfigSchema,
  SAMPLE_VIDEOS,
  VideoSchema,
  estimatePacedDuration,
  mapOrigToPaced,
  mapPacedToOrig,
} from '@kural/shared-types';
import { VoiceStudioPanel } from '@kural/ui';
import { App } from '../App';
import { CadenceController } from '../lib/livePacer';

function renderRoute(initialEntry: string) {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  // Prevent live network requests during unit tests; Studio falls back cleanly to sample data
  vi.stubGlobal(
    'fetch',
    vi.fn().mockRejectedValue(new Error('offline in unit test')),
  );
});

describe('@kural/shared-types contracts', () => {
  it('validates sample videos and effective config with Zod', () => {
    for (const v of SAMPLE_VIDEOS) {
      expect(VideoSchema.parse(v).id).toBe(v.id);
    }
    const cfg = EffectiveVideoConfigSchema.parse(DEFAULT_EFFECTIVE_CONFIG);
    expect(cfg.pacing.pause_floor_ms).toBeGreaterThanOrEqual(150);
    expect(cfg.compute_budget.monthly_budget_usd).toBe(15);
  });

  it('recalculates smart paced duration dynamically from pause floor', () => {
    const tighter = estimatePacedDuration(5040, {
      ...DEFAULT_EFFECTIVE_CONFIG.pacing,
      pause_floor_ms: 150,
    });
    const looser = estimatePacedDuration(5040, {
      ...DEFAULT_EFFECTIVE_CONFIG.pacing,
      pause_floor_ms: 450,
    });
    expect(tighter.saved_pct).toBeGreaterThan(looser.saved_pct);
    expect(tighter.paced_sec).toBeLessThan(looser.paced_sec);
  });

  it('maps original and paced timestamps monotonically with <=10ms round-trip error', () => {
    const timeMap = [
      [0, 0],
      [2000, 1600],
      [5000, 2600],
      [8000, 5000],
    ];
    // Exact anchors
    expect(mapOrigToPaced(timeMap, 0)).toBe(0);
    expect(mapOrigToPaced(timeMap, 2000)).toBe(1600);
    expect(mapOrigToPaced(timeMap, 8000)).toBe(5000);
    expect(mapPacedToOrig(timeMap, 2600)).toBe(5000);

    // Mid-segment linear interpolation
    expect(mapOrigToPaced(timeMap, 1000)).toBe(800);
    expect(mapPacedToOrig(timeMap, 2100)).toBe(3500);

    // Clamping below 0 and past end
    expect(mapOrigToPaced(timeMap, -500)).toBe(0);
    expect(mapOrigToPaced(timeMap, 99999)).toBe(5000);
    expect(mapPacedToOrig(timeMap, -200)).toBe(0);
    expect(mapPacedToOrig(timeMap, 99999)).toBe(8000);

    // Round-trip accuracy across interior samples
    for (const sampleMs of [250, 1234, 2400, 4125, 6500, 7777]) {
      const roundtrip = mapPacedToOrig(timeMap, mapOrigToPaced(timeMap, sampleMs));
      expect(Math.abs(roundtrip - sampleMs)).toBeLessThanOrEqual(10);
    }
  });
});

describe('Public Landing Page (/)', () => {
  it('renders Direction A landing page with zero-cost interactive demo and script switcher', () => {
    renderRoute('/');
    expect(
      screen.getByRole('heading', {
        name: /Multilingual transcripts, cadence-honest pacing/i,
      }),
    ).toBeInTheDocument();
    expect(screen.getByText('Sample demo data')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Open Studio/i })).toBeInTheDocument();

    // Switch script from Codemix to English
    fireEvent.click(screen.getByRole('button', { name: 'English' }));
    expect(
      screen.getByText(/In the fourth verse of Thiruppavai/i),
    ).toBeInTheDocument();
  });
});

describe('Studio Workspace (/app)', () => {
  it('hydrates URL-backed state (?mode=read&script=native) and switches discourses', () => {
    renderRoute('/app?mode=read&script=native');
    expect(
      screen.getByRole('heading', { name: /Thiruppavai Pasuram 4/i }),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/ஆண்டாள் திருப்பாவை/i).length).toBeGreaterThan(0);

    // Switch to Swami Sarvapriyananda
    fireEvent.click(screen.getByText('Swami Sarvapriyananda'));
    expect(
      screen.getByRole('heading', { name: /Drg-Drsya-Viveka/i }),
    ).toBeInTheDocument();
  });

  it('enforces explicit dollar confirmation gate and per-job cost cap in Voice Studio', () => {
    const onConfirm = vi.fn();
    render(
      <VoiceStudioPanel perJobCostCapUsd={1.0} onConfirmRender={onConfirm} />,
    );

    const approveBtn = screen.getByRole('button', { name: /Approve & Render/i });
    expect(approveBtn).toBeDisabled();

    // Check explicit confirmation checkbox
    const checkbox = screen.getByRole('checkbox');
    fireEvent.click(checkbox);
    expect(approveBtn).toBeEnabled();

    // Turning on MuseTalk 1.5 (+$0.85 -> $1.27 total) exceeds $1.00 cap and disables Approve
    const lipsyncSwitch = screen.getByRole('switch', {
      name: /Enable MuseTalk 1.5 GPU Lip-Sync/i,
    });
    fireEvent.click(lipsyncSwitch);
    expect(screen.getByText(/Exceeds \$1\.00 cap/i)).toBeInTheDocument();
    expect(approveBtn).toBeDisabled();
  });

  it('hides disabled workspace tabs live when toggled in Settings', () => {
    renderRoute('/app?mode=settings');
    expect(screen.getAllByRole('button', { name: /Voice/i }).length).toBeGreaterThan(0);

    const voiceToggle = screen.getByRole('switch', {
      name: /Toggle Voice Accent Studio/i,
    });
    fireEvent.click(voiceToggle);

    // Rail & mobile Voice tab should now be hidden
    expect(screen.queryByRole('button', { name: /^Voice/i })).not.toBeInTheDocument();
  });

  it('renders real preview <audio> in VoiceStudioPanel and resets when accent changes', async () => {
    const onGeneratePreview = vi.fn().mockResolvedValue({
      estimatedTotalUsd: 0.42,
      previewCostUsd: 0,
      previewUrl: '/samples/dushyanth-04-voice-american.mp3',
      previewLabel: 'American (ElevenLabs VC v2 demo)',
    });
    render(
      <VoiceStudioPanel
        perJobCostCapUsd={1.0}
        originalAudioUrl="/samples/dushyanth-04-orig.m4a"
        isSample
        onGeneratePreview={onGeneratePreview}
      />,
    );

    expect(screen.queryByLabelText('30-second voice preview audio')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Play 30s sample/i }));

    await waitFor(() => {
      const audio = screen.getByLabelText('30-second voice preview audio') as HTMLAudioElement;
      expect(audio.getAttribute('src')).toBe('/samples/dushyanth-04-voice-american.mp3');
    });
    expect(
      screen.getByRole('button', { name: /Converted: American \(ElevenLabs VC v2 demo\)/i }),
    ).toBeInTheDocument();
    expect(onGeneratePreview).toHaveBeenCalledWith(
      expect.objectContaining({
        audioProvider: 'elevenlabs_vc_v2',
        targetAccent: 'american',
      }),
    );

    // Changing target accent clears stale preview audio
    fireEvent.change(screen.getByLabelText('Target accent'), {
      target: { value: 'british' },
    });
    expect(screen.queryByLabelText('30-second voice preview audio')).not.toBeInTheDocument();
  });

  it('ramps CadenceController smoothly through SPEECH, BREATH_HOLD, and SILENCE_RAMP', () => {
    const ctrl = new CadenceController({
      ...DEFAULT_EFFECTIVE_CONFIG.pacing,
      base_speed: 1.2,
      pause_floor_ms: 200,
      silence_speed: 2.6,
      vad_threshold: 0.5,
    });
    expect(ctrl.step(0.9, 50).mode).toBe('SPEECH');
    expect(ctrl.step(0.1, 100).mode).toBe('BREATH_HOLD');
    const ramped = ctrl.step(0.1, 150);
    expect(ramped.mode).toBe('SILENCE_RAMP');
    expect(ramped.currentRate).toBeGreaterThan(1.2);
  });

  it('wires bundled real audio sources on Pace and Car Listen sample routes', () => {
    renderRoute('/app?mode=pace&script=english');
    const audioEl = document.querySelector('audio') as HTMLAudioElement;
    expect(audioEl).not.toBeNull();
    expect(audioEl.getAttribute('src')).toBe('/samples/dushyanth-04-paced.m4a');

    fireEvent.click(screen.getByRole('button', { name: 'Original' }));
    expect(audioEl.getAttribute('src')).toBe('/samples/dushyanth-04-orig.m4a');
  });

  it('renders Passkeys enrollment controls in Settings using outline button styling', () => {
    renderRoute('/app?mode=settings');
    expect(screen.getByRole('heading', { name: /Passkeys \(Touch ID \/ Face ID\)/i })).toBeInTheDocument();
    const registerBtn = screen.getByRole('button', { name: /Register passkey/i });
    expect(registerBtn).toHaveClass('kural-btn-outline');
    fireEvent.click(registerBtn);
    expect(
      screen.getByText(/Sign in to register a WebAuthn passkey/i),
    ).toBeInTheDocument();
  });

  it('shows graceful Passkey notice on /login when WebAuthn is unavailable', () => {
    renderRoute('/login');
    const passkeyBtn = screen.getByRole('button', { name: /Sign in with Passkey/i });
    fireEvent.click(passkeyBtn);
    expect(
      screen.getByText(/does not support WebAuthn Passkeys/i),
    ).toBeInTheDocument();
  });
});

describe('Mandatory States Review Route (/states)', () => {
  it('renders all 7 required desktop and mobile UI states', () => {
    renderRoute('/states');
    expect(screen.getByRole('heading', { name: 'Empty Library' })).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Single-Shape Loading Skeleton' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'YouTube IP-Blocked Error' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Missing Sarvam Key' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Local Mac Daemon Offline Auto-Fallback' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Voice Cost Gate Over-Budget Warning' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Expired Session' })).toBeInTheDocument();
  });
});
