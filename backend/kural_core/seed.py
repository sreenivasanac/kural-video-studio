"""Idempotent seeding of built-in presets, keyterm packs, templates, and optional sample talks."""

from __future__ import annotations

import shutil
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_core.contracts import SYSTEM_DEFAULTS, BatchQueueDefaults
from kural_core.models import (
    ChannelPreset,
    DeviceModulePref,
    GlobalSettings,
    KeytermPack,
    PromptTemplate,
    Summary,
    Transcript,
    TranscriptSegment,
    Video,
)

# 40 real Advaita Vedanta terms for Sarvam saaras:v4 keyterm boosting & LLM prompts
ADVAITA_VEDANTA_TERMS: list[dict[str, object]] = [
    {"term": "Advaita", "script_hint": "sa-IN", "aliases": ["Advaita Vedanta"]},
    {"term": "Brahman", "script_hint": "sa-IN", "aliases": ["Parabrahman"]},
    {"term": "Atman", "script_hint": "sa-IN", "aliases": ["Atma"]},
    {"term": "Maya", "script_hint": "sa-IN", "aliases": ["Maaya"]},
    {"term": "Upanishad", "script_hint": "sa-IN", "aliases": ["Upanishads"]},
    {"term": "Mandukya", "script_hint": "sa-IN", "aliases": ["Mandukya Karika"]},
    {"term": "Drig Drishya Viveka", "script_hint": "sa-IN", "aliases": ["Drg Drsya Viveka"]},
    {"term": "Vivekachudamani", "script_hint": "sa-IN", "aliases": ["Viveka Chudamani"]},
    {"term": "Shankaracharya", "script_hint": "sa-IN", "aliases": ["Adi Shankara"]},
    {"term": "Turiya", "script_hint": "sa-IN", "aliases": ["Chaturtha"]},
    {"term": "Satchidananda", "script_hint": "sa-IN", "aliases": ["Sat Chit Ananda"]},
    {"term": "Adhyasa", "script_hint": "sa-IN", "aliases": ["Superimposition"]},
    {"term": "Avastha Traya", "script_hint": "sa-IN", "aliases": ["Three States"]},
    {"term": "Panchakosha", "script_hint": "sa-IN", "aliases": ["Five Sheaths"]},
    {"term": "Mahavakya", "script_hint": "sa-IN", "aliases": ["Mahavakyas"]},
    {"term": "Tat Tvam Asi", "script_hint": "sa-IN", "aliases": ["Tattvamasi"]},
    {"term": "Aham Brahmasmi", "script_hint": "sa-IN", "aliases": []},
    {"term": "Neti Neti", "script_hint": "sa-IN", "aliases": []},
    {"term": "Jivanmukta", "script_hint": "sa-IN", "aliases": ["Jivanmukti"]},
    {"term": "Moksha", "script_hint": "sa-IN", "aliases": ["Mukti"]},
    {"term": "Samsara", "script_hint": "sa-IN", "aliases": []},
    {"term": "Avidya", "script_hint": "sa-IN", "aliases": ["Ajnana"]},
    {"term": "Antahkarana", "script_hint": "sa-IN", "aliases": ["Antakarana"]},
    {"term": "Sakshi", "script_hint": "sa-IN", "aliases": ["Sakshi Chaitanya"]},
    {"term": "Chidabhasa", "script_hint": "sa-IN", "aliases": ["Reflected Consciousness"]},
    {"term": "Bimba Pratibimba", "script_hint": "sa-IN", "aliases": ["Pratibimbavada"]},
    {"term": "Pratibhasika", "script_hint": "sa-IN", "aliases": []},
    {"term": "Vyavaharika", "script_hint": "sa-IN", "aliases": []},
    {"term": "Paramarthika", "script_hint": "sa-IN", "aliases": []},
    {"term": "Shravana", "script_hint": "sa-IN", "aliases": ["Sravana"]},
    {"term": "Manana", "script_hint": "sa-IN", "aliases": []},
    {"term": "Nididhyasana", "script_hint": "sa-IN", "aliases": []},
    {"term": "Sadhana Chatushtaya", "script_hint": "sa-IN", "aliases": ["Fourfold Qualification"]},
    {"term": "Viveka", "script_hint": "sa-IN", "aliases": []},
    {"term": "Vairagya", "script_hint": "sa-IN", "aliases": []},
    {"term": "Mumukshutva", "script_hint": "sa-IN", "aliases": []},
    {"term": "Prarabdha", "script_hint": "sa-IN", "aliases": ["Prarabdha Karma"]},
    {"term": "Sanchita", "script_hint": "sa-IN", "aliases": ["Sanchita Karma"]},
    {"term": "Agami", "script_hint": "sa-IN", "aliases": ["Agami Karma"]},
    {"term": "Bhagavad Gita", "script_hint": "sa-IN", "aliases": ["Gita Bhashya"]},
]

