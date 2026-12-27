import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { motion, useReducedMotion } from 'motion/react';
import {
  Activity,
  AlignLeft,
  Car,
  Database,
  Download,
  ListVideo,
  LogIn,
  Mic,
  Plus,
  Settings,
  SlidersHorizontal,
  Upload,
  X,
} from 'lucide-react';
import {
  DEFAULT_EFFECTIVE_CONFIG,
  SAMPLE_BATCH_QUEUES,
  SAMPLE_CHANNEL_PRESETS,
  SAMPLE_COST_LEDGER,
  SAMPLE_COST_SUMMARY,
  SAMPLE_DAEMON_STATUS,
  SAMPLE_DATA_LABEL,
  SAMPLE_DEVICE_MODULES,
  SAMPLE_KEYTERM_PACKS,
  SAMPLE_PATS,
  SAMPLE_PROMPT_TEMPLATES,
  SAMPLE_QA,
  SAMPLE_RENDER_JOBS,
  SAMPLE_SUMMARIES,
  SAMPLE_TRANSCRIPTS,
  SAMPLE_VIDEOS,
  SAMPLE_VOICE_PREVIEWS,
  createKuralApiClient,
  estimatePacedDuration,
  formatDuration,
  formatTimestamp,
  mapOrigToPaced,
  mapPacedToOrig,
  usdToMicros,
  type BatchQueue,
  type BatchStage,
  type ChannelPreset,
  type CostLedgerEntry,
  type CostSummary,
  type DaemonStatus,
  type DeviceModulesConfig,
  type DeviceProfile,
  type EffectiveVideoConfig,
  type HealthProbeResult,
  type KeytermPack,
  type PasskeyCredential,
  type PersonalAccessToken,
  type PromptTemplate,
  type QaAnswer,
  type RenderJob,
  type ScriptView,
  type Summary,
  type Transcript,
  type Video,
} from '@kural/shared-types';
import {
  ConfigDrawer,
  KuralMark,
  SummaryPanel,
  TranscriptViewer,
  TransportDock,
  VoiceStudioPanel,
  getSegmentText,
  type InspectorTab,
  type VoiceRenderPayload,
} from '@kural/ui';
import { PaceView, type PaceAudioMode } from './PaceView';
import { CarListenView, CAR_SPEED_RATES } from './CarListenView';
import { QueueView } from './QueueView';
import { SettingsView } from './SettingsView';
import { LiveAudioPacer, type LivePacerState } from '../../lib/livePacer';
import { createPasskeyCredential, isWebAuthnSupported } from '../../lib/webauthn';

export type WorkspaceMode = 'read' | 'pace' | 'voice' | 'car' | 'queue' | 'settings';

const VALID_MODES: WorkspaceMode[] = ['read', 'pace', 'voice', 'car', 'queue', 'settings'];
const VALID_SCRIPTS: ScriptView[] = ['codemix', 'native', 'translit', 'english'];
const VALID_TABS: InspectorTab[] = ['summary', 'chapters', 'keyterms', 'qa'];

function detectDeviceProfile(): DeviceProfile {
  if (typeof window !== 'undefined' && window.innerWidth <= 980) {
    return 'pwa_mobile';
  }
  return 'web_desktop';
}

interface PendingVoicePreview {
  jobId: string;
  confirmationToken: string;
  estimatedCostMicros: number;
  estimatedCostUsd: number;
  videoId: string;
}

