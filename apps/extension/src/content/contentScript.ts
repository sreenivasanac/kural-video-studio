import type { ActiveVideoPayload, ExtensionMessage, PacerState } from '../types';
import { extractActiveVideoContext } from './captionExtractor';
import { LiveVideoPacer } from './livePacer';

let cachedContext: ActiveVideoPayload | null = null;
let lastHref = window.location.href;

function broadcastPacerState(state: PacerState): void {
  try {
    void chrome.runtime
      .sendMessage({ type: 'PACER_STATE_UPDATE', state } satisfies ExtensionMessage)
      .catch(() => {
        // Side panel may not be open; ignore expected disconnect errors.
      });
  } catch {
    // Extension context invalidated during reload.
  }
}

const pacer = new LiveVideoPacer(undefined, (state) => {
  broadcastPacerState(state);
});

function getActiveVideoElement(): HTMLVideoElement | null {
  const candidates = Array.from(document.querySelectorAll('video'));
  if (candidates.length === 0) return null;
  const playing = candidates.find((v) => !v.paused && v.readyState >= 2);
  if (playing) return playing;
  const withDuration = candidates.find((v) => Number.isFinite(v.duration) && v.duration > 0);
  return withDuration ?? candidates[0];
}

async function refreshContext(force = false): Promise<ActiveVideoPayload | null> {
  if (window.location.href !== lastHref) {
    lastHref = window.location.href;
    cachedContext = null;
    pacer.detach();
  }

  if (cachedContext && !force) {
    const videoEl = getActiveVideoElement();
    if (videoEl) {
      cachedContext.currentTimeMs = Math.round((videoEl.currentTime || 0) * 1000);
      cachedContext.paused = videoEl.paused;
      if (Number.isFinite(videoEl.duration) && videoEl.duration > 0) {
        cachedContext.durationSec = Math.round(videoEl.duration);
      }
    }
    return cachedContext;
  }

  const extracted = await extractActiveVideoContext(document, window);
  cachedContext = extracted;

  const videoEl = getActiveVideoElement();
  if (videoEl) {
    pacer.attach(videoEl);
  }
  if (extracted) {
    pacer.setSegments(extracted.segments);
  }

  return extracted;
}

// Handle YouTube SPA navigation cleanly without stale captions
window.addEventListener('yt-navigate-finish', () => {
  if (window.location.href !== lastHref) {
    lastHref = window.location.href;
    cachedContext = null;
    pacer.detach();
  }
});

chrome.runtime.onMessage.addListener(
  (message: ExtensionMessage, _sender, sendResponse) => {
    if (!message || typeof message !== 'object') return false;

    switch (message.type) {
      case 'GET_VIDEO_CONTEXT': {
        void refreshContext(false)
          .then((payload) => {
            sendResponse({ ok: true, payload, pacerState: pacer.getState() });
          })
          .catch((err) => {
            sendResponse({
              ok: false,
              error: err instanceof Error ? err.message : 'Context extraction failed',
            });
          });
        return true;
      }

      case 'SEEK_VIDEO': {
        const video = getActiveVideoElement();
        if (!video) {
          sendResponse({ ok: false, error: 'No active <video> element found on tab.' });
          return false;
        }
        const targetSec = Math.max(0, message.timeMs / 1000);
        const clampedSec =
          Number.isFinite(video.duration) && video.duration > 0
            ? Math.min(video.duration, targetSec)
            : targetSec;
        video.currentTime = clampedSec;
        if (video.paused) {
          void video.play().catch(() => {
            // Autoplay policy may keep video paused; seek still succeeded.
          });
        }
        sendResponse({ ok: true, currentTimeMs: Math.round(clampedSec * 1000) });
        return false;
      }

      case 'SET_PACING': {
        const video = getActiveVideoElement();
        if (video) {
          pacer.attach(video);
        }
        if (cachedContext) {
          pacer.setSegments(cachedContext.segments);
        }
        const state = pacer.updateSettings(message.settings);
        sendResponse({ ok: true, state });
        return false;
      }

      case 'GET_PACER_STATE': {
        const video = getActiveVideoElement();
        if (video) {
          pacer.attach(video);
        }
        sendResponse({ ok: true, state: pacer.getState() });
        return false;
      }

      default:
        return false;
    }
  }
);
