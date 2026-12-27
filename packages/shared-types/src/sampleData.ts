import {
  EffectiveVideoConfigSchema,
  type BatchQueue,
  type ChannelPreset,
  type CostLedgerEntry,
  type CostSummary,
  type DaemonStatus,
  type DeviceModulesConfig,
  type EffectiveVideoConfig,
  type KeytermPack,
  type PersonalAccessToken,
  type PromptTemplate,
  type QaAnswer,
  type RenderJob,
  type Summary,
  type Transcript,
  type Video,
} from './schemas.js';

export const SAMPLE_DATA_LABEL = 'Sample demo data';

export const SAMPLE_VIDEOS: Video[] = [
  {
    id: 'vid_sample_dushyanth_04',
    source_platform: 'youtube',
    source_id: 'kural-demo-thiruppavai-04',
    source_url: 'https://www.youtube.com/watch?v=kural-demo-thiruppavai-04',
    title: 'Thiruppavai Pasuram 4: Aazhi Mazhai Kanna',
    channel_id: 'UC_dushyanth_sridhar_sample',
    channel_name: 'Dushyanth Sridhar',
    duration_sec: 68, // real bundled Sarvam bulbul:v3 sample
    thumbnail_url: null,
    detected_langs_json: [
      { lang: 'ta-IN', ratio: 0.48 },
      { lang: 'en-IN', ratio: 0.42 },
      { lang: 'sa-IN', ratio: 0.1 },
    ],
    media_cache_json: {
      audio_path: '/samples/dushyanth-04-orig.m4a',
      codec: 'aac',
      bytes: 490_862,
      cache_host: 'sample',
    },
    has_cached_audio: true,
    matched_preset_id: 'preset_dushyanth_tamil',
    overrides_json: {},
    status: 'ready',
    created_at: '2026-12-24T06:15:00Z',
    updated_at: '2026-12-24T06:18:00Z',
    is_sample: true,
  },
  {
    id: 'vid_sample_sarvapriyananda_01',
    source_platform: 'youtube',
    source_id: 'kural-demo-advaita-01',
    source_url: 'https://www.youtube.com/watch?v=kural-demo-advaita-01',
    title: 'Who Am I? — Drg-Drsya-Viveka & Advaita Vedanta',
    channel_id: 'UC_vedanta_ny_sample',
    channel_name: 'Swami Sarvapriyananda',
    duration_sec: 59, // real bundled Sarvam bulbul:v3 sample
    thumbnail_url: null,
    detected_langs_json: [
      { lang: 'en-IN', ratio: 0.78 },
      { lang: 'sa-IN', ratio: 0.22 },
    ],
    media_cache_json: {
      audio_path: '/samples/sarvapriyananda-01-orig.m4a',
      codec: 'aac',
      bytes: 421_190,
      cache_host: 'sample',
    },
    has_cached_audio: true,
    matched_preset_id: 'preset_vedanta_sarvapriyananda',
    overrides_json: {},
    status: 'ready',
    created_at: '2026-12-22T17:40:00Z',
    updated_at: '2026-12-22T17:44:00Z',
    is_sample: true,
  },
];