export function StudioPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const reduceMotion = useReducedMotion();

  const api = useMemo(() => createKuralApiClient(''), []);
  const [backendLive, setBackendLive] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [libraryEmptyOnServer, setLibraryEmptyOnServer] = useState(false);
  const [seedingDemo, setSeedingDemo] = useState(false);

  // Domain state (seeded with clearly-labeled sample discourses for zero-cost / offline use)
  const [videos, setVideos] = useState<Video[]>(SAMPLE_VIDEOS);
  const [transcripts, setTranscripts] = useState<Record<string, Transcript>>(SAMPLE_TRANSCRIPTS);
  const [summariesByVideo, setSummariesByVideo] = useState<Record<string, Summary[]>>({});
  const [qaByVideo, setQaByVideo] = useState<Record<string, QaAnswer[]>>(SAMPLE_QA);
  const [presets, setPresets] = useState<ChannelPreset[]>(SAMPLE_CHANNEL_PRESETS);
  const [keytermPacks, setKeytermPacks] = useState<KeytermPack[]>(SAMPLE_KEYTERM_PACKS);
  const [templates, setTemplates] = useState<PromptTemplate[]>(SAMPLE_PROMPT_TEMPLATES);
  const [deviceModules, setDeviceModules] = useState<DeviceModulesConfig[]>(SAMPLE_DEVICE_MODULES);
  const [queues, setQueues] = useState<BatchQueue[]>(SAMPLE_BATCH_QUEUES);
  const [renderJobs, setRenderJobs] = useState<RenderJob[]>(SAMPLE_RENDER_JOBS);
  const [costSummary, setCostSummary] = useState<CostSummary>(SAMPLE_COST_SUMMARY);
  const [costLedger, setCostLedger] = useState<CostLedgerEntry[]>(SAMPLE_COST_LEDGER);
  const [daemonStatus, setDaemonStatus] = useState<DaemonStatus>(SAMPLE_DAEMON_STATUS);
  const [pats, setPats] = useState<PersonalAccessToken[]>(SAMPLE_PATS);
  const [passkeys, setPasskeys] = useState<PasskeyCredential[]>([]);
  const [passkeyBusy, setPasskeyBusy] = useState(false);
  const [passkeyNotice, setPasskeyNotice] = useState<string | null>(null);
  const [rssFeedUrl, setRssFeedUrl] = useState(
    'https://kural.pragnyalabs.com/rss/kural_sample_private_token/feed.xml',
  );
  const [pendingVoicePreview, setPendingVoicePreview] = useState<PendingVoicePreview | null>(null);

  const [config, setConfig] = useState<EffectiveVideoConfig>(DEFAULT_EFFECTIVE_CONFIG);
  const [configOpen, setConfigOpen] = useState(false);
  const [mobileIngestOpen, setMobileIngestOpen] = useState(false);
  const [ingestUrl, setIngestUrl] = useState('');
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const [activeSegmentIdx, setActiveSegmentIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [carSpeedIdx, setCarSpeedIdx] = useState(0);
  const [audioMode, setAudioMode] = useState<PaceAudioMode>('paced');
  const [mediaCurrentSec, setMediaCurrentSec] = useState(0);
  const [mediaDurationSec, setMediaDurationSec] = useState(0);
  const [livePacerState, setLivePacerState] = useState<LivePacerState | null>(null);
  const [uploadingAudio, setUploadingAudio] = useState(false);
  const [mediaRevision, setMediaRevision] = useState(0);
  const [isAskingQa, setIsAskingQa] = useState(false);
  const [runningAsr, setRunningAsr] = useState(false);
  const [selectedMediaJobId, setSelectedMediaJobId] = useState<string | null>(null);
  const passkeysAddedRef = useRef<Map<string, PasskeyCredential>>(new Map());
  const passkeysDeletedRef = useRef<Set<string>>(new Set());
  const mediaElRef = useRef<HTMLMediaElement | null>(null);
  const livePacerRef = useRef<LiveAudioPacer | null>(null);
  const topUploadInputRef = useRef<HTMLInputElement | null>(null);
  const pendingPlayAfterSrcRef = useRef(false);
  const playReqSeqRef = useRef(0);
  const eventSourcesRef = useRef<Map<string, EventSource>>(new Map());
  const renderRefreshSeqRef = useRef(0);
  const lastAppliedRenderRefreshSeqRef = useRef(0);

  const activeDeviceProfile = detectDeviceProfile();
  const activeProfileModules = useMemo(() => {
    return (
      deviceModules.find((d) => d.device_profile === activeDeviceProfile) ??
      deviceModules[0]
    );
  }, [deviceModules, activeDeviceProfile]);

  // URL-backed state (?talk=, ?videoId=, ?mode=, ?script=, ?q=, ?tab=)
  const rawMode = searchParams.get('mode') as WorkspaceMode | null;
  const mode: WorkspaceMode =
    rawMode && VALID_MODES.includes(rawMode) ? rawMode : 'read';

  const rawScript = searchParams.get('script') as ScriptView | null;
  const script: ScriptView =
    rawScript && VALID_SCRIPTS.includes(rawScript) ? rawScript : 'codemix';

  const rawTab = searchParams.get('tab') as InspectorTab | null;
  const inspectorTab: InspectorTab =
    rawTab && VALID_TABS.includes(rawTab) ? rawTab : 'summary';

  const searchQuery = searchParams.get('q') ?? '';
  const requestedTalkId = searchParams.get('talk') || searchParams.get('videoId');

  const activeVideo = useMemo(() => {
    if (requestedTalkId) {
      const found = videos.find(
        (v) => v.id === requestedTalkId || v.source_id === requestedTalkId,
      );
      if (found) return found;
    }
    return videos[0] ?? SAMPLE_VIDEOS[0];
  }, [videos, requestedTalkId]);

  const activeTranscript = useMemo(() => {
    return (
      transcripts[activeVideo.id] ?? {
        id: `empty_${activeVideo.id}`,
        video_id: activeVideo.id,
        provider: 'pending',
        mode: 'codemix' as const,
        timestamp_granularity: 'chunk' as const,
        diarized: false,
        is_active: true,
        cost_usd_micros: 0,
        created_at: new Date().toISOString(),
        segments: SAMPLE_TRANSCRIPTS[SAMPLE_VIDEOS[0].id].segments,
      }
    );
  }, [transcripts, activeVideo.id]);

  const activeSummary = useMemo(() => {
    const liveList = summariesByVideo[activeVideo.id];
    if (liveList && liveList.length > 0) {
      const matched = liveList.find(
        (s) => s.prompt_template_id === config.prompt_template_id,
      );
      return matched ?? liveList[0];
    }
    const byTpl = SAMPLE_SUMMARIES[activeVideo.id];
    if (!byTpl) return null;
    return (
      byTpl[config.prompt_template_id] ??
      byTpl.tpl_discourse_study ??
      Object.values(byTpl)[0] ??
      null
    );
  }, [activeVideo.id, summariesByVideo, config.prompt_template_id]);

  const activeKeyterms = useMemo(() => {
    const packId = config.keyterm_pack_id;
    const pack = packId
      ? keytermPacks.find((p) => p.id === packId)
      : keytermPacks[0];
    const fromPack = pack ? pack.terms_json.map((t) => t.term).slice(0, 12) : [];
    return Array.from(new Set([...config.extra_keyterms, ...fromPack]));
  }, [config.extra_keyterms, config.keyterm_pack_id, keytermPacks]);

  const paceEstimate = useMemo(
    () => estimatePacedDuration(activeVideo.duration_sec ?? 5040, config.pacing),
    [activeVideo.duration_sec, config.pacing],
  );

  // Sync URL query params cleanly without clobbering sibling params
  function updateParams(patch: Record<string, string | null>) {
    const next = new URLSearchParams(searchParams);
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    setSearchParams(next, { replace: true });
    if (patch.mode && typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
      window.scrollTo({ top: 0 });
    }
  }

  // Handle Web Share Target (?share=1&url=...&text=...) and Extension handoff (?source=extension&url=...)
  useEffect(() => {
    const sharedUrl = searchParams.get('url') || searchParams.get('text') || '';
    if (
      (searchParams.get('share') === '1' || searchParams.get('source') === 'extension') &&
      sharedUrl
    ) {
      setIngestUrl(sharedUrl);
      setMobileIngestOpen(true);
      setStatusNotice(`Ready to ingest link: ${sharedUrl}`);
    }
  }, [searchParams]);

  // Refresh cost summary & ledger helper
  async function refreshCosts() {
    try {
      const [cs, cl] = await Promise.all([
        api.getCostSummary({
          monthly_budget_micros: usdToMicros(config.compute_budget.monthly_budget_usd),
          daily_cap_micros: usdToMicros(config.compute_budget.daily_cap_usd),
        }),
        api.listCostLedger(25),
      ]);
      setCostSummary(cs);
      setCostLedger(cl);
    } catch {
      // Keep prior state on transient probe failure
    }
  }

  // Attempt live backend connection once: check /api/health, then /api/auth/me before calling protected APIs
  useEffect(() => {
    let cancelled = false;
    async function hydrateFromApi() {
      try {
        await api.probeHealth();
        if (cancelled) return;
        setBackendLive(true);
      } catch {
        if (!cancelled) {
          setBackendLive(false);
          setAuthenticated(false);
        }
        return;
      }

      // Only query protected routes when session cookie or Bearer auth is valid (avoids 401 console spam)
      try {
        await api.getMe();
      } catch {
        if (!cancelled) setAuthenticated(false);
        return;
      }
      if (cancelled) return;
      setAuthenticated(true);

      const [vids, pr, kp, tp, dm, qs, rjs, cs, cl, pts, pks, dmSt] =
        await Promise.allSettled([
          api.listVideos(),
          api.listChannelPresets(),
          api.listKeytermPacks(),
          api.listPromptTemplates(),
          api.listDeviceModules(),
          api.listBatchQueues(),
          api.listRenderJobs(),
          api.getCostSummary(),
          api.listCostLedger(25),
          api.listPats(),
          api.listPasskeys(),
          api.getDaemonStatus(),
        ]);
      if (cancelled) return;

      if (vids.status === 'fulfilled') {
        if (vids.value.length > 0) {
          setVideos(vids.value);
          setLibraryEmptyOnServer(false);
        } else {
          // Never leave videos empty while activeVideo is referenced; offer one-click demo seed
          setVideos(SAMPLE_VIDEOS);
          setLibraryEmptyOnServer(true);
        }
      }
      if (pr.status === 'fulfilled' && pr.value.length > 0) setPresets(pr.value);
      if (kp.status === 'fulfilled' && kp.value.length > 0) setKeytermPacks(kp.value);
      if (tp.status === 'fulfilled' && tp.value.length > 0) setTemplates(tp.value);
      if (dm.status === 'fulfilled' && dm.value.length > 0) setDeviceModules(dm.value);
      if (qs.status === 'fulfilled') setQueues(qs.value);
      if (rjs.status === 'fulfilled') setRenderJobs(rjs.value);
      if (cs.status === 'fulfilled') setCostSummary(cs.value);
      if (cl.status === 'fulfilled') setCostLedger(cl.value);
      if (pts.status === 'fulfilled') setPats(pts.value);
      if (pks.status === 'fulfilled') {
        const deleted = passkeysDeletedRef.current;
        const added = passkeysAddedRef.current;
        const snapshotIds = new Set(pks.value.map((pk) => pk.id));
        const pendingAdds = Array.from(added.values()).filter(
          (pk) => !deleted.has(pk.id) && !snapshotIds.has(pk.id),
        );
        const keptSnapshot = pks.value.filter((pk) => !deleted.has(pk.id));
        setPasskeys([...pendingAdds, ...keptSnapshot]);
      }
      if (dmSt.status === 'fulfilled') setDaemonStatus(dmSt.value);
    }
    void hydrateFromApi();
    return () => {
      cancelled = true;
    };
  }, [api]);

  // Hydrate active video transcript & summaries from SQLite when authenticated on a real video
  useEffect(() => {
    if (!authenticated || !activeVideo || activeVideo.is_sample) return;
    let cancelled = false;
    async function loadActiveDetails() {
      const [trnRes, sumRes] = await Promise.allSettled([
        api.getActiveTranscript(activeVideo.id),
        api.listSummaries(activeVideo.id),
      ]);
      if (cancelled) return;
      if (trnRes.status === 'fulfilled') {
        setTranscripts((prev) => ({ ...prev, [activeVideo.id]: trnRes.value }));
        setActiveSegmentIdx(0);
      }
      if (sumRes.status === 'fulfilled') {
        setSummariesByVideo((prev) => ({ ...prev, [activeVideo.id]: sumRes.value }));
      }
    }
    void loadActiveDetails();
    return () => {
      cancelled = true;
    };
  }, [authenticated, activeVideo, api]);

  const pacedMediaJob = useMemo(() => {
    if (selectedMediaJobId) {
      const explicit = renderJobs.find(
        (j) =>
          j.id === selectedMediaJobId &&
          j.video_id === activeVideo.id &&
          j.status === 'completed' &&
          Boolean(j.output_path),
      );
      if (explicit) return explicit;
    }
    return (
      renderJobs.find(
        (j) =>
          j.video_id === activeVideo.id &&
          j.status === 'completed' &&
          Boolean(j.output_path) &&
          (activeVideo.is_sample ? j.output_path!.startsWith('/samples/') : true),
      ) ?? null
    );
  }, [activeVideo.id, activeVideo.is_sample, renderJobs, selectedMediaJobId]);

  function resolveJobMediaUrl(job: RenderJob): string {
    if (job.output_path && job.output_path.startsWith('/samples/')) {
      return job.output_path;
    }
    return api.renderMediaUrl(job.id);
  }

  const pacedAudioSrc = pacedMediaJob ? resolveJobMediaUrl(pacedMediaJob) : null;

  const originalAudioSrc = useMemo(() => {
    const samplePath = activeVideo.media_cache_json?.audio_path;
    if (activeVideo.is_sample && samplePath && samplePath.startsWith('/samples/')) {
      return samplePath;
    }
    if (authenticated && !activeVideo.is_sample && activeVideo.has_cached_audio) {
      const baseMediaUrl = api.videoMediaUrl(activeVideo.id);
      return mediaRevision > 0 ? `${baseMediaUrl}?v=${mediaRevision}` : baseMediaUrl;
    }
    return null;
  }, [activeVideo.id, activeVideo.is_sample, activeVideo.has_cached_audio, activeVideo.media_cache_json, authenticated, api, mediaRevision]);

  // Keep selected audioMode valid whenever the active discourse or available artifacts change
  useEffect(() => {
    if (audioMode === 'paced' && !pacedAudioSrc && originalAudioSrc) {
      setAudioMode('live_pace');
    } else if ((audioMode === 'live_pace' || audioMode === 'original') && !originalAudioSrc && pacedAudioSrc) {
      setAudioMode('paced');
    }
  }, [audioMode, pacedAudioSrc, originalAudioSrc]);

  const effectiveAudioMode: PaceAudioMode =
    audioMode === 'paced' && pacedAudioSrc
      ? 'paced'
      : (audioMode === 'live_pace' || audioMode === 'original') && originalAudioSrc
        ? audioMode
        : pacedAudioSrc
          ? 'paced'
          : originalAudioSrc
            ? 'live_pace'
            : 'paced';

  const activeMediaSrc =
    effectiveAudioMode === 'paced' ? pacedAudioSrc : originalAudioSrc;
  const activeMediaIsPacedArtifact = effectiveAudioMode === 'paced' && Boolean(pacedMediaJob);
  const activeMediaJob = activeMediaIsPacedArtifact ? pacedMediaJob : null;

  const hasRunningQueue = useMemo(
    () => queues.some((q) => q.status === 'running'),
    [queues],
  );

  // Poll active batch queues every 4 s only while viewing the Queue tab with a running batch.
  useEffect(() => {
    if (!authenticated || mode !== 'queue' || !hasRunningQueue) return;
    let active = true;
    const timer = window.setInterval(() => {
      void api
        .listBatchQueues()
        .then((fresh) => {
          if (active) setQueues(fresh);
        })
        .catch(() => {
          // Keep current view state across transient polling errors.
        });
    }, 4000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [authenticated, mode, hasRunningQueue, api]);

  // Live SSE subscriptions for non-terminal render jobs (auto-close on terminal/unmount)
  const nonTerminalRenderIds = useMemo(
    () =>
      renderJobs
        .filter((j) => j.status === 'queued' || j.status === 'running' || j.status === 'waiting_daemon')
        .map((j) => j.id)
        .sort()
        .join(','),
    [renderJobs],
  );

  useEffect(() => {
    if (!authenticated || typeof EventSource === 'undefined') return;
    const activeIds = new Set(nonTerminalRenderIds ? nonTerminalRenderIds.split(',') : []);
    const map = eventSourcesRef.current;

    for (const [id, es] of map.entries()) {
      if (!activeIds.has(id)) {
        es.close();
        map.delete(id);
      }
    }

    for (const jobId of activeIds) {
      if (map.has(jobId)) continue;
      const es = new EventSource(api.jobEventsUrl(jobId), { withCredentials: true });
      es.addEventListener('status', (ev) => {
        try {
          const data = JSON.parse((ev as MessageEvent).data) as {
            id: string;
            status: RenderJob['status'];
            progress_pct: number;
            output_path?: string | null;
            error_message?: string | null;
          };
          setRenderJobs((prev) =>
            prev.map((j) =>
              j.id === data.id
                ? {
                    ...j,
                    status: data.status,
                    progress_pct: data.progress_pct,
                    output_path: data.output_path ?? j.output_path,
                    error_message: data.error_message ?? j.error_message,
                  }
                : j,
            ),
          );
          if (
            data.status === 'completed' ||
            data.status === 'failed' ||
            data.status === 'cancelled'
          ) {
            es.close();
            map.delete(jobId);
            const reqSeq = ++renderRefreshSeqRef.current;
            void api
              .listRenderJobs()
              .then((fresh) => {
                // Ignore stale responses older than the latest applied snapshot so a failed
                // newer refresh never discards an earlier valid refresh.
                if (reqSeq < lastAppliedRenderRefreshSeqRef.current) return;
                lastAppliedRenderRefreshSeqRef.current = reqSeq;
                // Merge refreshed jobs by id so newer jobs added after this request began are preserved.
                setRenderJobs((prev) => {
                  const isTerminal = (s: RenderJob['status']) =>
                    s === 'completed' || s === 'failed' || s === 'cancelled';
                  const byId = new Map(prev.map((item) => [item.id, item]));
                  for (const item of fresh) {
                    const existing = byId.get(item.id);
                    // Hydrate metadata even on already-terminal jobs, while never reverting terminal -> non-terminal.
                    if (!existing || !isTerminal(existing.status) || isTerminal(item.status)) {
                      byId.set(item.id, item);
                    }
                  }
                  const ordered: RenderJob[] = [];
                  const seen = new Set<string>();
                  for (const item of prev) {
                    const merged = byId.get(item.id);
                    if (merged && !seen.has(item.id)) {
                      ordered.push(merged);
                      seen.add(item.id);
                    }
                  }
                  for (const item of fresh) {
                    if (!seen.has(item.id)) {
                      ordered.push(item);
                      seen.add(item.id);
                    }
                  }
                  return ordered;
                });
              })
              .catch(() => {});
          }
        } catch {
          // Ignore malformed SSE event payload
        }
      });
      es.onerror = () => {
        // Leave EventSource open on transient failures so the browser auto-reconnects;
        // clean up only when the browser permanently transitions to CLOSED.
        if (es.readyState === EventSource.CLOSED) {
          es.close();
          map.delete(jobId);
        }
      };
      map.set(jobId, es);
    }
  }, [authenticated, nonTerminalRenderIds, api]);

  useEffect(() => {
    const map = eventSourcesRef.current;
    return () => {
      for (const es of map.values()) es.close();
      map.clear();
    };
  }, []);

  // Keep LiveAudioPacer attached only during live_pace mode outside Car Listen.
  useEffect(() => {
    const el = mediaElRef.current;
    if (!el || !activeMediaSrc) {
      livePacerRef.current?.detach();
      setLivePacerState(null);
      return;
    }

    el.preservesPitch = true;
    const vendorEl = el as HTMLMediaElement & {
      webkitPreservesPitch?: boolean;
      mozPreservesPitch?: boolean;
    };
    if ('webkitPreservesPitch' in vendorEl) vendorEl.webkitPreservesPitch = true;
    if ('mozPreservesPitch' in vendorEl) vendorEl.mozPreservesPitch = true;

    if (effectiveAudioMode === 'live_pace' && mode !== 'car') {
      if (!livePacerRef.current) {
        livePacerRef.current = new LiveAudioPacer(config.pacing, setLivePacerState);
      }
      livePacerRef.current.setSegments(
        activeTranscript.provider === 'pending' ? [] : activeTranscript.segments,
      );
      livePacerRef.current.updatePacing(config.pacing);
      livePacerRef.current.attach(el);
      return () => {
        livePacerRef.current?.detach();
      };
    }

    livePacerRef.current?.detach();
    setLivePacerState(null);
    el.playbackRate = mode === 'car' ? CAR_SPEED_RATES[carSpeedIdx % CAR_SPEED_RATES.length] : 1.0;
    return undefined;
  }, [activeMediaSrc, effectiveAudioMode, mode, carSpeedIdx, activeTranscript.segments, config.pacing]);

  useEffect(() => {
    if (effectiveAudioMode === 'live_pace' && mode !== 'car') {
      livePacerRef.current?.updatePacing(config.pacing);
    }
  }, [config.pacing, effectiveAudioMode, mode]);

  useEffect(() => {
    return () => {
      livePacerRef.current?.detach();
    };
  }, []);

  // Pause shared player when opening Voice Studio so preview audio never collides with it
  useEffect(() => {
    if (mode === 'voice' && playing) {
      setPlaying(false);
    }
  }, [mode, playing]);

  // Reset elapsed timer when source URL swaps while preserving explicit Play requests.
  useEffect(() => {
    setMediaCurrentSec(0);
    setMediaDurationSec(0);
    if (pendingPlayAfterSrcRef.current) {
      pendingPlayAfterSrcRef.current = false;
      setPlaying(Boolean(activeMediaSrc));
    } else {
      setPlaying(false);
    }
  }, [activeMediaSrc]);

  // Real playback control (no silent fake timer); ignore AbortError from superseded play requests.
  useEffect(() => {
    const el = mediaElRef.current;
    const reqSeq = ++playReqSeqRef.current;
    if (!activeMediaSrc || !el) {
      if (playing) setPlaying(false);
      return;
    }
    if (playing) {
      livePacerRef.current?.resume();
      const playRes = el.play();
      if (playRes && typeof playRes.then === 'function') {
        void playRes.catch(() => {
          if (reqSeq !== playReqSeqRef.current) return;
          setPlaying(false);
          setStatusNotice('Press play on the audio bar to start playback.');
        });
      }
    } else {
      el.pause();
    }
  }, [playing, activeMediaSrc]);

  // Media Session API integration for CarPlay / lock screen transport controls
  useEffect(() => {
    if (typeof navigator === 'undefined' || !('mediaSession' in navigator) || !activeMediaSrc) {
      return undefined;
    }
    const seekRelative = (deltaSec: number) => {
      const el = mediaElRef.current;
      if (!el) return;
      const maxSec = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : 0;
      const rawNext = el.currentTime + deltaSec;
      const nextSec = Math.max(0, maxSec > 0 ? Math.min(maxSec, rawNext) : rawNext);
      try {
        el.currentTime = nextSec;
        setMediaCurrentSec(nextSec);
      } catch {
        // Ignore seek before metadata loaded
      }
    };
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: activeVideo.title,
        artist: activeVideo.channel_name ?? 'Kural Video Studio',
        album: 'Kural Smart Paced Audio',
      });
      navigator.mediaSession.setActionHandler('play', () => setPlaying(true));
      navigator.mediaSession.setActionHandler('pause', () => setPlaying(false));
      navigator.mediaSession.setActionHandler('seekbackward', () => seekRelative(-15));
      navigator.mediaSession.setActionHandler('seekforward', () => seekRelative(30));
    } catch {
      // Ignore browsers without full MediaSession action support
    }
    return () => {
      try {
        navigator.mediaSession.setActionHandler('play', null);
        navigator.mediaSession.setActionHandler('pause', null);
        navigator.mediaSession.setActionHandler('seekbackward', null);
        navigator.mediaSession.setActionHandler('seekforward', null);
      } catch {
        // Ignore browsers without full MediaSession action support
      }
    };
  }, [activeMediaSrc, activeVideo.title, activeVideo.channel_name]);

  function seekToSegment(idx: number) {
    const clamped = Math.max(0, Math.min(activeTranscript.segments.length - 1, idx));
    setActiveSegmentIdx(clamped);
    const seg = activeTranscript.segments[clamped];
    const el = mediaElRef.current;
    if (seg && el && activeMediaSrc) {
      const targetMs = activeMediaIsPacedArtifact && activeMediaJob
        ? mapOrigToPaced(activeMediaJob.time_map_json, seg.start_ms)
        : seg.start_ms;
      try {
        el.currentTime = targetMs / 1000;
        setMediaCurrentSec(targetMs / 1000);
      } catch {
        // Ignore seek before metadata loaded
      }
    }
  }

  function seekBySeconds(deltaSec: number) {
    const el = mediaElRef.current;
    if (!el || !activeMediaSrc) return;
    const maxSec = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : mediaDurationSec;
    const nextSec = Math.max(0, maxSec > 0 ? Math.min(maxSec, el.currentTime + deltaSec) : el.currentTime + deltaSec);
    try {
      el.currentTime = nextSec;
      setMediaCurrentSec(nextSec);
    } catch {
      // Ignore seek before metadata loaded
    }
  }

  function handleSeekSec(sec: number) {
    const el = mediaElRef.current;
    if (!el || !activeMediaSrc) return;
    const maxSec = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : sec;
    const nextSec = Math.max(0, Math.min(maxSec, sec));
    try {
      el.currentTime = nextSec;
      setMediaCurrentSec(nextSec);
    } catch {
      // Ignore seek before metadata loaded
    }
  }

  function handleMediaTimeUpdate() {
    const el = mediaElRef.current;
    if (!el) return;
    setMediaCurrentSec(el.currentTime);
    if (Number.isFinite(el.duration) && el.duration > 0 && el.duration !== mediaDurationSec) {
      setMediaDurationSec(el.duration);
    }
    const origMs =
      activeMediaIsPacedArtifact && activeMediaJob
        ? mapPacedToOrig(activeMediaJob.time_map_json, el.currentTime * 1000)
        : el.currentTime * 1000;
    const idx = activeTranscript.segments.findIndex(
      (s) => origMs >= s.start_ms && origMs <= s.end_ms,
    );
    if (idx >= 0 && idx !== activeSegmentIdx) {
      setActiveSegmentIdx(idx);
    }
  }

  async function handleRunIndicAsr() {
    if (!authenticated || activeVideo.is_sample || runningAsr) return;
    setRunningAsr(true);
    try {
      const res = await api.runAsr(activeVideo.id, {
        provider_chain: config.asr_provider_chain,
        mode: 'codemix',
        keyterm_pack_id: config.keyterm_pack_id,
        extra_keyterms: config.extra_keyterms,
      });
      setTranscripts((prev) => ({ ...prev, [activeVideo.id]: res.transcript }));
      setVideos((prev) =>
        prev.map((v) => (v.id === activeVideo.id ? { ...v, status: 'ready' } : v)),
      );
      setActiveSegmentIdx(0);
      setStatusNotice(
        `Transcribed via ${res.transcript.provider} (${res.transcript.segments.length} segments, ${res.transcript.timestamp_granularity} timestamps).`,
      );
      void refreshCosts();
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : 'Indic ASR run failed.');
    } finally {
      setRunningAsr(false);
    }
  }

  // Visible workspace nav items driven live by Per-Device Module Visibility toggles
  const visibleWorkspaceModes = useMemo(() => {
    const items: Array<{
      id: WorkspaceMode;
      label: string;
      meta: string;
      icon: typeof AlignLeft;
    }> = [];
    if (activeProfileModules.read) {
      items.push({ id: 'read', label: 'Read', meta: '4 scripts', icon: AlignLeft });
    }
    if (activeProfileModules.live_pace || activeProfileModules.render_pace) {
      items.push({
        id: 'pace',
        label: 'Pace',
        meta: `-${paceEstimate.saved_pct}%`,
        icon: Activity,
      });
    }
    if (activeProfileModules.voice_accent) {
      items.push({ id: 'voice', label: 'Voice', meta: 'Gated', icon: Mic });
    }
    if (activeProfileModules.car_audio) {
      items.push({ id: 'car', label: 'Car Listen', meta: 'Audio', icon: Car });
    }
    if (activeProfileModules.batch_queue) {
      items.push({
        id: 'queue',
        label: 'Queue',
        meta: `${queues.length}`,
        icon: ListVideo,
      });
    }
    items.push({ id: 'settings', label: 'Settings', meta: 'Hub', icon: Settings });
    return items;
  }, [activeProfileModules, paceEstimate.saved_pct, queues.length]);

  const activeSegment =
    activeTranscript.segments[activeSegmentIdx] ?? activeTranscript.segments[0];
  const activeText = activeSegment ? getSegmentText(activeSegment, script) : '';
  const progressPct =
    activeMediaSrc && mediaDurationSec > 0
      ? Math.round((mediaCurrentSec / mediaDurationSec) * 100)
      : activeTranscript.segments.length > 0
        ? Math.round(((activeSegmentIdx + 1) / activeTranscript.segments.length) * 100)
        : 0;

  async function handleUploadMedia(file: File, attachToActiveVideo: boolean = false) {
    if (!authenticated) {
      setStatusNotice('Sign in first to upload audio or video files to your server library.');
      return;
    }
    setUploadingAudio(true);
    try {
      if (attachToActiveVideo && !activeVideo.is_sample) {
        const updated = await api.uploadMediaForVideo(activeVideo.id, file);
        setVideos((prev) => prev.map((v) => (v.id === updated.id ? updated : v)));
        if (updated.id === activeVideo.id) {
          setMediaRevision((r) => r + 1);
        }
        setStatusNotice(`Attached source audio (${file.name}) to “${updated.title}”.`);
      } else {
        const created = await api.uploadVideoFile(file);
        setVideos((prev) => {
          const withoutSample = libraryEmptyOnServer ? [] : prev;
          return [created, ...withoutSample.filter((v) => v.id !== created.id)];
        });
        setLibraryEmptyOnServer(false);
        updateParams({ talk: created.id, mode: 'pace' });
        setStatusNotice(`Uploaded “${created.title}” — ready for transcription, live pacing, and Car M4A render.`);
      }
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : 'Media upload failed.');
    } finally {
      setUploadingAudio(false);
    }
  }

  async function handleSeedDemoTalks() {
    if (!authenticated || seedingDemo) return;
    setSeedingDemo(true);
    try {
      const seeded = await api.demoSeedVideos();
      if (seeded.length > 0) {
        setVideos(seeded);
        setLibraryEmptyOnServer(false);
        updateParams({ talk: seeded[0].id, mode: 'read' });
        setStatusNotice(`Loaded ${seeded.length} synthetic demo discourses into SQLite.`);
      }
    } catch (err) {
      setStatusNotice(
        err instanceof Error ? err.message : 'Failed to load synthetic demo discourses.',
      );
    } finally {
      setSeedingDemo(false);
    }
  }

  async function handleIngestSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = ingestUrl.trim();
    if (!trimmed) return;

    if (authenticated) {
      try {
        const res = await api.ingestVideo({ url: trimmed });
        setVideos((prev) => {
          const withoutSample = libraryEmptyOnServer ? [] : prev;
          const deduped = withoutSample.filter((v) => v.id !== res.video.id);
          return [res.video, ...deduped];
        });
        setLibraryEmptyOnServer(false);
        updateParams({ talk: res.video.id, mode: 'read', source: null, url: null, share: null });
        setIngestUrl('');
        setMobileIngestOpen(false);
        setStatusNotice(
          res.deduplicated
            ? `Opened existing discourse (${res.video.title}).`
            : `Ingested discourse ${res.video.id} into SQLite.`,
        );
        return;
      } catch (err) {
        setStatusNotice(
          err instanceof Error ? err.message : 'Ingestion request failed.',
        );
        return;
      }
    }

    // Standalone / offline local preview record
    const isX = trimmed.includes('x.com') || trimmed.includes('twitter.com');
    const newId = `vid_local_${Date.now()}`;
    const newVideo: Video = {
      id: newId,
      source_platform: isX ? 'x' : 'youtube',
      source_id: newId,
      source_url: trimmed,
      title: isX ? 'Shared X Video Discourse (Demo Intake)' : 'Shared YouTube Discourse (Demo Intake)',
      channel_name: isX ? 'X Creator' : 'YouTube Channel',
      duration_sec: 2700,
      detected_langs_json: [{ lang: 'en-IN', ratio: 1 }],
      overrides_json: {},
      status: 'ready',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      is_sample: true,
    };
    setVideos((prev) => [newVideo, ...prev]);
    setTranscripts((prev) => ({
      ...prev,
      [newId]: {
        ...SAMPLE_TRANSCRIPTS[SAMPLE_VIDEOS[0].id],
        id: `tr_${newId}`,
        video_id: newId,
      },
    }));
    updateParams({ talk: newId, mode: 'read', share: null });
    setIngestUrl('');
    setMobileIngestOpen(false);
    setStatusNotice('Added to local demo library (sign in with kural_api for live SQLite persistence).');
  }

  function handleJumpToMs(startMs: number) {
    const idx = activeTranscript.segments.findIndex(
      (s) => Math.abs(s.start_ms - startMs) <= 5000 || s.start_ms >= startMs,
    );
    if (idx >= 0) {
      seekToSegment(idx);
    }
  }

  async function handleAskQuestion(question: string) {
    setIsAskingQa(true);
    try {
      if (authenticated && !activeVideo.is_sample) {
        const ans = await api.askQuestion(activeVideo.id, question);
        setQaByVideo((prev) => ({
          ...prev,
          [activeVideo.id]: [ans, ...(prev[activeVideo.id] ?? [])],
        }));
      } else {
        const fallbackAns: QaAnswer = {
          id: `qa_${Date.now()}`,
          question,
          answer: `Sample demo answer grounded in ${activeVideo.title}: see ${formatTimestamp(activeSegment.start_ms)} for the closest clause discussing this topic. Sign in to kural_api for live SQLite Q&A.`,
          citations: [
            {
              start_ms: activeSegment.start_ms,
              excerpt: activeText.slice(0, 80),
            },
          ],
          llm_provider: config.llm_provider_chain[0] ?? 'gemini_byok',
          llm_model: 'sample-demo',
          cost_usd_micros: 0,
          created_at: new Date().toISOString(),
        };
        setQaByVideo((prev) => ({
          ...prev,
          [activeVideo.id]: [fallbackAns, ...(prev[activeVideo.id] ?? [])],
        }));
      }
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : 'Q&A request failed.');
    } finally {
      setIsAskingQa(false);
    }
  }

  async function triggerRender(jobType: 'car_m4a' | 'pace_mp4') {
    const computeTarget =
      daemonStatus.online && config.compute_budget.compute_policy !== 'cloud_only'
        ? 'local_daemon'
        : 'hetzner_cpu';

    if (authenticated && !activeVideo.is_sample) {
      try {
        const job = await api.createRenderJob(activeVideo.id, jobType, {
          compute_target: computeTarget,
          in_rss_feed: jobType === 'car_m4a',
          pacing_overrides: config.pacing,
        });
        setRenderJobs((prev) => [job, ...prev]);
        setStatusNotice(
          `Queued ${jobType === 'car_m4a' ? 'Car M4A (-16 LUFS)' : 'Paced MP4'} job (${job.id.slice(0, 10)}) on ${job.compute_target}.`,
        );
        return;
      } catch (err) {
        setStatusNotice(err instanceof Error ? err.message : 'Render job failed to queue.');
        return;
      }
    }

    const nextStatus =
      jobType === 'pace_mp4' && !daemonStatus.online ? 'waiting_daemon' : 'queued';
    const newJob: RenderJob = {
      id: `rj_${Date.now()}`,
      video_id: activeVideo.id,
      transcript_id: activeTranscript.id,
      job_type: jobType,
      compute_target: computeTarget,
      params_json: config.pacing,
      status: nextStatus,
      progress_pct: nextStatus === 'waiting_daemon' ? 0 : 35,
      output_duration_sec: paceEstimate.paced_sec,
      in_rss_feed: jobType === 'car_m4a',
      created_at: new Date().toISOString(),
    };
    setRenderJobs((prev) => [newJob, ...prev]);
    setStatusNotice(
      jobType === 'car_m4a'
        ? `Queued Car M4A (-16 LUFS) on ${computeTarget === 'local_daemon' ? 'M4 Pro ($0)' : 'Hetzner CPU'}.`
        : nextStatus === 'waiting_daemon'
          ? '1080p Paced MP4 queued as waiting_daemon until Mac M4 Pro wakes.'
          : 'Queued Pause-Cut MP4 via Apple VideoToolbox ($0).',
    );
  }

  async function handleVoiceGeneratePreview(payload: VoiceRenderPayload) {
    if (authenticated && !activeVideo.is_sample) {
      const rangeEndMs = Math.max(30_000, (activeVideo.duration_sec ?? 120) * 1000);
      const previewRes = await api.createVoicePreview({
        video_id: activeVideo.id,
        transcript_id: activeTranscript.id,
        audio_provider: payload.audioProvider,
        lipsync_provider: payload.lipsyncProvider,
        range_start_ms: 0,
        range_end_ms: rangeEndMs,
        preview_start_ms: 0,
        preview_duration_sec: 30,
        params: {
          target_accent: payload.targetAccent,
          speaker: payload.sarvamSpeaker,
          accent_strength: payload.accent,
          melody_preservation: payload.melody,
          cadence_preservation: payload.cadence,
        },
      });
      setPendingVoicePreview({
        jobId: previewRes.job.id,
        confirmationToken: previewRes.confirmation_token,
        estimatedCostMicros: previewRes.estimated_full_cost_micros,
        estimatedCostUsd: previewRes.estimated_full_cost_usd,
        videoId: activeVideo.id,
      });
      setStatusNotice(
        `Created 30-second preview (${previewRes.job.id.slice(0, 10)}) — preview billed $${previewRes.preview_cost_usd.toFixed(4)}, full run est. $${previewRes.estimated_full_cost_usd.toFixed(2)}.`,
      );
      void refreshCosts();
      return {
        estimatedTotalUsd: previewRes.estimated_full_cost_usd,
        previewCostUsd: previewRes.preview_cost_usd,
        previewUrl: previewRes.preview_url,
        confirmationExpiresAt: previewRes.confirmation_expires_at,
      };
    }

    const previewMap = SAMPLE_VOICE_PREVIEWS[activeVideo.id];
    const requestedAccent = payload.targetAccent ?? 'american';
    let samplePreviewUrl: string | undefined;
    let previewLabel = 'Bundled demo audio';
    if (payload.audioProvider === 'sarvam_dub') {
      samplePreviewUrl = previewMap?.sarvam_dub;
      previewLabel = 'Sarvam bulbul:v3 demo';
    } else if (
      payload.audioProvider === 'elevenlabs_vc_v2' &&
      (requestedAccent === 'american' || requestedAccent === 'british') &&
      previewMap?.[requestedAccent]
    ) {
      samplePreviewUrl = previewMap[requestedAccent];
      previewLabel = `${requestedAccent === 'british' ? 'British' : 'American'} (ElevenLabs VC v2 demo)`;
    } else {
      samplePreviewUrl = previewMap?.default;
      previewLabel = 'American (ElevenLabs VC v2 demo fallback)';
    }
    if (samplePreviewUrl) {
      setStatusNotice(`Loaded ${previewLabel} ($0.00).`);
      return {
        estimatedTotalUsd: payload.estimatedTotalUsd,
        previewCostUsd: 0,
        previewUrl: samplePreviewUrl,
        previewLabel,
      };
    }

    setStatusNotice(`No bundled preview audio for ${activeVideo.title}.`);
    return undefined;
  }

  async function handleVoiceConfirmRender(payload: VoiceRenderPayload) {
    if (authenticated && !activeVideo.is_sample) {
      if (!pendingVoicePreview || pendingVoicePreview.videoId !== activeVideo.id) {
        throw new Error('Play the mandatory 30-second sample preview first to mint a confirmation token.');
      }
      const confirmed = await api.confirmVoiceJob(pendingVoicePreview.jobId, {
        confirmation_token: pendingVoicePreview.confirmationToken,
        approved_max_cost_micros: Math.max(
          pendingVoicePreview.estimatedCostMicros,
          usdToMicros(payload.estimatedTotalUsd),
        ),
      });
      setPendingVoicePreview(null);
      setStatusNotice(
        `Confirmed voice job ${confirmed.id.slice(0, 10)} (${confirmed.status}) up to $${payload.estimatedTotalUsd.toFixed(2)}.`,
      );
      void refreshCosts();
      return;
    }

    setStatusNotice(
      `Confirmed voice job (${payload.audioProvider}) up to $${payload.estimatedTotalUsd.toFixed(2)}.`,
    );
  }

  function exportTranscriptClient(format: 'md' | 'srt' | 'vtt' | 'json') {
    let content = '';
    let mime = 'text/plain;charset=utf-8';
    if (format === 'json') {
      content = JSON.stringify(activeTranscript, null, 2);
      mime = 'application/json;charset=utf-8';
    } else if (format === 'md') {
      content =
        `# ${activeVideo.title}\n\n` +
        activeTranscript.segments
          .map((s) => `- **${formatTimestamp(s.start_ms)}** ${getSegmentText(s, script)}`)
          .join('\n');
      mime = 'text/markdown;charset=utf-8';
    } else if (format === 'vtt') {
      content =
        'WEBVTT\n\n' +
        activeTranscript.segments
          .map(
            (s) =>
              `${formatTimestamp(s.start_ms)}.000 --> ${formatTimestamp(s.end_ms)}.000\n${getSegmentText(s, script)}\n`,
          )
          .join('\n');
    } else {
      content = activeTranscript.segments
        .map(
          (s, i) =>
            `${i + 1}\n00:${formatTimestamp(s.start_ms)},000 --> 00:${formatTimestamp(s.end_ms)},000\n${getSegmentText(s, script)}\n`,
        )
        .join('\n');
    }

    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${activeVideo.source_id}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
    setStatusNotice(`Exported ${format.toUpperCase()} transcript.`);
  }

  const showTransport = mode === 'read' || mode === 'pace';

  return (
    <div className="app-shell">
      {/* Committed 236px Deep Oxide-Verdigris Rail (Desktop) */}
      <aside className="side-rail" aria-label="Studio navigation">
        <Link to="/" className="brand-link">
          <span className="brand-mark-box">
            <KuralMark size={16} />
          </span>
          <div>
            <div className="brand-title">Kural Studio</div>
            <div className="brand-sub">kural.pragnyalabs.com</div>
          </div>
        </Link>

        <div>
          <div className="rail-section-label">
            <span>Workspace</span>
          </div>
          <nav className="rail-nav" aria-label="Workspace modes">
            {visibleWorkspaceModes.map((item) => {
              const Icon = item.icon;
              const isActive = mode === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className="rail-nav-btn"
                  aria-current={isActive ? 'page' : undefined}
                  onClick={() => updateParams({ mode: item.id })}
                >
                  {isActive && (
                    <motion.span
                      layoutId="rail-active-mode"
                      className="rail-nav-indicator"
                      transition={
                        reduceMotion
                          ? { duration: 0.01 }
                          : { duration: 0.2, ease: [0.23, 1, 0.32, 1] }
                      }
                    />
                  )}
                  <span className="rail-nav-btn-left">
                    <Icon size={16} aria-hidden="true" />
                    {item.label}
                  </span>
                  <span className="rail-nav-meta kural-mono">{item.meta}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div>
          <div className="rail-section-label">
            <span>Discourses</span>
            {(!authenticated || libraryEmptyOnServer) && (
              <span className="kural-badge-sample-rail">{SAMPLE_DATA_LABEL}</span>
            )}
          </div>
          <div className="talk-list" role="list">
            {videos.map((v) => {
              const active = v.id === activeVideo.id;
              const langLabel =
                v.detected_langs_json[0]?.lang === 'ta-IN'
                  ? 'Tanglish / Tamil'
                  : v.detected_langs_json.some((l) => l.lang === 'sa-IN')
                    ? 'English / Sanskrit'
                    : v.source_platform.toUpperCase();
              return (
                <button
                  key={v.id}
                  type="button"
                  role="listitem"
                  className={`talk-item ${active ? 'is-active' : ''}`}
                  aria-current={active ? 'true' : undefined}
                  onClick={() => {
                    updateParams({ talk: v.id });
                    setActiveSegmentIdx(0);
                  }}
                >
                  <span className="talk-item-title">{v.channel_name ?? v.title}</span>
                  <span className="talk-item-meta">
                    <span>{langLabel}</span>
                    <span className="kural-mono">
                      {formatDuration(v.duration_sec ?? 0)}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="rail-footer">
          <div className="compute-box">
            <div className="compute-row">
              <span>
                <span className={`status-dot ${daemonStatus.online ? '' : 'is-offline'}`} />
                {config.compute_budget.compute_policy === 'cloud_only'
                  ? 'Cloud API'
                  : daemonStatus.online
                    ? 'Auto: M4 Pro Local'
                    : 'M4 Pro Offline'}
              </span>
              <span className="kural-mono">$0.00</span>
            </div>
            <div className="compute-row" style={{ color: 'var(--rail-muted)' }}>
              <span>{config.asr_provider_chain[0] ?? 'sarvam:saaras:v4'}</span>
              <span className="kural-mono">
                Cap ${config.compute_budget.max_auto_spend_usd.toFixed(2)}
              </span>
            </div>
          </div>

          {backendLive && !authenticated && (
            <Link
              to="/login"
              className="rail-config-btn"
              style={{ textDecoration: 'none', justifyContent: 'space-between' }}
            >
              <span>Sign in to sync SQLite</span>
              <LogIn size={15} aria-hidden="true" />
            </Link>
          )}

          <button
            type="button"
            className="rail-config-btn"
            onClick={() => setConfigOpen(true)}
          >
            <span>Configure pipeline</span>
            <SlidersHorizontal size={15} aria-hidden="true" />
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="main-stage">
        <header className="topbar">
          <Link to="/" className="mobile-brand">
            <span className="brand-mark-box" style={{ width: '26px', height: '26px' }}>
              <KuralMark size={14} />
            </span>
            <span>Kural Studio</span>
          </Link>

          <form
            className="ingest-form"
            onSubmit={handleIngestSubmit}
            style={
              !mobileIngestOpen && activeDeviceProfile === 'pwa_mobile'
                ? { display: 'none' }
                : undefined
            }
          >
            <input
              type="url"
              className="kural-field"
              style={{ minHeight: '36px', padding: '6px 12px' }}
              value={ingestUrl}
              onChange={(e) => setIngestUrl(e.target.value)}
              placeholder="Paste YouTube or X video URL to ingest…"
              aria-label="YouTube or X video URL"
            />
            <button type="submit" className="kural-btn-outline">
              <Plus size={14} />
              Ingest
            </button>
            <input
              ref={topUploadInputRef}
              type="file"
              accept="audio/*,video/*"
              hidden
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (file) void handleUploadMedia(file, false);
              }}
            />
            <button
              type="button"
              className="kural-btn-outline"
              disabled={uploadingAudio}
              title={authenticated ? 'Upload audio/video (up to 50 MB)' : 'Sign in to upload media'}
              onClick={() => topUploadInputRef.current?.click()}
            >
              <Upload size={14} />
              {uploadingAudio ? 'Uploading…' : 'Upload'}
            </button>
          </form>

          <div className="topbar-right">
            <div className="topbar-stat-grid" aria-live="polite">
              <div className="topbar-stat">
                <span className="topbar-stat-label">Original</span>
                <span className="topbar-stat-val kural-mono">
                  {formatDuration(paceEstimate.original_sec)}
                </span>
              </div>
              <div className="topbar-stat">
                <span className="topbar-stat-label">Smart Pace</span>
                <span className="topbar-stat-val is-jade kural-mono">
                  {formatDuration(paceEstimate.paced_sec)} (-{paceEstimate.saved_pct}%)
                </span>
              </div>
              <div className="topbar-stat">
                <span className="topbar-stat-label">Pipeline</span>
                <span className="topbar-stat-val kural-mono">
                  {config.compute_budget.compute_policy === 'cloud_only'
                    ? 'Cloud API'
                    : '$0 Local'}
                </span>
              </div>
            </div>

            {activeDeviceProfile === 'pwa_mobile' && (
              <button
                type="button"
                className="kural-icon-btn"
                aria-label="Toggle URL ingest bar"
                onClick={() => setMobileIngestOpen((prev) => !prev)}
              >
                {mobileIngestOpen ? <X size={16} /> : <Plus size={16} />}
              </button>
            )}

            <button
              type="button"
              className="kural-btn-outline"
              onClick={() => setConfigOpen(true)}
            >
              <SlidersHorizontal size={15} aria-hidden="true" />
              Config
            </button>
          </div>
        </header>

        {/* Compact Mobile Mode & Discourse Strip (keeps active clause + transport above fold on 390px) */}
        <div className="mobile-controls">
          <div className="mobile-mode-strip" role="navigation" aria-label="Mobile workspace modes">
            {visibleWorkspaceModes.map((item) => (
              <button
                key={item.id}
                type="button"
                className="mobile-mode-btn"
                aria-current={mode === item.id ? 'page' : undefined}
                onClick={() => updateParams({ mode: item.id })}
              >
                {item.label}
              </button>
            ))}
          </div>
          {mode !== 'queue' && mode !== 'settings' && (
            <select
              aria-label="Select discourse"
              value={activeVideo.id}
              onChange={(e) => {
                updateParams({ talk: e.target.value });
                setActiveSegmentIdx(0);
              }}
              style={{
                width: '100%',
                minHeight: '44px',
                padding: '6px 10px',
                borderRadius: 'var(--radius-md)',
                border: '1px solid rgba(255, 255, 255, 0.2)',
                background: 'var(--rail-surface)',
                color: 'var(--rail-ink)',
                fontSize: '13px',
              }}
            >
              {videos.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.channel_name} — {v.title}
                </option>
              ))}
            </select>
          )}
        </div>

        {/* Empty Authenticated SQLite Library Banner */}
        {authenticated && libraryEmptyOnServer && (
          <div
            role="status"
            style={{
              margin: '12px 24px 0',
              padding: '10px 14px',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--accent-border)',
              background: 'var(--accent-soft)',
              color: 'var(--ink)',
              fontSize: '13px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '10px',
            }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
              <Database size={15} aria-hidden="true" />
              Your SQLite library is empty — showing sample preview data.
            </span>
            <button
              type="button"
              className="kural-btn-outline"
              disabled={seedingDemo}
              onClick={() => void handleSeedDemoTalks()}
            >
              {seedingDemo ? 'Loading…' : 'Load synthetic demo discourses'}
            </button>
          </div>
        )}

        {/* Status / Offline Notice */}
        {statusNotice && (
          <div
            role="status"
            style={{
              margin: '12px 24px 0',
              padding: '10px 14px',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--jade-border)',
              background: 'var(--jade-soft)',
              color: 'var(--jade)',
              fontSize: '13px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '10px',
            }}
          >
            <span>{statusNotice}</span>
            <button
              type="button"
              onClick={() => setStatusNotice(null)}
              aria-label="Dismiss notice"
              style={{ border: 'none', background: 'transparent', color: 'inherit', padding: '2px' }}
            >
              <X size={14} />
            </button>
          </div>
        )}

        {/* Workspace Content */}
        <main style={{ flex: 1 }}>
          {mode !== 'car' && (
            <div className="studio-header">
              <div>
                <h1 className="studio-title">
                  {mode === 'queue'
                    ? 'Playlist & Channel Batch Queue'
                    : mode === 'settings'
                      ? 'Settings & Module Hub'
                      : activeVideo.title}
                </h1>
                {mode !== 'queue' && mode !== 'settings' && (
                  <div className="studio-meta-row">
                    <span>{activeVideo.channel_name}</span>
                    <span className="kural-mono">
                      {formatDuration(activeVideo.duration_sec ?? 0)} original
                    </span>
                    <span>{config.asr_provider_chain[0] ?? 'sarvam:saaras:v4'}</span>
                    {(!authenticated || activeVideo.is_sample) && (
                      <span className="kural-badge-sample">{SAMPLE_DATA_LABEL}</span>
                    )}
                  </div>
                )}
              </div>

              {/* Strictly ONE filled primary CTA per view */}
              {mode === 'read' && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  {authenticated &&
                    !activeVideo.is_sample &&
                    (activeVideo.status === 'pending' || activeTranscript.provider === 'pending') && (
                      <button
                        type="button"
                        className="kural-btn-outline"
                        disabled={runningAsr}
                        onClick={() => void handleRunIndicAsr()}
                      >
                        {runningAsr ? 'Running ASR…' : 'Run Indic ASR'}
                      </button>
                    )}
                  <button
                    type="button"
                    className="kural-btn-outline"
                    onClick={() => exportTranscriptClient('md')}
                  >
                    <Download size={14} />
                    MD
                  </button>
                  <button
                    type="button"
                    className="kural-btn-outline"
                    onClick={() => exportTranscriptClient('srt')}
                  >
                    SRT
                  </button>
                  <button
                    type="button"
                    className="kural-btn-primary"
                    onClick={() => void triggerRender('car_m4a')}
                  >
                    Export Car M4A ($0)
                  </button>
                </div>
              )}

              {mode === 'pace' && (
                <button
                  type="button"
                  className="kural-btn-primary"
                  onClick={() => void triggerRender('pace_mp4')}
                >
                  Render Paced MP4 ({formatDuration(paceEstimate.paced_sec)})
                </button>
              )}
            </div>
          )}

          {/* READ / PACE / VOICE two-column layout */}
          {(mode === 'read' || mode === 'pace' || mode === 'voice') && (
            <div className="studio-grid">
              <section aria-label={`${mode} workspace`}>
                {mode === 'read' && (
                  <div className="kural-panel">
                    <TranscriptViewer
                      segments={activeTranscript.segments}
                      script={script}
                      onScriptChange={(sc) => updateParams({ script: sc })}
                      activeSegmentIdx={activeSegmentIdx}
                      onSelectSegment={(idx) => seekToSegment(idx)}
                      searchQuery={searchQuery}
                      onSearchChange={(q) => updateParams({ q: q || null })}
                      layoutIdPrefix="studio-read"
                    />
                  </div>
                )}

                {mode === 'pace' && (
                  <PaceView
                    origDurationSec={activeVideo.duration_sec ?? 5040}
                    pacing={config.pacing}
                    onPacingChange={(pacing) => setConfig({ ...config, pacing })}
                    activeSegmentIdx={activeSegmentIdx}
                    renderJobs={renderJobs.filter((j) => j.video_id === activeVideo.id)}
                    rssFeedUrl={rssFeedUrl}
                    onRenderCarM4a={() => void triggerRender('car_m4a')}
                    onRenderPacedMp4={() => void triggerRender('pace_mp4')}
                    onRotateRss={() => {
                      if (authenticated) {
                        void api
                          .rotateRssToken()
                          .then((res) => {
                            setRssFeedUrl(res.rss_feed_url);
                            setStatusNotice('Rotated private podcast RSS secret token in SQLite.');
                          })
                          .catch((err) =>
                            setStatusNotice(
                              err instanceof Error ? err.message : 'Failed to rotate RSS token.',
                            ),
                          );
                      } else {
                        const nextTok = `kural_${Math.random().toString(36).slice(2, 12)}`;
                        setRssFeedUrl(`https://kural.pragnyalabs.com/rss/${nextTok}/feed.xml`);
                        setStatusNotice('Rotated private podcast RSS secret token.');
                      }
                    }}
                    onOpenCarListen={() => updateParams({ mode: 'car' })}
                    onPlayArtifact={(job) => {
                      const nextUrl = resolveJobMediaUrl(job);
                      if (nextUrl !== activeMediaSrc) {
                        pendingPlayAfterSrcRef.current = true;
                      }
                      setSelectedMediaJobId(job.id);
                      setAudioMode('paced');
                      setPlaying(true);
                    }}
                    mediaUrlForJob={resolveJobMediaUrl}
                    activeMediaJobId={activeMediaJob?.id ?? null}
                    daemonOnline={daemonStatus.online}
                    audioMode={effectiveAudioMode}
                    onAudioModeChange={(nextMode) => setAudioMode(nextMode)}
                    hasPacedAudio={Boolean(pacedAudioSrc)}
                    hasOriginalAudio={Boolean(originalAudioSrc)}
                    playing={playing}
                    onTogglePlay={() => setPlaying((p) => !p)}
                    currentSec={mediaCurrentSec}
                    durationSec={mediaDurationSec}
                    onSeekSec={handleSeekSec}
                    liveRate={livePacerState?.currentRate ?? null}
                    liveCadenceMode={livePacerState?.mode ?? null}
                    onUploadAudio={
                      authenticated && !activeVideo.is_sample
                        ? (file) => void handleUploadMedia(file, true)
                        : undefined
                    }
                    uploadingAudio={uploadingAudio}
                  />
                )}

                {mode === 'voice' && (
                  <div className="kural-panel">
                    <VoiceStudioPanel
                      key={activeVideo.id}
                      perJobCostCapUsd={config.compute_budget.max_auto_spend_usd}
                      initialLipsync={activeProfileModules.voice_lipsync}
                      originalAudioUrl={originalAudioSrc}
                      isSample={Boolean(activeVideo.is_sample)}
                      onGeneratePreview={handleVoiceGeneratePreview}
                      onConfirmRender={handleVoiceConfirmRender}
                    />
                  </div>
                )}
              </section>

              {/* Right Context Column: Monitor + Summary/Chapters/Keyterms/Q&A */}
              <aside aria-label="Video monitor and structured insights">
                <div className="kural-panel">
                  <div className="video-stage">
                    <div className="video-stage-art" />
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: '8px',
                        fontSize: '11.5px',
                      }}
                    >
                      <span
                        style={{
                          padding: '3px 8px',
                          borderRadius: '5px',
                          background: 'rgba(255, 255, 255, 0.12)',
                        }}
                      >
                        {activeVideo.source_platform === 'x' ? 'X Video' : 'YouTube HD'}
                      </span>
                      <span
                        className="kural-mono"
                        style={{
                          padding: '3px 8px',
                          borderRadius: '5px',
                          background: 'rgba(255, 255, 255, 0.12)',
                        }}
                      >
                        {activeSegment ? formatTimestamp(activeSegment.start_ms) : '00:00'}
                      </span>
                    </div>
                    <div className="video-caption-overlay">{activeText}</div>
                  </div>

                  <SummaryPanel
                    activeTab={inspectorTab}
                    onTabChange={(tab) => updateParams({ tab })}
                    summary={activeSummary}
                    templates={templates}
                    selectedTemplateId={config.prompt_template_id}
                    onTemplateChange={(tplId) =>
                      setConfig({ ...config, prompt_template_id: tplId })
                    }
                    keyterms={activeKeyterms}
                    qaHistory={qaByVideo[activeVideo.id] ?? []}
                    onAskQuestion={handleAskQuestion}
                    onJumpToTimestamp={handleJumpToMs}
                    onOpenConfig={() => setConfigOpen(true)}
                    isAsking={isAskingQa}
                  />
                </div>
              </aside>
            </div>
          )}

          {/* CAR LISTEN FULL-FOCUS VIEW */}
          {mode === 'car' && (
            <CarListenView
              title={activeVideo.title}
              speaker={activeVideo.channel_name ?? ''}
              segments={activeTranscript.segments}
              activeSegmentIdx={activeSegmentIdx}
              onSelectSegment={(idx) => seekToSegment(idx)}
              script={script}
              onScriptChange={(sc) => updateParams({ script: sc })}
              playing={playing}
              onTogglePlay={() => setPlaying((p) => !p)}
              onSkipBack={() => seekBySeconds(-15)}
              onSkipForward={() => seekBySeconds(30)}
              pacedSec={activeMediaIsPacedArtifact && pacedMediaJob?.output_duration_sec ? pacedMediaJob.output_duration_sec : paceEstimate.paced_sec}
              savedPct={paceEstimate.saved_pct}
              speedPresetIdx={carSpeedIdx}
              onCycleSpeed={() => setCarSpeedIdx((i) => (i + 1) % CAR_SPEED_RATES.length)}
              hasAudio={Boolean(activeMediaSrc)}
              audioLabel={
                activeMediaIsPacedArtifact
                  ? 'Smart Paced Car M4A (-16 LUFS)'
                  : originalAudioSrc
                    ? 'Original source audio'
                    : 'No audio'
              }
              currentSec={mediaCurrentSec}
              durationSec={mediaDurationSec}
              onSeekSec={handleSeekSec}
              onOpenPace={() => updateParams({ mode: 'pace' })}
            />
          )}

          {/* BATCH QUEUE VIEW */}
          {mode === 'queue' && (
            <div className="studio-single-col">
              <QueueView
                queues={queues}
                presets={presets}
                onCreateQueue={async (draft) => {
                  if (authenticated) {
                    try {
                      const created = await api.createBatchQueue({
                        name: draft.name,
                        source_type: draft.source_type,
                        source_url: draft.source_url,
                        urls: draft.source_url
                          .split(/\r?\n/)
                          .map((u) => u.trim())
                          .filter(Boolean),
                        preset_id: draft.preset_id,
                        pipeline_stages: draft.stages as BatchStage[],
                        max_item_cost_micros: usdToMicros(draft.maxItemUsd),
                        max_total_cost_micros: usdToMicros(draft.maxTotalUsd),
                      });
                      setQueues((prev) => [created, ...prev]);
                      setStatusNotice(
                        `Queued batch “${created.name}” with $${draft.maxTotalUsd.toFixed(2)} cap.`,
                      );
                      return true;
                    } catch (err) {
                      setStatusNotice(
                        err instanceof Error ? err.message : 'Failed to create batch queue.',
                      );
                      return false;
                    }
                  }
                  const newQueue: BatchQueue = {
                    id: `bq_${Date.now()}`,
                    name: draft.name,
                    source_type: draft.source_type,
                    source_url: draft.source_url,
                    preset_id: draft.preset_id,
                    pipeline_stages_json: draft.stages as BatchStage[],
                    status: 'running',
                    concurrency: 1,
                    max_item_cost_micros: usdToMicros(draft.maxItemUsd),
                    max_total_cost_micros: usdToMicros(draft.maxTotalUsd),
                    spent_cost_micros: 0,
                    created_at: new Date().toISOString(),
                    updated_at: new Date().toISOString(),
                    items: [
                      {
                        id: `bqi_${Date.now()}_1`,
                        queue_id: `bq_${Date.now()}`,
                        source_url: draft.source_url,
                        title: `${draft.name} — Item 1`,
                        position: 0,
                        status: 'pending',
                        attempt_count: 0,
                        estimated_cost_micros: usdToMicros(Math.min(draft.maxItemUsd, 0.32)),
                        actual_cost_micros: 0,
                      },
                    ],
                  };
                  setQueues((prev) => [newQueue, ...prev]);
                  setStatusNotice(`Queued batch “${draft.name}” with $${draft.maxTotalUsd.toFixed(2)} cap.`);
                }}
                onToggleQueueStatus={(queueId) => {
                  const target = queues.find((q) => q.id === queueId);
                  if (!target) return;
                  if (authenticated) {
                    const call =
                      target.status === 'running'
                        ? api.pauseBatchQueue(queueId)
                        : api.resumeBatchQueue(queueId);
                    void call
                      .then((updated) =>
                        setQueues((prev) =>
                          prev.map((q) => (q.id === queueId ? updated : q)),
                        ),
                      )
                      .catch((err) =>
                        setStatusNotice(
                          err instanceof Error ? err.message : 'Failed to update queue state.',
                        ),
                      );
                    return;
                  }
                  setQueues((prev) =>
                    prev.map((q) =>
                      q.id === queueId
                        ? { ...q, status: q.status === 'running' ? 'paused' : 'running' }
                        : q,
                    ),
                  );
                }}
                onCancelQueue={(queueId) => {
                  if (authenticated) {
                    void api
                      .cancelBatchQueue(queueId)
                      .then((updated) =>
                        setQueues((prev) =>
                          prev.map((q) => (q.id === queueId ? updated : q)),
                        ),
                      )
                      .catch((err) =>
                        setStatusNotice(
                          err instanceof Error ? err.message : 'Failed to cancel queue.',
                        ),
                      );
                    return;
                  }
                  setQueues((prev) => prev.filter((q) => q.id !== queueId));
                }}
                onRetryQueue={(queueId) => {
                  if (authenticated) {
                    void api
                      .retryBatchQueue(queueId)
                      .then((updated) => {
                        setQueues((prev) =>
                          prev.map((q) => (q.id === queueId ? updated : q)),
                        );
                        setStatusNotice(`Retrying failed items in “${updated.name}”.`);
                      })
                      .catch((err) =>
                        setStatusNotice(
                          err instanceof Error ? err.message : 'Failed to retry batch queue.',
                        ),
                      );
                    return;
                  }
                  setQueues((prev) =>
                    prev.map((q) =>
                      q.id === queueId
                        ? {
                            ...q,
                            status: 'running',
                            items: q.items.map((it) =>
                              it.status === 'failed' || it.status === 'skipped_budget'
                                ? {
                                    ...it,
                                    status: 'pending',
                                    attempt_count: 0,
                                    last_error: undefined,
                                  }
                                : it,
                            ),
                          }
                        : q,
                    ),
                  );
                }}
              />
            </div>
          )}

          {/* LAYER 3 SETTINGS & MODULE HUB */}
          {mode === 'settings' && (
            <div className="studio-single-col">
              <SettingsView
                activeDeviceProfile={activeDeviceProfile}
                deviceModules={deviceModules}
                onToggleDeviceModule={(profile, key, checked) => {
                  const existing = deviceModules.find((d) => d.device_profile === profile);
                  const next = existing
                    ? { ...existing, [key]: checked }
                    : { ...SAMPLE_DEVICE_MODULES[0], device_profile: profile, [key]: checked };
                  setDeviceModules((prev) =>
                    prev.map((d) => (d.device_profile === profile ? next : d)),
                  );
                  if (authenticated) {
                    void api
                      .updateDeviceModules(profile, next)
                      .catch((err) =>
                        setStatusNotice(
                          err instanceof Error ? err.message : 'Failed to persist module preference.',
                        ),
                      );
                  }
                }}
                presets={presets}
                onAddPreset={(name, handle) => {
                  if (authenticated) {
                    void api
                      .createChannelPreset({
                        name,
                        match_rules_json: {
                          channel_ids: [],
                          channel_handles: handle ? [handle] : [],
                          title_regex: null,
                        },
                        asr_provider_chain_json: ['sarvam:saaras:v4', 'captions'],
                        keyterm_pack_id: keytermPacks[0]?.id ?? null,
                        prompt_template_id: templates[0]?.id ?? null,
                        pacing_preset_json: config.pacing,
                        auto_car_export: false,
                        priority: 50,
                      })
                      .then((created) => setPresets((prev) => [...prev, created]))
                      .catch((err) =>
                        setStatusNotice(
                          err instanceof Error ? err.message : 'Failed to create preset.',
                        ),
                      );
                    return;
                  }
                  setPresets((prev) => [
                    ...prev,
                    {
                      id: `preset_${Date.now()}`,
                      name,
                      match_rules_json: {
                        channel_ids: [],
                        channel_handles: handle ? [handle] : [],
                        title_regex: null,
                      },
                      asr_provider_chain_json: ['sarvam:saaras:v4', 'captions'],
                      keyterm_pack_id: keytermPacks[0]?.id ?? null,
                      prompt_template_id: templates[0]?.id ?? null,
                      pacing_preset_json: config.pacing,
                      auto_car_export: false,
                      priority: 50,
                      is_builtin: false,
                      updated_at: new Date().toISOString(),
                    },
                  ]);
                }}
                onDeletePreset={(id) => {
                  setPresets((prev) => prev.filter((p) => p.id !== id));
                  if (authenticated) {
                    void api.deleteChannelPreset(id).catch(() => {});
                  }
                }}
                keytermPacks={keytermPacks}
                onAddKeytermToPack={(packId, term) => {
                  const pack = keytermPacks.find((p) => p.id === packId);
                  if (!pack || pack.terms_json.length >= 50) return;
                  const nextTerms = [...pack.terms_json, { term, aliases: [] }];
                  setKeytermPacks((prev) =>
                    prev.map((p) =>
                      p.id === packId ? { ...p, terms_json: nextTerms } : p,
                    ),
                  );
                  if (authenticated) {
                    void api
                      .updateKeytermPack(packId, { terms_json: nextTerms })
                      .catch(() => {});
                  }
                }}
                onRemoveKeytermFromPack={(packId, term) => {
                  const pack = keytermPacks.find((p) => p.id === packId);
                  if (!pack) return;
                  const nextTerms = pack.terms_json.filter((t) => t.term !== term);
                  setKeytermPacks((prev) =>
                    prev.map((p) =>
                      p.id === packId ? { ...p, terms_json: nextTerms } : p,
                    ),
                  );
                  if (authenticated) {
                    void api
                      .updateKeytermPack(packId, { terms_json: nextTerms })
                      .catch(() => {});
                  }
                }}
                templates={templates}
                onUpdateTemplate={(updated) => {
                  setTemplates((prev) =>
                    prev.map((t) => (t.id === updated.id ? updated : t)),
                  );
                  if (authenticated) {
                    void api
                      .updatePromptTemplate(updated.id, {
                        system_prompt: updated.system_prompt,
                        user_prompt_template: updated.user_prompt_template,
                      })
                      .catch(() => {});
                  }
                }}
                config={config}
                onConfigChange={(next) => {
                  setConfig(next);
                  if (authenticated) {
                    void api.updateGlobalConfig(next).catch(() => {});
                  }
                }}
                daemonStatus={daemonStatus}
                costSummary={costSummary}
                costLedger={costLedger}
                pats={pats}
                onCreatePat={(label) => {
                  if (authenticated) {
                    void api
                      .createPat(label)
                      .then((created) => setPats((prev) => [created, ...prev]))
                      .catch((err) =>
                        setStatusNotice(
                          err instanceof Error ? err.message : 'Failed to create PAT.',
                        ),
                      );
                    return;
                  }
                  const raw = `kural_pat_${Math.random().toString(36).slice(2, 14)}`;
                  setPats((prev) => [
                    {
                      id: `pat_${Date.now()}`,
                      label,
                      prefix: raw.slice(0, 14),
                      scopes: ['read', 'ingest', 'pace'],
                      created_at: new Date().toISOString(),
                      token_once: raw,
                    },
                    ...prev,
                  ]);
                }}
                onRevokePat={(id) => {
                  setPats((prev) => prev.filter((p) => p.id !== id));
                  if (authenticated) {
                    void api.revokePat(id).catch(() => {});
                  }
                }}
                passkeys={passkeys}
                passkeyBusy={passkeyBusy}
                passkeyNotice={passkeyNotice}
                onRegisterPasskey={(label) => {
                  setPasskeyNotice(null);
                  if (!authenticated) {
                    setPasskeyNotice('Sign in to register a WebAuthn passkey on your account.');
                    return;
                  }
                  if (!isWebAuthnSupported()) {
                    setPasskeyNotice('This browser does not support WebAuthn Passkeys.');
                    return;
                  }
                  setPasskeyBusy(true);
                  void (async () => {
                    try {
                      const opts = await api.beginPasskeyRegister(label);
                      const cred = await createPasskeyCredential(opts.public_key);
                      const saved = await api.finishPasskeyRegister(
                        opts.challenge_id,
                        cred,
                        label,
                      );
                      passkeysDeletedRef.current.delete(saved.id);
                      passkeysAddedRef.current.set(saved.id, saved);
                      setPasskeys((prev) => [
                        saved,
                        ...prev.filter((pk) => pk.id !== saved.id),
                      ]);
                      setPasskeyNotice(`Registered passkey "${saved.label}".`);
                    } catch (err) {
                      if (err instanceof DOMException && err.name === 'NotAllowedError') {
                        setPasskeyNotice('Passkey registration was cancelled or timed out.');
                      } else {
                        setPasskeyNotice(
                          err instanceof Error ? err.message : 'Failed to register passkey.',
                        );
                      }
                    } finally {
                      setPasskeyBusy(false);
                    }
                  })();
                }}
                onDeletePasskey={(id) => {
                  if (!authenticated) return;
                  setPasskeyBusy(true);
                  void api
                    .deletePasskey(id)
                    .then(() => {
                      passkeysAddedRef.current.delete(id);
                      passkeysDeletedRef.current.add(id);
                      setPasskeys((prev) => prev.filter((pk) => pk.id !== id));
                      setPasskeyNotice('Passkey removed.');
                    })
                    .catch((err) =>
                      setPasskeyNotice(
                        err instanceof Error ? err.message : 'Failed to remove passkey.',
                      ),
                    )
                    .finally(() => setPasskeyBusy(false));
                }}
                onMintPairToken={
                  authenticated
                    ? async () => {
                        const res = await api.createDaemonPairingToken();
                        return res.command;
                      }
                    : undefined
                }
                onProbeLocalLlm={async (target): Promise<HealthProbeResult> => {
                  if (authenticated) {
                    try {
                      return await api.probeLocalLlm(target);
                    } catch {
                      // Fall through to helpful probe status
                    }
                  }
                  if (target === 'ollama') {
                    return {
                      target,
                      status: 'cors_blocked',
                      detail:
                        'CORS blocked or Ollama offline on 127.0.0.1:11434 — run the OLLAMA_ORIGINS command above and restart Ollama.',
                      models: [],
                    };
                  }
                  if (target === 'lmstudio') {
                    return {
                      target,
                      status: 'offline',
                      detail:
                        'No response on 127.0.0.1:1234/v1/models — open LM Studio Developer tab, start server, and enable CORS.',
                      models: [],
                    };
                  }
                  return {
                    target,
                    status: daemonStatus.online ? 'connected' : 'offline',
                    detail: daemonStatus.online
                      ? 'Apple FM & unmodified local claude -p ready on paired Mac M4 Pro daemon.'
                      : 'Local Mac M4 Pro daemon offline.',
                    models: daemonStatus.online ? ['apple-foundation-26', 'claude-cli'] : [],
                  };
                }}
              />
            </div>
          )}
        </main>

        {/* Shared Media Player (kept mounted across read/pace/voice/car modes) */}
        {activeMediaSrc && (
          <div
            aria-label="Rendered media player"
            style={
              mode === 'car' || mode === 'voice'
                ? {
                    position: 'absolute',
                    width: '1px',
                    height: '1px',
                    overflow: 'hidden',
                    clipPath: 'inset(50%)',
                    pointerEvents: 'none',
                  }
                : {
                    padding: '10px 24px',
                    borderTop: '1px solid var(--border)',
                    background: 'var(--surface)',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                  }
            }
          >
            {mode !== 'car' && mode !== 'voice' && (
              <span
                className="kural-mono"
                style={{ fontSize: '12px', color: 'var(--ink-muted)', whiteSpace: 'nowrap' }}
              >
                {activeMediaIsPacedArtifact
                  ? activeMediaJob?.job_type === 'pace_mp4'
                    ? 'Paced MP4'
                    : 'Car M4A'
                  : effectiveAudioMode === 'live_pace'
                    ? 'Live Pace'
                    : 'Original'}
              </span>
            )}
            {activeMediaIsPacedArtifact && activeMediaJob?.job_type === 'pace_mp4' ? (
              <video
                ref={(el) => {
                  mediaElRef.current = el;
                }}
                src={activeMediaSrc}
                controls
                preload="metadata"
                onLoadedMetadata={handleMediaTimeUpdate}
                onTimeUpdate={handleMediaTimeUpdate}
                onPlay={() => setPlaying(true)}
                onPause={() => setPlaying(false)}
                onEnded={() => setPlaying(false)}
                style={{
                  width: mode === 'car' || mode === 'voice' ? '1px' : '100%',
                  maxHeight: '140px',
                  borderRadius: 'var(--radius-sm)',
                }}
              />
            ) : (
              <audio
                ref={(el) => {
                  mediaElRef.current = el;
                }}
                src={activeMediaSrc}
                controls
                preload="metadata"
                onLoadedMetadata={handleMediaTimeUpdate}
                onTimeUpdate={handleMediaTimeUpdate}
                onPlay={() => setPlaying(true)}
                onPause={() => setPlaying(false)}
                onEnded={() => setPlaying(false)}
                style={{ width: '100%' }}
              />
            )}
          </div>
        )}

        {/* Bottom Transport Dock */}
        {showTransport && activeSegment && (
          <TransportDock
            playing={playing}
            hasAudio={Boolean(activeMediaSrc)}
            onTogglePlay={() => setPlaying((p) => !p)}
            onSkipBack={() => seekBySeconds(-15)}
            onSkipForward={() => seekBySeconds(30)}
            activeTimestamp={formatTimestamp(
              activeMediaSrc ? Math.round(mediaCurrentSec * 1000) : activeSegment.start_ms,
            )}
            activeSnippet={activeText}
            origSec={paceEstimate.original_sec}
            pacedSec={paceEstimate.paced_sec}
            savedPct={paceEstimate.saved_pct}
            progressPct={progressPct}
            carModeActive={false}
            showCarToggle={activeProfileModules.car_audio}
            onToggleCarMode={() => updateParams({ mode: 'car' })}
          />
        )}
      </div>

      {/* Layer 2 Per-Video Config Drawer / Mobile Bottom Sheet */}
      <ConfigDrawer
        open={configOpen}
        onOpenChange={setConfigOpen}
        config={config}
        onChange={setConfig}
        templates={templates}
        origDurationSec={activeVideo.duration_sec ?? 5040}
        onApply={() => {
          if (authenticated && !activeVideo.is_sample) {
            void api.updateVideoOverrides(activeVideo.id, config).catch(() => {});
          }
          setStatusNotice('Updated Layer 2 pipeline overrides for this discourse.');
        }}
      />
    </div>
  );
}