# 40 real Vaishnava & Tamil Pasuram terms (Thiruppavai, Alvars, Ramanujacharya, Tamil/Sanskrit)
VAISHNAVA_TAMIL_TERMS: list[dict[str, object]] = [
    {"term": "Thiruppavai", "script_hint": "ta-IN", "aliases": ["Tiruppavai"]},
    {"term": "Andal", "script_hint": "ta-IN", "aliases": ["Kodhai", "Goda Devi"]},
    {"term": "Pasuram", "script_hint": "ta-IN", "aliases": ["Paasuram", "Pasurams"]},
    {"term": "Nalayira Divya Prabandham", "script_hint": "ta-IN", "aliases": ["Divya Prabandham"]},
    {"term": "Alvar", "script_hint": "ta-IN", "aliases": ["Azhwar", "Alwars"]},
    {"term": "Ramanujacharya", "script_hint": "sa-IN", "aliases": ["Emperumanar", "Udayavar"]},
    {"term": "Vishishtadvaita", "script_hint": "sa-IN", "aliases": ["Visishtadvaita"]},
    {"term": "Narayana", "script_hint": "sa-IN", "aliases": ["Sriman Narayana"]},
    {"term": "Ranganatha", "script_hint": "ta-IN", "aliases": ["Namperumal", "Arangan"]},
    {"term": "Srirangam", "script_hint": "ta-IN", "aliases": ["Thiruvarangam"]},
    {"term": "Margazhi", "script_hint": "ta-IN", "aliases": ["Maargazhi"]},
    {"term": "Periyalvar", "script_hint": "ta-IN", "aliases": ["Vishnuchitta"]},
    {"term": "Nammalvar", "script_hint": "ta-IN", "aliases": ["Satakopa"]},
    {"term": "Tiruvaymoli", "script_hint": "ta-IN", "aliases": ["Thiruvaimozhi"]},
    {"term": "Kambaramayanam", "script_hint": "ta-IN", "aliases": ["Kamba Ramayanam"]},
    {"term": "Ramayana", "script_hint": "sa-IN", "aliases": ["Valmiki Ramayana"]},
    {"term": "Mahabharata", "script_hint": "sa-IN", "aliases": ["Vyasa Mahabharata"]},
    {"term": "Srimad Bhagavatam", "script_hint": "sa-IN", "aliases": ["Bhagavata Purana"]},
    {"term": "Sharanagati", "script_hint": "sa-IN", "aliases": ["Saranagathi"]},
    {"term": "Prapatti", "script_hint": "sa-IN", "aliases": []},
    {"term": "Acharya", "script_hint": "sa-IN", "aliases": ["Aacharyan"]},
    {"term": "Ubhaya Vedanta", "script_hint": "sa-IN", "aliases": []},
    {"term": "Kainkaryam", "script_hint": "ta-IN", "aliases": ["Kainkarya"]},
    {"term": "Divya Desam", "script_hint": "ta-IN", "aliases": ["Divya Desams"]},
    {"term": "Vaikuntham", "script_hint": "sa-IN", "aliases": ["Paramapadam"]},
    {"term": "Thirumangai Alvar", "script_hint": "ta-IN", "aliases": ["Kaliyan"]},
    {"term": "Kulashekhara Alvar", "script_hint": "ta-IN", "aliases": ["Perumal Thirumozhi"]},
    {"term": "Thiruppallandu", "script_hint": "ta-IN", "aliases": ["Pallandu"]},
    {"term": "Nachiyar Thirumozhi", "script_hint": "ta-IN", "aliases": ["Naachiyar Thirumozhi"]},
    {"term": "Srivilliputhur", "script_hint": "ta-IN", "aliases": ["Villiputhur"]},
    {"term": "Thirumalai", "script_hint": "ta-IN", "aliases": ["Tirumala", "Venkatam"]},
    {"term": "Venkateswara", "script_hint": "sa-IN", "aliases": ["Srinivasa"]},
    {"term": "Achyuta", "script_hint": "sa-IN", "aliases": []},
    {"term": "Govinda", "script_hint": "sa-IN", "aliases": ["Kovinda"]},
    {"term": "Madhava", "script_hint": "sa-IN", "aliases": []},
    {"term": "Keshava", "script_hint": "sa-IN", "aliases": ["Kesava"]},
    {"term": "Gopika", "script_hint": "sa-IN", "aliases": ["Aayarpadi"]},
    {"term": "Pavai Nonbu", "script_hint": "ta-IN", "aliases": ["Nonbu", "Vratam"]},
    {"term": "Swami Desikan", "script_hint": "ta-IN", "aliases": ["Vedanta Desika"]},
    {"term": "Upanyasam", "script_hint": "ta-IN", "aliases": ["Upanyasams"]},
]