export const SAMPLE_TRANSCRIPTS: Record<string, Transcript> = {
  vid_sample_dushyanth_04: {
    id: 'tr_sample_dushyanth_04',
    video_id: 'vid_sample_dushyanth_04',
    provider: 'sarvam:saaras:v4',
    mode: 'codemix',
    language_code: 'ta-IN',
    keyterm_pack_id: 'pack_vaishnava_pasurams',
    timestamp_granularity: 'word',
    diarized: false,
    is_active: true,
    cost_usd_micros: 0,
    metadata_json: { sample: true, keyterm_recall: 0.96 },
    created_at: '2026-12-24T06:16:00Z',
    segments: [
      {
        id: 'seg_d_0',
        transcript_id: 'tr_sample_dushyanth_04',
        seq: 0,
        start_ms: 160,
        end_ms: 11_680,
        speaker: 'Dushyanth Sridhar',
        text_codemix:
          'Andal in Thiruppavai நாலாவது பாசுரத்தில் சொல்கிறாள் — ஆழி மழைக்கண்ணா ஒன்று நீ கை கரவேல். She addresses Parjanya Devata as an instrument of Narayana’s grace.',
        text_native:
          'ஆண்டாள் திருப்பாவை நாலாவது பாசுரத்தில் சொல்கிறாள் — ஆழி மழைக்கண்ணா ஒன்று நீ கை கரவேல். நாராயணனின் கருணையின் வடிவமாக பர்ஜன்ய தேவதையிடம் பேசுகிறாள்.',
        text_translit:
          'Andal Thiruppavai naalaavadhu paasuratthil solgiraal — Aazhi mazhai kannaa ondru nee kai karavel. Narayananin karunaiyin vadivamaaga Parjanya Devataiyidam pesugiraal.',
        text_english:
          'In the fourth verse of Thiruppavai, Andal invokes the ocean-cloud: “Hold nothing back.” She addresses Parjanya as an instrument of divine grace.',
        avg_confidence: 0.97,
      },
      {
        id: 'seg_d_1',
        transcript_id: 'tr_sample_dushyanth_04',
        seq: 1,
        start_ms: 13_536,
        end_ms: 26_784,
        speaker: 'Dushyanth Sridhar',
        text_codemix:
          'Notice how அவள் சொல்ற image எவ்வளவு vivid-ஆ இருக்கு: ஆழியுள் புக்கு முகந்து கொடு ஆர்த்தேறி — dive deep into the ocean, draw the water up, and rise roaring like a monsoon cloud.',
        text_native:
          'அவள் சொல்லும் காட்சி எவ்வளவு துல்லியமாக இருக்கிறது: ஆழியுள் புக்கு முகந்து கொடு ஆர்த்தேறி — கடலின் ஆழம் சென்று நீரை முகந்து, கார்மேகம் போல் முழங்கி மேலே ஏறி வா.',
        text_translit:
          'Aval sollum kaatchi evvalavu thulliyamaaga irukkiradhu: Aazhiyul pukku mugandhu kodu aarttheri — kadalin aazham sendru neerai mugandhu mele eri vaa.',
        text_english:
          'Notice how vivid her imagery is: “Dive into the depths of the ocean, draw up the waters completely, and ascend roaring” like a monsoon cloud.',
        avg_confidence: 0.96,
      },
      {
        id: 'seg_d_2',
        transcript_id: 'tr_sample_dushyanth_04',
        seq: 2,
        start_ms: 28_512,
        end_ms: 39_776,
        speaker: 'Dushyanth Sridhar',
        text_codemix:
          'ஊழி முதல்வன் உருவம் போல் மெய் கறுத்து — the cloud turns dark like the Primordial Lord, flashing like the Sudarshana Chakram in Padmanabha’s right hand.',
        text_native:
          'ஊழி முதல்வன் உருவம் போல் மெய் கறுத்து — ஆதி முதல்வனான பத்மநாபனின் திருமேனி போல் கறுத்து, வலக்கரத்துச் சக்கரம் போல் மின்னி ஒளி வீசுகிறது.',
        text_translit:
          'Oozhi mudhalvan uruvam pol mei karutthu — Padmanabhanin thirumeni pol karutthu, valakkaratthuch chakram pol minni oli veesugiradhu.',
        text_english:
          '“Darkening like the form of the Primordial One” — the raincloud takes on Padmanabha’s deep hue, flashing like the Sudarshana discus.',
        avg_confidence: 0.95,
      },
      {
        id: 'seg_d_3',
        transcript_id: 'tr_sample_dushyanth_04',
        seq: 3,
        start_ms: 41_664,
        end_ms: 53_408,
        speaker: 'Dushyanth Sridhar',
        text_codemix:
          'இங்கே ஒரு subtle-ஆன philosophical layer இருக்கு. சார்ங்கம் உதைத்த சரமழை போல் — just as arrows from the Sarnga bow never miss, an Acharya’s grace reaches every sincere seeker.',
        text_native:
          'இங்கே ஒரு நுட்பமான தத்துவ அடுக்கு உள்ளது. சார்ங்கம் உதைத்த சரமழை போல் — சார்ங்க வில்லின் அம்புகள் இலக்கைத் தவறாதது போல், ஆச்சாரியனின் அருள் அனைவரையும் சென்றடையும்.',
        text_translit:
          'Inge oru nutpamaana thatthuva adukku ulladhu. Saarngam udhaittha saramazhai pol — Aachaariyanin arul anaivaraiyum sendradaiyum.',
        text_english:
          'There is a subtle philosophical layer here. Like arrows from the Sarnga bow, the teacher’s compassion falls evenly on every receptive heart.',
        avg_confidence: 0.96,
      },
      {
        id: 'seg_d_4',
        transcript_id: 'tr_sample_dushyanth_04',
        seq: 4,
        start_ms: 55_040,
        end_ms: 67_232,
        speaker: 'Dushyanth Sridhar',
        text_codemix:
          'கடைசி வரியில் Andal concludes: வாழ உலகினில் பெய்திடாய் — pour so the whole world may flourish, not just Ayarpadi. That universal outlook is the heartbeat of Divya Prabandham.',
        text_native:
          'கடைசி வரியில் ஆண்டாள் முடிக்கிறாள்: வாழ உலகினில் பெய்திடாய் — ஆயர்பாடி மட்டுமல்ல, உலகம் முழுவதும் செழித்து வாழ மழை பொழிய வேண்டும்.',
        text_translit:
          'Kadaisi variyil Andal mudikkiraal: Vaazha ulaginil peidhidaai — ulagam muzhuvadhum sezhitthu vaazha mazhai pozhiya vendum.',
        text_english:
          'Andal closes: “Pour down so the entire world may prosper” — not only Ayarpadi, but all beings. That universal outlook defines the Divya Prabandham.',
        avg_confidence: 0.98,
      },
    ],
  },
  vid_sample_sarvapriyananda_01: {
    id: 'tr_sample_sarvapriyananda_01',
    video_id: 'vid_sample_sarvapriyananda_01',
    provider: 'sarvam:saaras:v4',
    mode: 'codemix',
    language_code: 'en-IN',
    keyterm_pack_id: 'pack_advaita_vedanta',
    timestamp_granularity: 'word',
    diarized: false,
    is_active: true,
    cost_usd_micros: 0,
    metadata_json: { sample: true, keyterm_recall: 0.97 },
    created_at: '2026-12-22T17:42:00Z',
    segments: [
      {
        id: 'seg_s_0',
        transcript_id: 'tr_sample_sarvapriyananda_01',
        seq: 0,
        start_ms: 0,
        end_ms: 13_141,
        speaker: 'Swami Sarvapriyananda',
        text_codemix:
          'In the first verse of दृग्दृश्यविवेक (Drg-Drsya-Viveka), Advaita Vedanta draws its sharpest line: रूपं दृश्यं लोचनं दृक् — form is the seen, the eye is the seer.',
        text_native:
          'दृग्दृश्यविवेक के प्रथम श्लोक में अद्वैत वेदान्त का मूल भेद बताया गया है — रूपं दृश्यं लोचनं दृक्, तद्दृश्यं दृक्तु मानसम्।',
        text_translit:
          'Drg-Drsya-Viveka ke pratham shloka mein Advaita Vedanta ka moola bheda hai — Rupam drsyam lochanam drk, tad-drsyam drk tu maanasam.',
        text_english:
          'In the opening verse of Drg-Drsya-Viveka, Advaita Vedanta draws its foundational distinction: external form is the seen, the eye is the seer.',
        avg_confidence: 0.98,
      },
      {
        id: 'seg_s_1',
        transcript_id: 'tr_sample_sarvapriyananda_01',
        seq: 1,
        start_ms: 14_541,
        end_ms: 27_938,
        speaker: 'Swami Sarvapriyananda',
        text_codemix:
          'Then it goes deeper: तद्दृश्यं दृक्तु मानसम् — even the eyes are known by the mind, and every वृत्ति (vritti) is witnessed directly by साक्षी (Sakshi), pure awareness.',
        text_native:
          'फिर ग्रन्थ एक पग भीतर जाता है: तद्दृश्यं दृक्तु मानसम् — नेत्र भी मन के लिए दृश्य हैं, और मन की प्रत्येक वृत्ति का द्रष्टा केवल साक्षी चैतन्य है।',
        text_translit:
          'Phir grantha ek pag bheetar jaata hai: Tad-drsyam drk tu maanasam — man ki pratyek vritti ka drashtaa keval Sakshi Chaitanya hai.',
        text_english:
          'Then the inquiry moves inward: the eyes are known by the mind, and every thought-wave (vritti) is witnessed directly by the Sakshi — pure awareness.',
        avg_confidence: 0.97,
      },
      {
        id: 'seg_s_2',
        transcript_id: 'tr_sample_sarvapriyananda_01',
        seq: 2,
        start_ms: 29_338,
        end_ms: 38_554,
        speaker: 'Swami Sarvapriyananda',
        text_codemix:
          'Notice the consequence: whatever you can observe — anger, fatigue, even doubt about Brahman — is दृश्य (drsya), an object in awareness, never the subject you are.',
        text_native:
          'इसका गहरा प्रभाव है: जो कुछ भी तुम देख सकते हो — क्रोध, थकान, यहाँ तक कि ब्रह्म के विषय में संदेह — वह सब दृश्य है, द्रष्टा आत्मा नहीं।',
        text_translit:
          'Jo kuch bhi tum dekh sakte ho — krodh, thakaan, Brahman ke vishay mein sandeh — vah sab drsya hai, drashtaa Atman nahin.',
        text_english:
          'Notice the consequence: anything you can observe — anger, fatigue, even doubt — is the seen (drsya), never the subject you truly are.',
        avg_confidence: 0.96,
      },
      {
        id: 'seg_s_3',
        transcript_id: 'tr_sample_sarvapriyananda_01',
        seq: 3,
        start_ms: 39_954,
        end_ms: 48_743,
        speaker: 'Swami Sarvapriyananda',
        text_codemix:
          'The Sakshi is never seen as an object. Just as light reveals every chair in this room without needing another lamp, Atman is स्वयंप्रकाश (self-luminous).',
        text_native:
          'साक्षी स्वयं कभी दृश्य नहीं बनता। जैसे कक्ष का प्रकाश हर वस्तु को प्रकाशित करता है पर प्रकाश के लिए दूसरा दीपक नहीं चाहिए, वैसे ही आत्मा स्वयंप्रकाश है।',
        text_translit:
          'Sakshi svayam kabhi drsya nahin banta. Jaise prakaash ke liye doosra deepak nahin chaahiye, vaise hi Atman svayamprakaasha hai.',
        text_english:
          'The witness is never reduced to an object. Like light illuminating a room without needing a second lamp, Atman is self-luminous.',
        avg_confidence: 0.97,
      },
      {
        id: 'seg_s_4',
        transcript_id: 'tr_sample_sarvapriyananda_01',
        seq: 4,
        start_ms: 50_143,
        end_ms: 58_932,
        speaker: 'Swami Sarvapriyananda',
        text_codemix:
          'Verify this right now in direct experience — अपरोक्षानुभूति (aparokshanubhuti). You do not manufacture awareness; you stop misidentifying with passing scenery.',
        text_native:
          'यहीं रुककर प्रत्यक्ष अनुभव में परखिए — अपरोक्षानुभूति। चैतन्य को बनाना नहीं पड़ता; केवल बदलते दृश्यों से तादात्म्य छोड़ना पर्याप्त है।',
        text_translit:
          'Yaheen rukkar pratyaksha anubhava mein parakhiye — aparokshanubhuti. Chaitanya ko banaanaa nahin padtaa.',
        text_english:
          'Verify this now in direct experience (aparokshanubhuti). Awareness is not manufactured; you simply stop misidentifying with passing scenery.',
        avg_confidence: 0.98,
      },
    ],
  },
};

