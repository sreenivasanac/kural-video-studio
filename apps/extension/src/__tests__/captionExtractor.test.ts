import { describe, expect, it } from 'vitest';
import {
  buildJson3TrackUrl,
  extractYtInitialPlayerResponseFromText,
  normalizeYouTubeCaptionTracks,
  parseWebVtt,
  parseYouTubeJson3,
  selectPreferredCaptionTrack,
} from '../content/captionExtractor';

describe('captionExtractor: parseYouTubeJson3', () => {
  it('parses word-level tOffsetMs timings and preserves Tamil/Devanagari/English Unicode', () => {
    const fixture = {
      events: [
        { tStartMs: 0, dDurationMs: 500, segs: [{ utf8: '\n' }] },
        {
          tStartMs: 12000,
          dDurationMs: 4200,
          segs: [
            { utf8: 'Andal', tOffsetMs: 0, acAsrConf: 245 },
            { utf8: ' in', tOffsetMs: 420, acAsrConf: 250 },
            { utf8: ' Thiruppavai', tOffsetMs: 680, acAsrConf: 230 },
            { utf8: ' ஆழி', tOffsetMs: 1350, acAsrConf: 240 },
            { utf8: ' மழைக்கண்ணா', tOffsetMs: 1900, acAsrConf: 238 },
            { utf8: ' &amp; ', tOffsetMs: 2800 },
            { utf8: 'दृग्दृश्यविवेक', tOffsetMs: 3100, acAsrConf: 242 },
          ],
        },
        {
          tStartMs: 16800,
          dDurationMs: 2600,
          segs: [
            { utf8: 'Advaita&#39;s', tOffsetMs: 0, acAsrConf: 255 },
            { utf8: ' साक्षी', tOffsetMs: 900, acAsrConf: 248 },
          ],
        },
      ],
    };

    const parsed = parseYouTubeJson3(JSON.stringify(fixture));

    expect(parsed.granularity).toBe('word');
    expect(parsed.segments).toHaveLength(2);

    const first = parsed.segments[0];
    expect(first.start_ms).toBe(12000);
    expect(first.end_ms).toBe(16200);
    expect(first.text_codemix).toBe(
      'Andal in Thiruppavai ஆழி மழைக்கண்ணா & दृग्दृश्यविवेक'
    );
    expect(first.words_json).toBeTruthy();
    expect(first.words_json?.[0]).toMatchObject({ w: 'Andal', s: 12000, e: 12420 });
    expect(first.words_json?.[3]).toMatchObject({ w: 'ஆழி', s: 13350, e: 13900 });
    expect(first.words_json?.[4]).toMatchObject({ w: 'மழைக்கண்ணா', s: 13900, e: 14800 });
    expect(first.words_json?.[6]).toMatchObject({
      w: 'दृग्दृश्यविवेक',
      s: 15100,
      e: 16200,
    });
    expect(first.avg_confidence).toBeGreaterThan(0.9);

    const second = parsed.segments[1];
    expect(second.text_codemix).toBe("Advaita's साक्षी");
    expect(second.words_json?.[1]).toMatchObject({ w: 'साक्षी', s: 17700, e: 19400 });
  });

  it('falls back to chunk granularity when tOffsetMs is omitted', () => {
    const fixture = {
      events: [
        {
          tStartMs: 5000,
          dDurationMs: 3000,
          segs: [{ utf8: 'Plain manual caption line without word offsets.' }],
        },
      ],
    };

    const parsed = parseYouTubeJson3(fixture);
    expect(parsed.granularity).toBe('chunk');
    expect(parsed.segments).toHaveLength(1);
    expect(parsed.segments[0].words_json).toBeNull();
    expect(parsed.segments[0].start_ms).toBe(5000);
    expect(parsed.segments[0].end_ms).toBe(8000);
  });
});

describe('captionExtractor: parseWebVtt', () => {
  it('parses WebVTT cues with speakers, settings, Indic scripts, and inline timings', () => {
    const vtt = `WEBVTT
Kind: captions
Language: ta-IN

NOTE
Ignore this WebVTT comment block.

1
00:00:12.500 --> 00:00:16.250 align:start position:0%
<v Dushyanth Sridhar>ஆழி மழைக்கண்ணா — <c>Notice how vivid this verse is.</c>

2
00:17.000 --> 00:21.500
<v Swami Sarvapriyananda>रूपं दृश्यं <00:18.500>लोचनं दृक् &amp; Sakshi

00:21.600 --> 00:24.000
रूपं दृश्यं लोचनं दृक् & Sakshi
`;

    const parsed = parseWebVtt(vtt);
    expect(parsed.granularity).toBe('word');
    expect(parsed.segments).toHaveLength(2);

    expect(parsed.segments[0]).toMatchObject({
      start_ms: 12500,
      end_ms: 16250,
      speaker: 'Dushyanth Sridhar',
      text_codemix: 'ஆழி மழைக்கண்ணா — Notice how vivid this verse is.',
    });

    // Duplicate consecutive rolling cue merged end_ms to 24000
    expect(parsed.segments[1]).toMatchObject({
      start_ms: 17000,
      end_ms: 24000,
      speaker: 'Swami Sarvapriyananda',
      text_codemix: 'रूपं दृश्यं लोचनं दृक् & Sakshi',
    });
    expect(parsed.segments[1].words_json).toEqual([
      { w: 'रूपं दृश्यं', s: 17000, e: 18500 },
      { w: 'लोचनं दृक् & Sakshi', s: 18500, e: 21500 },
    ]);
  });
});

describe('captionExtractor: track preference & playerResponse extraction', () => {
  it('prefers manual caption tracks over auto-generated ASR tracks and appends fmt=json3', () => {
    const tracks = normalizeYouTubeCaptionTracks([
      {
        baseUrl: 'https://www.youtube.com/api/timedtext?v=abc12345&lang=en',
        languageCode: 'en',
        name: { simpleText: 'English (auto-generated)' },
        kind: 'asr',
        vssId: 'a.en',
      },
      {
        baseUrl: 'https://www.youtube.com/api/timedtext?v=abc12345&lang=ta',
        languageCode: 'ta-IN',
        name: { simpleText: 'Tamil (Manual)' },
        vssId: '.ta',
      },
    ]);

    const preferred = selectPreferredCaptionTrack(tracks);
    expect(preferred).not.toBeNull();
    expect(preferred?.isAutoGenerated).toBe(false);
    expect(preferred?.languageCode).toBe('ta-IN');
    expect(preferred?.baseUrl).toContain('fmt=json3');
    expect(
      buildJson3TrackUrl('https://www.youtube.com/api/timedtext?v=xyz&fmt=srv3')
    ).toContain('fmt=json3');
  });

  it('extracts ytInitialPlayerResponse JSON cleanly from inline script text', () => {
    const htmlScript = `var ytInitialPlayerResponse = {"videoDetails":{"videoId":"dQw4w9WgXcQ","title":"Advaita {Intro}","author":"Vedanta Society","lengthSeconds":"4320"},"captions":{"playerCaptionsTracklistRenderer":{"captionTracks":[]}}}; var other = 1;`;
    const extracted = extractYtInitialPlayerResponseFromText(htmlScript);
    expect(extracted?.videoDetails?.videoId).toBe('dQw4w9WgXcQ');
    expect(extracted?.videoDetails?.title).toBe('Advaita {Intro}');
    expect(extracted?.videoDetails?.lengthSeconds).toBe('4320');
  });
});