async def seed_builtin_data(session: AsyncSession) -> None:
    """Idempotently seed built-in keyterm packs, templates, presets, device prefs, and settings."""
    # 1. Keyterm Packs
    packs = [
        KeytermPack(
            id="ktp_advaita_vedanta",
            name="Advaita Vedanta",
            language_tags_json=["sa-IN", "en-IN", "hi-IN"],
            terms_json=ADVAITA_VEDANTA_TERMS,
            description="Core Sanskrit & Advaita Vedanta glossary for Upanishad and Gita discourses.",
        ),
        KeytermPack(
            id="ktp_vaishnava_tamil",
            name="Vaishnava & Tamil Pasurams",
            language_tags_json=["ta-IN", "sa-IN", "en-IN"],
            terms_json=VAISHNAVA_TAMIL_TERMS,
            description="Thiruppavai, Nalayira Divya Prabandham, Alvar & Vishishtadvaita terminology.",
        ),
    ]
    for pack in packs:
        existing = await session.get(KeytermPack, pack.id)
        if existing is None:
            by_name = await session.scalar(select(KeytermPack).where(KeytermPack.name == pack.name))
            if by_name is None:
                session.add(pack)

    # 2. Prompt Templates
    templates = [
        PromptTemplate(
            id="tpl_discourse_study",
            name="Discourse Study Notes",
            kind="summary",
            system_prompt=(
                "You are a scholarly study-notes assistant for spiritual, literary, and philosophical "
                "discourses. Preserve exact Sanskrit, Tamil, and Hindi terms accurately, include "
                "clickable [HH:MM:SS] chapter anchors, key verses/quotes, and a concise glossary."
            ),
            user_prompt_template=(
                "Title: {{title}}\nDuration: {{duration}}\nKeyterms: {{keyterms}}\n\n"
                "Create structured Discourse Study Notes with:\n"
                "1. Core Thesis\n2. Timestamped Chapters ([HH:MM:SS])\n3. Key Verses & Quotes\n"
                "4. Sanskrit/Tamil/Indic Glossary\n\nTranscript:\n{{transcript}}"
            ),
            output_schema_json={
                "sections": ["core_thesis", "chapters", "quotes", "glossary"],
            },
            is_default=True,
        ),
        PromptTemplate(
            id="tpl_executive_brief",
            name="Executive Brief",
            kind="summary",
            system_prompt=(
                "You produce crisp, high-signal executive briefs from technical talks and interviews. "
                "Prioritize concrete claims, numbers, trade-offs, and timestamped chapters."
            ),
            user_prompt_template=(
                "Title: {{title}}\nDuration: {{duration}}\nKeyterms: {{keyterms}}\n\n"
                "Provide:\n1. TL;DR (3 bullets)\n2. Timestamped Chapters\n3. Actionable Takeaways\n\n"
                "Transcript:\n{{transcript}}"
            ),
            output_schema_json={"sections": ["tldr", "chapters", "takeaways"]},
            is_default=False,
        ),
        PromptTemplate(
            id="tpl_quote_verse",
            name="Quote & Verse Extractor",
            kind="summary",
            system_prompt=(
                "Extract notable quotes, Sanskrit shlokas, Tamil pasurams, and aphorisms verbatim with "
                "timestamps, brief context, and accurate transliteration."
            ),
            user_prompt_template=(
                "Title: {{title}}\nKeyterms: {{keyterms}}\n\n"
                "Extract every significant quote or verse with [HH:MM:SS] timestamp, original text, "
                "and concise meaning.\n\nTranscript:\n{{transcript}}"
            ),
            output_schema_json={"sections": ["verses", "quotes"]},
            is_default=False,
        ),
    ]
    for tpl in templates:
        existing = await session.get(PromptTemplate, tpl.id)
        if existing is None:
            by_name = await session.scalar(select(PromptTemplate).where(PromptTemplate.name == tpl.name))
            if by_name is None:
                session.add(tpl)

    await session.flush()

    # 3. Channel Presets
    presets = [
        ChannelPreset(
            id="pre_vedanta_sarvapriyananda",
            name="Vedanta / Swami Sarvapriyananda",
            match_rules_json={
                "channel_ids": ["UCZOKv+0833840_vedantany"],
                "channel_handles": ["@VedantaNY", "@VedantaSocietyofNewYork"],
                "title_regex": r"(?i)(sarvapriyananda|vedanta|upanishad|drig drishya|mandukya)",
            },
            asr_provider_chain_json=["sarvam:saaras:v4", "gemini-3.5-flash", "captions", "indicconformer"],
            keyterm_pack_id="ktp_advaita_vedanta",
            prompt_template_id="tpl_discourse_study",
            pacing_preset_json={
                "base_speed": 1.25,
                "pause_floor_ms": 240,
                "breath_pad_ms": 90,
                "silence_speed": 2.5,
                "filler_trim_enabled": False,
                "adaptive_curve_enabled": True,
                "stretch_engine": "signalsmith",
            },
            auto_car_export=True,
            priority=10,
            is_builtin=True,
        ),
        ChannelPreset(
            id="pre_tamil_dushyanth",
            name="Tamil / Dushyanth Sridhar",
            match_rules_json={
                "channel_ids": ["UC_dushyanthsridhar"],
                "channel_handles": ["@DushyanthSridhar", "@DesikaDaya"],
                "title_regex": r"(?i)(dushyanth|thiruppavai|pasuram|ramayanam|upanyasam)",
            },
            asr_provider_chain_json=["sarvam:saaras:v4", "gemini-3.5-flash", "indicconformer", "captions"],
            keyterm_pack_id="ktp_vaishnava_tamil",
            prompt_template_id="tpl_discourse_study",
            pacing_preset_json={
                "base_speed": 1.20,
                "pause_floor_ms": 220,
                "breath_pad_ms": 80,
                "silence_speed": 2.6,
                "filler_trim_enabled": False,
                "adaptive_curve_enabled": True,
                "stretch_engine": "signalsmith",
            },
            auto_car_export=True,
            priority=20,
            is_builtin=True,
        ),
        ChannelPreset(
            id="pre_english_tech",
            name="English Tech Talks",
            match_rules_json={
                "channel_ids": [],
                "channel_handles": [],
                "title_regex": r"(?i)(systems|distributed|architecture|keynote|llm|rust|python|engineering)",
            },
            asr_provider_chain_json=["captions", "gemini-3.5-flash"],
            keyterm_pack_id=None,
            prompt_template_id="tpl_executive_brief",
            pacing_preset_json={
                "base_speed": 1.35,
                "pause_floor_ms": 180,
                "breath_pad_ms": 60,
                "silence_speed": 3.0,
                "filler_trim_enabled": False,
                "adaptive_curve_enabled": True,
                "stretch_engine": "sonic",
            },
            auto_car_export=False,
            priority=30,
            is_builtin=True,
        ),
    ]
    for preset in presets:
        existing = await session.get(ChannelPreset, preset.id)
        if existing is None:
            by_name = await session.scalar(select(ChannelPreset).where(ChannelPreset.name == preset.name))
            if by_name is None:
                session.add(preset)

    # 4. Default Device Module Prefs
    device_prefs = [
        DeviceModulePref(
            id="dmp_extension_desktop",
            device_profile="extension_desktop",
            enabled_modules_json={
                "read": True,
                "live_pace": True,
                "render_pace": False,
                "car_audio": False,
                "voice_accent": False,
                "voice_lipsync": False,
                "batch_queue": False,
            },
            default_tab="read",
            compact_density=True,
        ),
        DeviceModulePref(
            id="dmp_web_desktop",
            device_profile="web_desktop",
            enabled_modules_json={
                "read": True,
                "live_pace": True,
                "render_pace": True,
                "car_audio": True,
                "voice_accent": True,
                "voice_lipsync": False,
                "batch_queue": True,
            },
            default_tab="read",
            compact_density=False,
        ),
        DeviceModulePref(
            id="dmp_pwa_mobile",
            device_profile="pwa_mobile",
            enabled_modules_json={
                "read": True,
                "live_pace": True,
                "render_pace": True,
                "car_audio": True,
                "voice_accent": False,
                "voice_lipsync": False,
                "batch_queue": True,
            },
            default_tab="read",
            compact_density=True,
        ),
    ]
    for pref in device_prefs:
        existing = await session.scalar(
            select(DeviceModulePref).where(DeviceModulePref.device_profile == pref.device_profile)
        )
        if existing is None:
            session.add(pref)

    # 5. Default Global Settings
    if await session.get(GlobalSettings, "default") is None:
        default_payload = SYSTEM_DEFAULTS.model_dump()
        default_payload["batch_queue"] = BatchQueueDefaults().model_dump()
        session.add(GlobalSettings(id="default", settings_json=default_payload))

    await session.commit()