export const SAMPLE_SUMMARIES: Record<string, Record<string, Summary>> = {
  vid_sample_dushyanth_04: {
    tpl_discourse_study: {
      id: 'sum_d_commentary',
      video_id: 'vid_sample_dushyanth_04',
      transcript_id: 'tr_sample_dushyanth_04',
      prompt_template_id: 'tpl_discourse_study',
      llm_provider: 'gemini_byok',
      llm_model: 'gemini-3.5-flash',
      content_md:
        '### Verse & Commentary\n- Invocation to Parjanya links ecological abundance with Narayana’s grace.\n- Ocean-to-cloud cycle mirrors the Acharya absorbing scriptural depth before teaching.\n- “Vaazha ulaginil” widens the prayer from Ayarpadi to universal flourishing.',
      structured_json: {
        points: [
          {
            start_ms: 160,
            text: 'Invocation to Parjanya links ecological abundance with Narayana’s unconditional grace.',
          },
          {
            start_ms: 13_536,
            text: 'Ocean-to-cloud cycle mirrors the Acharya absorbing scriptural depth before teaching.',
          },
          {
            start_ms: 55_040,
            text: '“Vaazha ulaginil” widens the prayer from one village to universal flourishing.',
          },
        ],
        chapters: [
          {
            title: 'Invocation to Aazhi Mazhai Kanna',
            start_ms: 160,
            end_ms: 13_536,
            duration_label: '0:13',
            takeaways: ['Parjanya addressed as messenger of Narayana'],
          },
          {
            title: 'Drawing deep from the ocean of shastra',
            start_ms: 13_536,
            end_ms: 28_512,
            duration_label: '0:15',
            takeaways: ['Aazhiyul pukku metaphor for full preparation'],
          },
          {
            title: 'Padmanabha iconography in monsoon imagery',
            start_ms: 28_512,
            end_ms: 55_040,
            duration_label: '0:26',
            takeaways: ['Sudarshana lightning and Sarnga bow impartiality'],
          },
          {
            title: 'Universal welfare: Vaazha ulaginil',
            start_ms: 55_040,
            end_ms: 67_232,
            duration_label: '0:12',
            takeaways: ['Divya Prabandham benediction for all beings'],
          },
        ],
        quotes: [
          {
            start_ms: 13_536,
            text: 'ஆழியுள் புக்கு முகந்து கொடு ஆர்த்தேறி — dive deep, draw fully, rise roaring.',
          },
          {
            start_ms: 55_040,
            text: 'வாழ உலகினில் பெய்திடாய் — pour so the whole world may flourish.',
          },
        ],
        glossary: [
          {
            term: 'Thiruppavai',
            script_hint: 'திருப்பாவை',
            meaning: 'Andal’s 30-verse Margazhi Tamil Prabandham hymn.',
          },
          {
            term: 'Parjanya',
            script_hint: 'பர்ஜன்யன்',
            meaning: 'Vedic presiding deity of rainclouds and nourishment.',
          },
          {
            term: 'Sarnga',
            script_hint: 'சார்ங்கம்',
            meaning: 'Bow of Vishnu, symbolizing unerring grace.',
          },
        ],
      },
      cost_usd_micros: 0,
      latency_ms: 1420,
      created_at: '2026-12-24T06:17:00Z',
    },
    tpl_takeaways_quotes: {
      id: 'sum_d_takeaways',
      video_id: 'vid_sample_dushyanth_04',
      transcript_id: 'tr_sample_dushyanth_04',
      prompt_template_id: 'tpl_takeaways_quotes',
      llm_provider: 'gemini_byok',
      llm_model: 'gemini-3.5-flash',
      content_md: '### Key Takeaways + Quotes',
      structured_json: {
        points: [
          {
            start_ms: 34_000,
            text: 'Key verse: “Aazhiyul pukku mugandhu kodu aarttheri” — generosity begins with full preparation.',
          },
          {
            start_ms: 88_000,
            text: 'Sarnga bow simile emphasizes impartiality and steady cadence in sharing knowledge.',
          },
          {
            start_ms: 118_000,
            text: 'Universal welfare overrides parochial devotion in Tamil Vaishnava poetry.',
          },
        ],
        chapters: [
          {
            title: 'Invocation to Aazhi Mazhai Kanna',
            start_ms: 12_000,
            duration_label: '14m',
            takeaways: [],
          },
          {
            title: 'Drawing deep from the ocean of shastra',
            start_ms: 34_000,
            duration_label: '22m',
            takeaways: [],
          },
          {
            title: 'Padmanabha iconography in monsoon imagery',
            start_ms: 62_000,
            duration_label: '26m',
            takeaways: [],
          },
          {
            title: 'Universal welfare: Vaazha ulaginil',
            start_ms: 118_000,
            duration_label: '22m',
            takeaways: [],
          },
        ],
        quotes: [],
        glossary: [],
      },
      cost_usd_micros: 0,
      latency_ms: 1180,
      created_at: '2026-12-24T06:17:30Z',
    },
    tpl_study_outline: {
      id: 'sum_d_outline',
      video_id: 'vid_sample_dushyanth_04',
      transcript_id: 'tr_sample_dushyanth_04',
      prompt_template_id: 'tpl_study_outline',
      llm_provider: 'gemini_byok',
      llm_model: 'gemini-3.5-flash',
      content_md: '### Study Outline',
      structured_json: {
        points: [
          { start_ms: 12_000, text: 'I. Context of Pasuram 4 in the Thiruppavai sequence' },
          { start_ms: 62_000, text: 'II. Visual metaphors: Padmanabha, Sudarshana Chakram, Sarnga' },
          { start_ms: 118_000, text: 'III. Universal benediction and practical takeaway' },
        ],
        chapters: [
          { title: 'Invocation to Aazhi Mazhai Kanna', start_ms: 12_000, duration_label: '14m', takeaways: [] },
          { title: 'Drawing deep from the ocean of shastra', start_ms: 34_000, duration_label: '22m', takeaways: [] },
          { title: 'Padmanabha iconography in monsoon imagery', start_ms: 62_000, duration_label: '26m', takeaways: [] },
          { title: 'Universal welfare: Vaazha ulaginil', start_ms: 118_000, duration_label: '22m', takeaways: [] },
        ],
        quotes: [],
        glossary: [],
      },
      cost_usd_micros: 0,
      latency_ms: 980,
      created_at: '2026-12-24T06:18:00Z',
    },
  },
  vid_sample_sarvapriyananda_01: {
    tpl_discourse_study: {
      id: 'sum_s_commentary',
      video_id: 'vid_sample_sarvapriyananda_01',
      transcript_id: 'tr_sample_sarvapriyananda_01',
      prompt_template_id: 'tpl_discourse_study',
      llm_provider: 'gemini_byok',
      llm_model: 'gemini-3.5-flash',
      content_md: '### Verse & Commentary — Drg-Drsya-Viveka',
      structured_json: {
        points: [
          {
            start_ms: 0,
            text: 'Seer-seen discrimination steps cleanly from external form → eye → mind → Sakshi.',
          },
          {
            start_ms: 29_338,
            text: 'Emotional restlessness loses its grip once recognized as an observed object (drsya).',
          },
          {
            start_ms: 39_954,
            text: 'Self-luminosity (svayam-prakasha) resolves infinite regress in consciousness.',
          },
        ],
        chapters: [
          {
            title: 'Verse 1: The Seer and the Seen',
            start_ms: 0,
            duration_label: '0:13',
            takeaways: ['Rupam drsyam lochanam drk'],
          },
          {
            title: 'Witnessing vrittis through Sakshi',
            start_ms: 14_541,
            duration_label: '0:13',
            takeaways: ['Mental modifications are known objects'],
          },
          {
            title: 'Why Atman is self-luminous',
            start_ms: 39_954,
            duration_label: '0:09',
            takeaways: ['Light requires no second lamp'],
          },
          {
            title: 'Direct verification (Aparokshanubhuti)',
            start_ms: 50_143,
            duration_label: '0:09',
            takeaways: ['Stop misidentifying with passing scenery'],
          },
        ],
        quotes: [
          { start_ms: 0, text: 'रूपं दृश्यं लोचनं दृक् — form is the seen, the eye is the seer.' },
          { start_ms: 39_954, text: 'Atman is स्वयंप्रकाश — self-luminous awareness.' },
        ],
        glossary: [
          { term: 'Sakshi', script_hint: 'साक्षी', meaning: 'The unchanging witness awareness.' },
          { term: 'Vritti', script_hint: 'वृत्ति', meaning: 'A wave or modification arising in the mind.' },
          { term: 'Aparokshanubhuti', script_hint: 'अपरोक्षानुभूति', meaning: 'Direct, unmediated self-verification.' },
        ],
      },
      cost_usd_micros: 0,
      latency_ms: 1310,
      created_at: '2026-12-22T17:43:00Z',
    },
    tpl_takeaways_quotes: {
      id: 'sum_s_takeaways',
      video_id: 'vid_sample_sarvapriyananda_01',
      transcript_id: 'tr_sample_sarvapriyananda_01',
      prompt_template_id: 'tpl_takeaways_quotes',
      llm_provider: 'gemini_byok',
      llm_model: 'gemini-3.5-flash',
      content_md: '### Key Takeaways + Quotes',
      structured_json: {
        points: [
          { start_ms: 44_000, text: 'Rule of thumb: “What is seen is not the seer.” Apply directly to passing thoughts.' },
          { start_ms: 101_000, text: 'Awareness is the lamp, never another piece of furniture inside the room.' },
          { start_ms: 129_000, text: 'Aparokshanubhuti is immediate verification, not distant belief.' },
        ],
        chapters: [
          { title: 'Verse 1: The Seer and the Seen', start_ms: 18_000, duration_label: '16m', takeaways: [] },
          { title: 'Witnessing vrittis through Sakshi', start_ms: 44_000, duration_label: '20m', takeaways: [] },
          { title: 'Why Atman is self-luminous', start_ms: 101_000, duration_label: '19m', takeaways: [] },
          { title: 'Direct verification (Aparokshanubhuti)', start_ms: 129_000, duration_label: '17m', takeaways: [] },
        ],
        quotes: [],
        glossary: [],
      },
      cost_usd_micros: 0,
      latency_ms: 1020,
      created_at: '2026-12-22T17:43:30Z',
    },
    tpl_study_outline: {
      id: 'sum_s_outline',
      video_id: 'vid_sample_sarvapriyananda_01',
      transcript_id: 'tr_sample_sarvapriyananda_01',
      prompt_template_id: 'tpl_study_outline',
      llm_provider: 'gemini_byok',
      llm_model: 'gemini-3.5-flash',
      content_md: '### Study Outline',
      structured_json: {
        points: [
          { start_ms: 18_000, text: 'I. Verse 1 breakdown: Rupam, Lochanam, Manas, Sakshi' },
          { start_ms: 75_000, text: 'II. Psychological freedom from mental vrittis' },
          { start_ms: 129_000, text: 'III. Direct inquiry exercise in everyday life' },
        ],
        chapters: [
          { title: 'Verse 1: The Seer and the Seen', start_ms: 18_000, duration_label: '16m', takeaways: [] },
          { title: 'Witnessing vrittis through Sakshi', start_ms: 44_000, duration_label: '20m', takeaways: [] },
          { title: 'Why Atman is self-luminous', start_ms: 101_000, duration_label: '19m', takeaways: [] },
          { title: 'Direct verification (Aparokshanubhuti)', start_ms: 129_000, duration_label: '17m', takeaways: [] },
        ],
        quotes: [],
        glossary: [],
      },
      cost_usd_micros: 0,
      latency_ms: 920,
      created_at: '2026-12-22T17:44:00Z',
    },
  },
};

