"""Names and terms sent to Sarvam so it spells them right. A channel's own terms go first."""

from __future__ import annotations

MAX_TERMS, MAX_TERM_CHARS = 50, 64  # Sarvam's limits

BUILT_IN = {
    "sa": """
        Advaita, Brahman, Atman, Maya, Upanishad, Mandukya, Drig Drishya Viveka, Vivekachudamani,
        Shankaracharya, Turiya, Satchidananda, Adhyasa, Avastha Traya, Panchakosha, Mahavakya, Tat
        Tvam Asi, Aham Brahmasmi, Neti Neti, Jivanmukta, Moksha, Samsara, Avidya, Antahkarana,
        Sakshi, Chidabhasa, Bimba Pratibimba, Pratibhasika, Vyavaharika, Paramarthika, Shravana,
        Manana, Nididhyasana, Sadhana Chatushtaya, Viveka, Vairagya, Mumukshutva, Prarabdha,
        Sanchita, Agami, Bhagavad Gita
    """,
    "ta": """
        Thiruppavai, Andal, Pasuram, Nalayira Divya Prabandham, Alvar, Ramanujacharya,
        Vishishtadvaita, Narayana, Ranganatha, Srirangam, Margazhi, Periyalvar, Nammalvar,
        Tiruvaymoli, Kambaramayanam, Ramayana, Mahabharata, Srimad Bhagavatam, Sharanagati,
        Prapatti, Acharya, Ubhaya Vedanta, Kainkaryam, Divya Desam, Vaikuntham, Thirumangai Alvar,
        Kulashekhara Alvar, Thiruppallandu, Nachiyar Thirumozhi, Srivilliputhur, Thirumalai,
        Venkateswara, Achyuta, Govinda, Madhava, Keshava, Gopika, Pavai Nonbu, Swami Desikan,
        Upanyasam
    """,
}


def keyterms(native_lang: str | None, channel_terms: list[str]) -> list[str]:
    built_in = " ".join(BUILT_IN.get(native_lang or "", "").split()).split(", ")
    terms = [t.strip()[:MAX_TERM_CHARS] for t in [*channel_terms, *built_in]]
    return [t for t in dict.fromkeys(terms) if t][:MAX_TERMS]