def _resolve_sample_audio_source(filename: str) -> Path | None:
    repo_root = Path(__file__).resolve().parents[2]
    for candidate in (
        repo_root / "apps" / "web" / "dist" / "samples" / filename,
        repo_root / "apps" / "web" / "public" / "samples" / filename,
    ):
        if candidate.is_file():
            return candidate
    return None


async def seed_sample_talks(session: AsyncSession, media_dir: Path | None = None) -> list[Video]:
    """Idempotently seed synthetic sample talks for local demo/exploration.

    All entries are explicitly tagged as synthetic sample data.
    """
    await seed_builtin_data(session)

    seeded_videos: list[Video] = []

    sample_specs = [
        {
            "id": "vid_demo_sarvapriyananda",
            "sample_audio": "sarvapriyananda-01-orig.m4a",
            "source_platform": "youtube",
            "source_id": "demoSarva01",
            "source_url": "https://www.youtube.com/watch?v=demoSarva01",
            "title": "[Synthetic Demo] Drig Drishya Viveka — Witness Consciousness (Swami Sarvapriyananda style)",
            "channel_id": "UCZOKv+0833840_vedantany",
            "channel_name": "Vedanta Society (Synthetic Sample)",
            "duration_sec": 360,
            "detected_langs_json": [
                {"lang": "en-IN", "ratio": 0.78},
                {"lang": "sa-IN", "ratio": 0.22},
            ],
            "matched_preset_id": "pre_vedanta_sarvapriyananda",
            "transcript_id": "trn_demo_sarvapriyananda",
            "keyterm_pack_id": "ktp_advaita_vedanta",
            "segments": [
                {
                    "seq": 0,
                    "start_ms": 0,
                    "end_ms": 6200,
                    "speaker": "Speaker 1",
                    "text_codemix": "Welcome to our study of Drig Drishya Viveka, the inquiry into the Seer and the Seen in Advaita Vedanta.",
                    "text_native": "अद्वैत वेदान्त में दृग्दृश्यविवेक के अध्ययन में आपका स्वागत है।",
                    "text_translit": "Welcome to our study of Drig Drishya Viveka, the inquiry into the Seer and the Seen in Advaita Vedanta.",
                    "text_english": "Welcome to our study of Drig Drishya Viveka, the inquiry into the Seer and the Seen in Advaita Vedanta.",
                    "words_json": [
                        {"w": "Welcome", "s": 0, "e": 550, "c": 0.99},
                        {"w": "to", "s": 560, "e": 740, "c": 0.99},
                        {"w": "Drig", "s": 1600, "e": 2100, "c": 0.96},
                        {"w": "Drishya", "s": 2120, "e": 2700, "c": 0.95},
                        {"w": "Viveka", "s": 2720, "e": 3400, "c": 0.97},
                        {"w": "Advaita", "s": 4900, "e": 5550, "c": 0.98},
                        {"w": "Vedanta", "s": 5560, "e": 6200, "c": 0.98},
                    ],
                },
                {
                    "seq": 1,
                    "start_ms": 8400,
                    "end_ms": 15600,
                    "speaker": "Speaker 1",
                    "text_codemix": "The eye observes external forms, the Antahkarana observes the eye, and Sakshi Chaitanya is the unchanging Atman.",
                    "text_native": "आँख बाहरी रूपों को देखती है, अन्तःकरण आँख को देखता है, और साक्षी चैतन्य अपरिवर्तनीय आत्मन् है।",
                    "text_translit": "The eye observes external forms, the Antahkarana observes the eye, and Sakshi Chaitanya is the unchanging Atman.",
                    "text_english": "The eye observes external forms, the inner instrument observes the eye, and Witness Consciousness is the unchanging Self.",
                    "words_json": [
                        {"w": "Antahkarana", "s": 10200, "e": 11200, "c": 0.94},
                        {"w": "Sakshi", "s": 12400, "e": 13100, "c": 0.97},
                        {"w": "Chaitanya", "s": 13120, "e": 14100, "c": 0.96},
                        {"w": "Atman", "s": 14900, "e": 15600, "c": 0.99},
                    ],
                },
                {
                    "seq": 2,
                    "start_ms": 18200,
                    "end_ms": 25800,
                    "speaker": "Speaker 1",
                    "text_codemix": "Through Shravana, Manana, and Nididhyasana, Adhyasa dissolves and one recognizes Tat Tvam Asi directly.",
                    "text_native": "श्रवण, मनन और निदिध्यासन से अध्यास मिट जाता है और तत् त्वम् असि का साक्षात्कार होता है।",
                    "text_translit": "Through Shravana, Manana, and Nididhyasana, Adhyasa dissolves and one recognizes Tat Tvam Asi directly.",
                    "text_english": "Through listening, reflection, and deep contemplation, superimposition dissolves and one recognizes That Thou Art directly.",
                    "words_json": [
                        {"w": "Shravana", "s": 18900, "e": 19700, "c": 0.96},
                        {"w": "Manana", "s": 19800, "e": 20500, "c": 0.97},
                        {"w": "Nididhyasana", "s": 20800, "e": 22100, "c": 0.95},
                        {"w": "Adhyasa", "s": 22300, "e": 23100, "c": 0.95},
                        {"w": "Tat", "s": 24400, "e": 24750, "c": 0.98},
                        {"w": "Tvam", "s": 24760, "e": 25150, "c": 0.98},
                        {"w": "Asi", "s": 25160, "e": 25600, "c": 0.98},
                    ],
                },
            ],
            "summary_md": (
                "## Core Thesis\n"
                "Synthetic sample notes illustrating **Drig Drishya Viveka**: separating the changing seen "
                "(*Drishya*) from unchanging Witness Consciousness (*Sakshi* / *Atman*).\n\n"
                "## Chapters\n"
                "- **[00:00:00]** Introduction to Drig Drishya Viveka\n"
                "- **[00:00:08]** Eye, Antahkarana, and Sakshi Chaitanya\n"
                "- **[00:00:18]** Shravana, Manana, Nididhyasana and Tat Tvam Asi\n"
            ),
            "structured_json": {
                "synthetic_demo": True,
                "points": [
                    {
                        "start_ms": 0,
                        "text": "Drig Drishya Viveka distinguishes the changing objects (Drishya) from the unchanging Seer (Drig) in Advaita Vedanta.",
                    },
                    {
                        "start_ms": 8400,
                        "text": "The eye observes external forms, the Antahkarana observes the eye, and Sakshi Chaitanya witnesses the mind itself.",
                    },
                    {
                        "start_ms": 18200,
                        "text": "Through Shravana, Manana, and Nididhyasana, superimposition (Adhyasa) dissolves in Tat Tvam Asi.",
                    },
                ],
                "chapters": [
                    {
                        "title": "Introduction to Drig Drishya Viveka",
                        "start_ms": 0,
                        "end_ms": 8400,
                        "duration_label": "0:08",
                        "takeaways": ["Frame the inquiry between Seer and Seen."],
                    },
                    {
                        "title": "Eye, Antahkarana, and Sakshi Chaitanya",
                        "start_ms": 8400,
                        "end_ms": 18200,
                        "duration_label": "0:10",
                        "takeaways": ["Each inner faculty becomes the seen to the witness above it."],
                    },
                    {
                        "title": "Shravana, Manana, and Nididhyasana",
                        "start_ms": 18200,
                        "end_ms": 25800,
                        "duration_label": "0:08",
                        "takeaways": ["Dissolve Adhyasa and recognize Tat Tvam Asi directly."],
                    },
                ],
                "quotes": [
                    {
                        "start_ms": 18200,
                        "text": "Tat Tvam Asi — That Thou Art.",
                    }
                ],
                "glossary": [
                    {
                        "term": "Sakshi Chaitanya",
                        "script_hint": "sa-IN",
                        "meaning": "Unchanging witness consciousness observing thoughts and perceptions.",
                    },
                    {
                        "term": "Antahkarana",
                        "script_hint": "sa-IN",
                        "meaning": "The internal instrument encompassing mind, intellect, memory, and ego.",
                    },
                    {
                        "term": "Adhyasa",
                        "script_hint": "sa-IN",
                        "meaning": "Superimposition of attributes of the seen onto the witness self.",
                    },
                ],
            },
        },
        {
            "id": "vid_demo_dushyanth",
            "sample_audio": "dushyanth-04-orig.m4a",
            "source_platform": "youtube",
            "source_id": "demoDushy01",
            "source_url": "https://www.youtube.com/watch?v=demoDushy01",
            "title": "[Synthetic Demo] Thiruppavai Pasuram 1 — Margazhi Thingal (Dushyanth Sridhar style)",
            "channel_id": "UC_dushyanthsridhar",
            "channel_name": "Dushyanth Sridhar (Synthetic Sample)",
            "duration_sec": 420,
            "detected_langs_json": [
                {"lang": "ta-IN", "ratio": 0.50},
                {"lang": "en-IN", "ratio": 0.35},
                {"lang": "sa-IN", "ratio": 0.15},
            ],
            "matched_preset_id": "pre_tamil_dushyanth",
            "transcript_id": "trn_demo_dushyanth",
            "keyterm_pack_id": "ktp_vaishnava_tamil",
            "segments": [
                {
                    "seq": 0,
                    "start_ms": 0,
                    "end_ms": 6800,
                    "speaker": "Speaker 1",
                    "text_codemix": "Margazhi thingal madhi niraindha nannalal — Andal begins Thiruppavai inviting everyone in Srivilliputhur to Pavai Nonbu.",
                    "text_native": "மார்கழித் திங்கள் மதி நிறைந்த நன்னாளால் — ஆண்டாள் திருப்பாவையை ஸ்ரீவில்லிபுத்தூரில் பாவை நோன்புடன் தொடங்குகிறார்.",
                    "text_translit": "Margazhi thingal madhi niraindha nannalal — Andal begins Thiruppavai inviting everyone in Srivilliputhur to Pavai Nonbu.",
                    "text_english": "On this auspicious full-moon day of Margazhi, Andal begins Thiruppavai inviting everyone in Srivilliputhur to observe the Pavai vow.",
                    "words_json": [
                        {"w": "Margazhi", "s": 0, "e": 850, "c": 0.97},
                        {"w": "Andal", "s": 2800, "e": 3400, "c": 0.98},
                        {"w": "Thiruppavai", "s": 3900, "e": 4800, "c": 0.97},
                        {"w": "Srivilliputhur", "s": 5200, "e": 6100, "c": 0.95},
                    ],
                },
                {
                    "seq": 1,
                    "start_ms": 9100,
                    "end_ms": 16500,
                    "speaker": "Speaker 1",
                    "text_codemix": "Ramanujacharya loved this Pasuram so deeply that Ubhaya Vedanta treats Thiruppavai as the essence of Sharanagati to Narayana.",
                    "text_native": "இராமானுஜாச்சாரியார் இந்தப் பாசுரத்தை மிக நேசித்தார்; உபய வேதாந்தம் திருப்பாவையை நாராயணனிடம் சரணாகதியின் சாரமாகப் போற்றுகிறது.",
                    "text_translit": "Ramanujacharya loved this Pasuram so deeply that Ubhaya Vedanta treats Thiruppavai as the essence of Sharanagati to Narayana.",
                    "text_english": "Ramanujacharya cherished this hymn so deeply that dual Vedanta treats Thiruppavai as the essence of surrender to Narayana.",
                    "words_json": [
                        {"w": "Ramanujacharya", "s": 9100, "e": 10300, "c": 0.96},
                        {"w": "Pasuram", "s": 10900, "e": 11650, "c": 0.98},
                        {"w": "Ubhaya", "s": 12400, "e": 12950, "c": 0.95},
                        {"w": "Sharanagati", "s": 14600, "e": 15600, "c": 0.97},
                        {"w": "Narayana", "s": 15800, "e": 16500, "c": 0.99},
                    ],
                },
            ],
            "summary_md": (
                "## Core Thesis\n"
                "Synthetic sample notes on **Thiruppavai Pasuram 1**, connecting Andal's Margazhi call "
                "with **Ramanujacharya** and **Sharanagati** in Ubhaya Vedanta.\n\n"
                "## Chapters\n"
                "- **[00:00:00]** Margazhi Thingal & Andal's Pavai Nonbu\n"
                "- **[00:00:09]** Ramanujacharya, Ubhaya Vedanta & Sharanagati\n"
            ),
            "structured_json": {
                "synthetic_demo": True,
                "points": [
                    {
                        "start_ms": 0,
                        "text": "Andal opens Thiruppavai on the auspicious full-moon day of Margazhi, inviting Srivilliputhur to observe Pavai Nonbu.",
                    },
                    {
                        "start_ms": 9100,
                        "text": "Ramanujacharya cherished this Pasuram so deeply that Ubhaya Vedanta regards Thiruppavai as the essence of Sharanagati to Narayana.",
                    },
                ],
                "chapters": [
                    {
                        "title": "Margazhi Thingal & Andal's Pavai Nonbu",
                        "start_ms": 0,
                        "end_ms": 9100,
                        "duration_label": "0:09",
                        "takeaways": ["Auspicious opening verse of Thiruppavai in Srivilliputhur."],
                    },
                    {
                        "title": "Ramanujacharya, Ubhaya Vedanta & Sharanagati",
                        "start_ms": 9100,
                        "end_ms": 16500,
                        "duration_label": "0:07",
                        "takeaways": ["Connects Tamil Pasuram devotion with Vishishtadvaita surrender."],
                    },
                ],
                "quotes": [
                    {
                        "start_ms": 0,
                        "text": "Margazhi thingal madhi niraindha nannalal.",
                    }
                ],
                "glossary": [
                    {
                        "term": "Thiruppavai",
                        "script_hint": "ta-IN",
                        "meaning": "Thirty Tamil hymns composed by Andal for the Margazhi Pavai vow.",
                    },
                    {
                        "term": "Pasuram",
                        "script_hint": "ta-IN",
                        "meaning": "Devotional Tamil verse from the Nalayira Divya Prabandham.",
                    },
                    {
                        "term": "Sharanagati",
                        "script_hint": "sa-IN",
                        "meaning": "Complete surrender to Sriman Narayana in Vishishtadvaita.",
                    },
                ],
            },
        },
    ]

    for spec in sample_specs:
        sample_audio_name = spec.get("sample_audio")
        cached_local_path: str | None = None
        if media_dir is not None and isinstance(sample_audio_name, str):
            src_audio = _resolve_sample_audio_source(sample_audio_name)
            if src_audio is not None:
                audio_dir = media_dir / "audio"
                audio_dir.mkdir(parents=True, exist_ok=True)
                dest_audio = audio_dir / f"{spec['id']}.m4a"
                if not dest_audio.is_file():
                    shutil.copy2(src_audio, dest_audio)
                cached_local_path = str(dest_audio)

        video = await session.get(Video, spec["id"])
        if video is None:
            mc: dict[str, object] = {"synthetic_demo": True, "cache_host": "server"}
            if cached_local_path:
                mc["local_path"] = cached_local_path
                mc["byte_size"] = Path(cached_local_path).stat().st_size
            video = Video(
                id=spec["id"],
                source_platform=spec["source_platform"],
                source_id=spec["source_id"],
                source_url=spec["source_url"],
                title=spec["title"],
                channel_id=spec["channel_id"],
                channel_name=spec["channel_name"],
                duration_sec=spec["duration_sec"],
                detected_langs_json=spec["detected_langs_json"],
                media_cache_json=mc,
                matched_preset_id=spec["matched_preset_id"],
                overrides_json={},
                status="ready",
            )
            session.add(video)
            await session.flush()

            transcript = Transcript(
                id=spec["transcript_id"],
                video_id=video.id,
                provider="sarvam:saaras:v4",
                mode="codemix",
                language_code="ta-IN" if "dushyanth" in video.id else "en-IN",
                keyterm_pack_id=spec["keyterm_pack_id"],
                timestamp_granularity="word",
                diarized=True,
                is_active=True,
                cost_usd_micros=0,
                metadata_json={"synthetic_demo": True},
            )
            session.add(transcript)
            await session.flush()

            for seg in spec["segments"]:
                session.add(
                    TranscriptSegment(
                        transcript_id=transcript.id,
                        seq=seg["seq"],
                        start_ms=seg["start_ms"],
                        end_ms=seg["end_ms"],
                        speaker=seg["speaker"],
                        text_codemix=seg["text_codemix"],
                        text_native=seg["text_native"],
                        text_translit=seg["text_translit"],
                        text_english=seg["text_english"],
                        words_json=seg["words_json"],
                        avg_confidence=0.97,
                    )
                )

            session.add(
                Summary(
                    video_id=video.id,
                    transcript_id=transcript.id,
                    prompt_template_id="tpl_discourse_study",
                    llm_provider="gemini_byok",
                    llm_model="gemini-3.5-flash",
                    content_md=spec["summary_md"],
                    structured_json=spec.get("structured_json", {"synthetic_demo": True}),
                    input_tokens=420,
                    output_tokens=180,
                    cost_usd_micros=0,
                    latency_ms=120,
                )
            )
        elif cached_local_path:
            existing_mc = dict(video.media_cache_json or {})
            if not existing_mc.get("local_path") or not Path(str(existing_mc["local_path"])).is_file():
                existing_mc["local_path"] = cached_local_path
                existing_mc["byte_size"] = Path(cached_local_path).stat().st_size
                video.media_cache_json = existing_mc
        seeded_videos.append(video)

    await session.commit()
    return seeded_videos