export const SAMPLE_QA: Record<string, QaAnswer[]> = {
  vid_sample_dushyanth_04: [
    {
      id: 'qa_d_1',
      question: 'Why does Andal compare the raincloud to an Acharya?',
      answer:
        'Just as the raincloud dives into the ocean to draw water completely before pouring evenly on the earth, an Acharya immerses deeply in the shastras and shares grace impartially like arrows from the Sarnga bow.',
      citations: [
        { start_ms: 13_536, excerpt: 'ஆழியுள் புக்கு முகந்து கொடு ஆர்த்தேறி' },
        { start_ms: 41_664, excerpt: 'சார்ங்கம் உதைத்த சரமழை போல்' },
      ],
      llm_provider: 'gemini_byok',
      llm_model: 'gemini-3.5-flash',
      cost_usd_micros: 0,
      created_at: '2026-12-24T06:20:00Z',
    },
  ],
  vid_sample_sarvapriyananda_01: [
    {
      id: 'qa_s_1',
      question: 'How does Sakshi avoid an infinite regress of observers?',
      answer:
        'Swami Sarvapriyananda explains that Atman / Sakshi is self-luminous (svayam-prakasha): like a lamp that reveals every object in a room without requiring a second lamp to reveal the light itself.',
      citations: [
        { start_ms: 39_954, excerpt: 'Atman is स्वयंप्रकाश (self-luminous)' },
      ],
      llm_provider: 'gemini_byok',
      llm_model: 'gemini-3.5-flash',
      cost_usd_micros: 0,
      created_at: '2026-12-22T17:46:00Z',
    },
  ],
};

export const SAMPLE_KEYTERM_PACKS: KeytermPack[] = [
  {
    id: 'pack_vaishnava_pasurams',
    name: 'Vaishnava / Tamil Pasurams',
    language_tags_json: ['ta-IN', 'sa-IN', 'en-IN'],
    description: 'Thiruppavai, Divya Prabandham, and Tamil Upanyasam glossary.',
    terms_json: [
      { term: 'Thiruppavai', script_hint: 'திருப்பாவை', aliases: ['Tiruppavai'] },
      { term: 'Pasuram', script_hint: 'பாசுரம்', aliases: ['Paasuram'] },
      { term: 'Parjanya', script_hint: 'பர்ஜன்யன்', aliases: [] },
      { term: 'Padmanabha', script_hint: 'பத்மநாபன்', aliases: [] },
      { term: 'Sudarshana Chakram', script_hint: 'சுதர்சன சக்கரம்', aliases: [] },
      { term: 'Sarnga', script_hint: 'சார்ங்கம்', aliases: [] },
      { term: 'Divya Prabandham', script_hint: 'திவ்ய பிரபந்தம்', aliases: [] },
    ],
    updated_at: '2026-12-24T06:00:00Z',
  },
  {
    id: 'pack_advaita_vedanta',
    name: 'Advaita Vedanta & Upanishads',
    language_tags_json: ['sa-IN', 'en-IN'],
    description: 'Core Sanskrit epistemology terms for Vedanta discourses.',
    terms_json: [
      { term: 'Advaita', script_hint: 'अद्वैत', aliases: [] },
      { term: 'Brahman', script_hint: 'ब्रह्मन्', aliases: [] },
      { term: 'Drg-Drsya-Viveka', script_hint: 'दृग्दृश्यविवेक', aliases: [] },
      { term: 'Sakshi', script_hint: 'साक्षी', aliases: ['Saakshi'] },
      { term: 'Vritti', script_hint: 'वृत्ति', aliases: [] },
      { term: 'Svayamprakasha', script_hint: 'स्वयंप्रकाश', aliases: [] },
      { term: 'Aparokshanubhuti', script_hint: 'अपरोक्षानुभूति', aliases: [] },
    ],
    updated_at: '2026-12-22T17:00:00Z',
  },
];

export const SAMPLE_PROMPT_TEMPLATES: PromptTemplate[] = [
  {
    id: 'tpl_discourse_study',
    name: 'Verse & Commentary',
    kind: 'summary',
    system_prompt:
      'Summarize spiritual and literary discourses accurately while preserving exact Tamil and Sanskrit verses alongside English explanations.',
    user_prompt_template:
      'Title: {{title}}\nKeyterms: {{keyterms}}\nTranscript:\n{{transcript}}\n\nExtract timestamped commentary points, chapters, and notable verses.',
    is_default: true,
    updated_at: '2026-12-20T10:00:00Z',
  },
  {
    id: 'tpl_takeaways_quotes',
    name: 'Key Takeaways + Quotes',
    kind: 'summary',
    system_prompt:
      'Produce concise, directly verifiable takeaways and verbatim quotes with [MM:SS] timestamps.',
    user_prompt_template:
      'Title: {{title}}\nKeyterms: {{keyterms}}\nTranscript:\n{{transcript}}',
    is_default: false,
    updated_at: '2026-12-20T10:00:00Z',
  },
  {
    id: 'tpl_study_outline',
    name: 'Study Outline',
    kind: 'summary',
    system_prompt:
      'Create a structured Roman-numeral study outline suitable for revision notes.',
    user_prompt_template:
      'Title: {{title}}\nTranscript:\n{{transcript}}',
    is_default: false,
    updated_at: '2026-12-20T10:00:00Z',
  },
];

export const SAMPLE_CHANNEL_PRESETS: ChannelPreset[] = [
  {
    id: 'preset_dushyanth_tamil',
    name: 'Tamil / Dushyanth Sridhar',
    match_rules_json: {
      channel_ids: ['UC_dushyanth_sridhar_sample'],
      channel_handles: ['@DushyanthSridhar'],
      title_regex: null,
    },
    asr_provider_chain_json: ['sarvam:saaras:v4', 'gemini-3.5-flash', 'indicconformer'],
    keyterm_pack_id: 'pack_vaishnava_pasurams',
    prompt_template_id: 'tpl_discourse_study',
    pacing_preset_json: {
      base_speed: 1.2,
      pause_floor_ms: 250,
      breath_pad_ms: 80,
      silence_speed: 2.6,
      vad_threshold: 0.5,
      filler_trim_enabled: false,
      adaptive_curve_enabled: true,
      target_syllables_per_sec: 5.2,
      adaptive_min_speed: 0.95,
      adaptive_max_speed: 1.6,
      stretch_engine: 'signalsmith',
    },
    auto_car_export: true,
    priority: 10,
    is_builtin: true,
    updated_at: '2026-12-24T06:00:00Z',
  },
  {
    id: 'preset_vedanta_sarvapriyananda',
    name: 'Vedanta / Swami Sarvapriyananda',
    match_rules_json: {
      channel_ids: ['UC_vedanta_ny_sample'],
      channel_handles: ['@VedantaNY'],
      title_regex: null,
    },
    asr_provider_chain_json: ['sarvam:saaras:v4', 'captions', 'gemini-3.5-flash'],
    keyterm_pack_id: 'pack_advaita_vedanta',
    prompt_template_id: 'tpl_discourse_study',
    pacing_preset_json: {
      base_speed: 1.25,
      pause_floor_ms: 220,
      breath_pad_ms: 80,
      silence_speed: 2.8,
      vad_threshold: 0.5,
      filler_trim_enabled: false,
      adaptive_curve_enabled: true,
      target_syllables_per_sec: 5.4,
      adaptive_min_speed: 0.95,
      adaptive_max_speed: 1.65,
      stretch_engine: 'sonic',
    },
    auto_car_export: true,
    priority: 20,
    is_builtin: true,
    updated_at: '2026-12-22T17:00:00Z',
  },
];

export const SAMPLE_DEVICE_MODULES: DeviceModulesConfig[] = [
  {
    device_profile: 'web_desktop',
    read: true,
    live_pace: true,
    render_pace: true,
    car_audio: true,
    voice_accent: true,
    voice_lipsync: false,
    batch_queue: true,
    default_tab: 'read',
    compact_density: false,
    updated_at: '2026-12-26T08:00:00Z',
  },
  {
    device_profile: 'pwa_mobile',
    read: true,
    live_pace: true,
    render_pace: true,
    car_audio: true,
    voice_accent: false,
    voice_lipsync: false,
    batch_queue: true,
    default_tab: 'car',
    compact_density: true,
    updated_at: '2026-12-26T08:00:00Z',
  },
  {
    device_profile: 'extension_desktop',
    read: true,
    live_pace: true,
    render_pace: false,
    car_audio: false,
    voice_accent: false,
    voice_lipsync: false,
    batch_queue: false,
    default_tab: 'read',
    compact_density: true,
    updated_at: '2026-12-26T08:00:00Z',
  },
];

export const SAMPLE_BATCH_QUEUES: BatchQueue[] = [
  {
    id: 'bq_sample_margazhi_2026',
    name: 'Thiruppavai Margazhi 2026 Series (Sample)',
    source_type: 'playlist',
    source_url: 'https://www.youtube.com/playlist?list=PL_kural_sample_thiruppavai',
    preset_id: 'preset_dushyanth_tamil',
    pipeline_stages_json: ['ingest', 'asr', 'summary', 'car_m4a'],
    status: 'paused',
    concurrency: 2,
    max_item_cost_micros: 500_000,
    max_total_cost_micros: 3_000_000,
    spent_cost_micros: 680_000,
    created_at: '2026-12-24T05:30:00Z',
    updated_at: '2026-12-24T06:30:00Z',
    items: [
      {
        id: 'bqi_1',
        queue_id: 'bq_sample_margazhi_2026',
        video_id: 'vid_sample_dushyanth_04',
        source_url: 'https://www.youtube.com/watch?v=kural-demo-thiruppavai-04',
        title: 'Pasuram 4: Aazhi Mazhai Kanna',
        position: 0,
        status: 'done',
        attempt_count: 1,
        estimated_cost_micros: 340_000,
        actual_cost_micros: 340_000,
      },
      {
        id: 'bqi_2',
        queue_id: 'bq_sample_margazhi_2026',
        video_id: null,
        source_url: 'https://www.youtube.com/watch?v=kural-demo-thiruppavai-05',
        title: 'Pasuram 5: Maayanai Mannu Vada Madhurai',
        position: 1,
        status: 'done',
        attempt_count: 1,
        estimated_cost_micros: 340_000,
        actual_cost_micros: 340_000,
      },
      {
        id: 'bqi_3',
        queue_id: 'bq_sample_margazhi_2026',
        video_id: null,
        source_url: 'https://www.youtube.com/watch?v=kural-demo-thiruppavai-06',
        title: 'Pasuram 6: Pullum Silambina Kaan',
        position: 2,
        status: 'pending',
        attempt_count: 0,
        estimated_cost_micros: 320_000,
        actual_cost_micros: 0,
      },
      {
        id: 'bqi_4',
        queue_id: 'bq_sample_margazhi_2026',
        video_id: null,
        source_url: 'https://www.youtube.com/watch?v=kural-demo-thiruppavai-marathon',
        title: 'Full 3-Hour Compilation (Exceeds $0.50 item cap)',
        position: 3,
        status: 'skipped_budget',
        attempt_count: 0,
        estimated_cost_micros: 960_000,
        actual_cost_micros: 0,
        last_error: 'Estimated $0.96 exceeds $0.50 per-item budget cap',
      },
    ],
  },
];

export const SAMPLE_COST_LEDGER: CostLedgerEntry[] = [
  {
    id: 'cl_1',
    video_id: 'vid_sample_dushyanth_04',
    video_title: 'Thiruppavai Pasuram 4: Aazhi Mazhai Kanna',
    category: 'asr',
    provider: 'sarvam:saaras:v4',
    units_consumed: 5040,
    unit_type: 'audio_sec',
    estimated_cost_micros: 430_000,
    actual_cost_micros: 428_000,
    is_preview: false,
    created_at: '2026-12-24T06:16:00Z',
  },
  {
    id: 'cl_2',
    video_id: 'vid_sample_dushyanth_04',
    video_title: 'Thiruppavai Pasuram 4: Aazhi Mazhai Kanna',
    category: 'llm',
    provider: 'gemini_byok',
    units_consumed: 31_400,
    unit_type: 'tokens',
    estimated_cost_micros: 28_000,
    actual_cost_micros: 26_000,
    is_preview: false,
    created_at: '2026-12-24T06:17:00Z',
  },
  {
    id: 'cl_3',
    video_id: 'vid_sample_sarvapriyananda_01',
    video_title: 'Who Am I? — Drg-Drsya-Viveka & Advaita Vedanta',
    category: 'asr',
    provider: 'sarvam:saaras:v4',
    units_consumed: 4320,
    unit_type: 'audio_sec',
    estimated_cost_micros: 370_000,
    actual_cost_micros: 368_000,
    is_preview: false,
    created_at: '2026-12-22T17:42:00Z',
  },
  {
    id: 'cl_4',
    video_id: 'vid_sample_sarvapriyananda_01',
    video_title: 'Who Am I? — Drg-Drsya-Viveka & Advaita Vedanta',
    category: 'voice_audio',
    provider: 'elevenlabs_vc_v2',
    units_consumed: 30,
    unit_type: 'audio_sec',
    estimated_cost_micros: 85_000,
    actual_cost_micros: 82_000,
    is_preview: true,
    created_at: '2026-12-22T17:50:00Z',
  },
];

export const SAMPLE_COST_SUMMARY: CostSummary = {
  month_spent_micros: 4_120_000, // $4.12 of $15.00
  monthly_budget_micros: 15_000_000,
  today_spent_micros: 454_000,
  daily_cap_micros: 3_000_000,
  by_category: {
    asr: 3_210_000,
    llm: 380_000,
    voice_audio: 530_000,
  },
};

export const SAMPLE_RENDER_JOBS: RenderJob[] = [
  {
    id: 'rj_sample_car_04',
    video_id: 'vid_sample_dushyanth_04',
    transcript_id: 'tr_sample_dushyanth_04',
    job_type: 'car_m4a',
    compute_target: 'local_daemon',
    params_json: { pause_floor_ms: 220, breath_pad_ms: 80, target_lufs: -16 },
    status: 'completed',
    progress_pct: 100,
    output_path: '/samples/dushyanth-04-paced.m4a',
    output_duration_sec: 54,
    output_bytes: 410_645,
    time_map_json: [
      [0, 0],
      [160, 160],
      [11680, 9760],
      [13536, 10610],
      [26784, 21648],
      [28512, 22450],
      [39776, 31815],
      [41664, 32678],
      [53408, 42473],
      [55040, 43237],
      [67232, 53341],
      [67552, 53600],
    ],
    in_rss_feed: true,
    created_at: '2026-12-24T06:21:00Z',
    completed_at: '2026-12-24T06:21:18Z',
  },
  {
    id: 'rj_sample_car_01',
    video_id: 'vid_sample_sarvapriyananda_01',
    transcript_id: 'tr_sample_sarvapriyananda_01',
    job_type: 'car_m4a',
    compute_target: 'local_daemon',
    params_json: { pause_floor_ms: 220, breath_pad_ms: 80, target_lufs: -16 },
    status: 'completed',
    progress_pct: 100,
    output_path: '/samples/sarvapriyananda-01-paced.m4a',
    output_duration_sec: 47,
    output_bytes: 352_375,
    time_map_json: [
      [0, 0],
      [13141, 10925],
      [14541, 11463],
      [27938, 22222],
      [29338, 22825],
      [38554, 30588],
      [39954, 31186],
      [48743, 38536],
      [50143, 39165],
      [58932, 46499],
      [58933, 46500],
    ],
    in_rss_feed: true,
    created_at: '2026-12-22T17:45:00Z',
    completed_at: '2026-12-22T17:45:16Z',
  },
];

export const SAMPLE_VOICE_PREVIEWS: Record<string, Record<string, string>> = {
  vid_sample_dushyanth_04: {
    american: '/samples/dushyanth-04-voice-american.mp3',
    british: '/samples/dushyanth-04-voice-british.mp3',
    default: '/samples/dushyanth-04-voice-american.mp3',
    sarvam_dub: '/samples/dushyanth-04-orig.m4a',
  },
  vid_sample_sarvapriyananda_01: {
    american: '/samples/sarvapriyananda-01-voice-american.mp3',
    british: '/samples/sarvapriyananda-01-voice-british.mp3',
    default: '/samples/sarvapriyananda-01-voice-american.mp3',
    sarvam_dub: '/samples/sarvapriyananda-01-orig.m4a',
  },
};

export const SAMPLE_DAEMON_STATUS: DaemonStatus = {
  online: true,
  hostname: 'macbook-m4-pro.tail4ce503.ts.net',
  tailscale_url: 'http://macbook-m4-pro.tail4ce503.ts.net:8742',
  last_heartbeat_at: '2026-12-26T11:28:55Z',
  capabilities: [
    'yt-dlp',
    'silero-vad',
    'h264_videotoolbox',
    'indicconformer',
    'ollama',
    'claude_cli',
    'apple_fm',
  ],
};

export const SAMPLE_PATS: PersonalAccessToken[] = [
  {
    id: 'pat_comet_mac',
    label: 'Comet Extension — MacBook M4 Pro',
    prefix: 'kural_pat_8f2a',
    scopes: ['read', 'ingest', 'pace'],
    last_used_at: '2026-12-26T10:42:00Z',
    created_at: '2026-12-20T09:15:00Z',
  },
];

export const DEFAULT_EFFECTIVE_CONFIG: EffectiveVideoConfig =
  EffectiveVideoConfigSchema.parse({
    channel_preset_id: 'preset_dushyanth_tamil',
    keyterm_pack_id: 'pack_vaishnava_pasurams',
    extra_keyterms: ['Advaita', 'Brahman', 'Thiruppavai', 'Pasuram'],
    asr_provider_chain: ['sarvam:saaras:v4', 'gemini-3.5-flash', 'indicconformer', 'captions'],
    asr_mode: 'codemix',
    enable_kikiwake_router: true,
    prompt_template_id: 'tpl_discourse_study',
    llm_provider_chain: ['gemini_byok', 'openai_siwc', 'claude_cli', 'ollama'],
    default_script_view: 'codemix',
    pacing: {
      base_speed: 1.2,
      pause_floor_ms: 250,
      breath_pad_ms: 80,
      silence_speed: 2.6,
      vad_threshold: 0.5,
      filler_trim_enabled: true,
      adaptive_curve_enabled: true,
      target_syllables_per_sec: 5.2,
      adaptive_min_speed: 0.95,
      adaptive_max_speed: 1.65,
      stretch_engine: 'sonic',
    },
    compute_budget: {
      compute_policy: 'auto',
      allow_supadata_fallback: true,
      max_auto_spend_usd: 1.0,
      require_confirm_above_usd: 0.5,
      daily_cap_usd: 3.0,
      monthly_budget_usd: 15.0,
    },
  });
