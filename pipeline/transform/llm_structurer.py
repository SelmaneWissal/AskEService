"""
Module de structuration par LLM avec Batching pour AskEService.
Nettoie les annonces, les regroupe par lots (10 à 20 annonces) et les soumet
au LLM pour extraire avec précision : filière, catégorie, professeur, date d'événement et résumé.
Intègre un fallback heuristique déterministe en cas d'absence de clé API ou de quota dépassé.
"""

import json
import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

# Liste des filières ENSAH connues pour le fallback et la validation
KNOWN_FIELDS = [
    "CP1",
    "CP2",
    "AP1",
    "AP2",
    "GI1",
    "GI2",
    "GI3",
    "GEER1",
    "GEER2",
    "GEER3",
    "GC1",
    "GC2",
    "GC3",
    "TDIA1",
    "TDIA2",
    "TDIA3",
    "Génie Informatique",
    "Génie Civil",
    "Génie Énergétique",
    "Transformation Digitale",
]


def heuristic_extract_notice(raw_item: dict[str, Any]) -> dict[str, Any]:
    """
    Fallback déterministe basé sur l'analyse de motifs textuels (Regex / Mots-clés).
    Garantit que le pipeline fonctionne même sans clé API LLM ou en cas de quota dépassé.
    """
    title = str(raw_item.get("title") or "")
    body = str(raw_item.get("body_text") or "")
    combined = f"{title} {body}".strip()

    # 1. Détection de la catégorie
    category = "Information générale"
    c_lower = combined.lower()
    if "report" in c_lower:
        category = "Report d'évaluation"
    elif "examen" in c_lower or "contrôle" in c_lower or "ds" in c_lower:
        category = "Examen / Contrôle"
    elif "emploi" in c_lower or "planning" in c_lower:
        category = "Emploi du temps"
    elif "rattrapage" in c_lower:
        category = "Rattrapage"
    elif "note" in c_lower or "affichage" in c_lower:
        category = "Affichage des notes"
    elif "réinscription" in c_lower or "bourse" in c_lower or "stage" in c_lower:
        category = "Démarche administrative"

    # 2. Détection de la filière
    target_field = "Tous"
    for field in KNOWN_FIELDS:
        if re.search(rf"\b{re.escape(field)}\b", combined, re.IGNORECASE):
            target_field = field.upper()
            break

    # 3. Détection du professeur
    professor = str(raw_item.get("author") or raw_item.get("sender") or "")
    prof_match = re.search(
        r"(?:Pr\.|Professeur|par\s*:)\s*([A-Z\s'-]{3,30})", combined, re.IGNORECASE
    )
    if prof_match:
        professor = prof_match.group(1).strip()

    # 4. Détection de date d'événement (ex: jeudi 03 décembre 2026)
    event_date = ""
    date_match = re.search(
        r"(?:aura lieu le|le)\s*([a-zA-ZÀ-ÿ]+\s+\d{1,2}\s+[a-zA-ZÀ-ÿ]+\s+\d{4})",
        combined,
        re.IGNORECASE,
    )
    if date_match:
        event_date = date_match.group(1).strip()

    # 5. Résumé court
    summary = title
    if len(body) > 30 and body != title:
        summary = f"{title} — {body[:150]}..."

    pdf_attachment = (
        raw_item.get("attached_pdfs", [None])[0] if raw_item.get("attached_pdfs") else None
    )
    pdf_filename = pdf_attachment.get("filename") if pdf_attachment else None
    id_news = str(raw_item.get("id_news") or abs(hash(title)) % 100000)

    return {
        "id_news": id_news,
        "title": title,
        "category": category,
        "target_field": target_field,
        "module_or_subject": "",
        "professor": professor,
        "publication_date": raw_item.get("date") or "",
        "event_date": event_date,
        "deadline": "",
        "summary": summary,
        "extra_info": {},
        "has_pdf": bool(pdf_filename),
        "pdf_filename": pdf_filename,
        "pdf_minio_key": f"pdfs/{pdf_filename}" if pdf_filename else None,
        "html_minio_key": f"html/news_{id_news}.html",
    }


def format_batch_prompt(batch: list[dict[str, Any]]) -> str:
    """Construit un prompt clair et numéroté pour soumettre plusieurs avis en un seul appel LLM."""
    items_text = []
    for idx, item in enumerate(batch, 1):
        items_text.append(
            f"--- AVIS #{idx} (id_news: {item.get('id_news')}) ---\n"
            f"Titre : {item.get('title')}\n"
            f"Auteur/Expéditeur : {item.get('author') or item.get('sender')}\n"
            f"Date publication : {item.get('date')}\n"
            f"Texte annonce : {item.get('body_text')}\n"
        )

    prompt = (
        "Tu es un assistant expert pour l'école d'ingénieurs ENSAH (École Nationale des Sciences Appliquées d'Al-Hoceima).\n"
        "Pour chaque avis ci-dessous, extrait les métadonnées de manière ultra-précise au format JSON strict.\n"
        "Renvoie une liste JSON d'objets, avec pour chaque avis exactement ces attributs pertinents :\n"
        "- id_news: chaîne (l'identifiant fourni)\n"
        "- category: parmi ['Examen / Contrôle', 'Report d'évaluation', 'Emploi du temps', 'Rattrapage', 'Affichage des notes', 'Démarche administrative', 'Bourse / Stage / PFE', 'Information générale']\n"
        "- target_field: filière ciblée (ex: 'GEER1', 'GI2', 'TDIA3', 'CP1', 'GM1', 'GC1', ou 'Tous' si générale)\n"
        "- module_or_subject: nom exact du module, de la matière ou de l'élément concerné (ex: 'Diagnostic Energétique', 'Mécanique des fluides', sinon vide '')\n"
        "- professor: nom de l'enseignant ou du responsable émetteur mentionné dans le texte (sinon vide '')\n"
        "- event_date: date précise de l'événement (examen, contrôle, séance, réunion) sous format YYYY-MM-DD ou texte si mentionnée (sinon vide '')\n"
        "- deadline: date limite de dépôt, candidature ou démarche si mentionnée (sinon vide '')\n"
        "- summary: résumé synthétique clair et direct en 1 à 2 phrases pour l'étudiant\n"
        '- extra_info: objet JSON libre {} contenant toute information supplémentaire utile détectée (ex: {"salle": "11", "heure": "15h00-17h00", "groupes": "G1 et G2", "lien": "..."})\n\n'
        "Voici les avis à analyser :\n"
        + "\n".join(items_text)
        + "\n\nRéponds UNIQUEMENT avec la liste JSON valide sans markdown additionnel :"
    )
    return prompt


def structure_notices_batch(
    batch: list[dict[str, Any]],
    gemini_api_key: str | None = None,
) -> list[dict[str, Any]]:
    """
    Structure un lot de 10 à 20 annonces en faisant appel au LLM (avec fallback heuristique).
    """
    if not batch:
        return []

    api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")

    if api_key and api_key.strip() and len(api_key.strip()) > 10:
        try:
            from google import genai

            client = genai.Client(api_key=api_key.strip())
            prompt = format_batch_prompt(batch)
            logger.info("Envoi d'un lot de %d annonces au LLM Gemini...", len(batch))

            response = client.models.generate_content(
                model="gemini-3.5-flash",
                contents=prompt,
            )

            response_text = response.text.strip()
            # Nettoyage d'éventuels blocs ```json ... ```
            if response_text.startswith("```"):
                response_text = re.sub(r"^```(?:json)?", "", response_text)
                response_text = re.sub(r"```$", "", response_text).strip()

            parsed_list = json.loads(response_text)
            if isinstance(parsed_list, list):
                # Ré-attacher les clés MinIO et PDF
                results = []
                by_id = {str(item.get("id_news")): item for item in batch}
                for structured in parsed_list:
                    id_news = str(structured.get("id_news"))
                    raw = by_id.get(id_news, {})
                    if not raw and id_news.startswith("notif_"):
                        # Recherche souple par id si format préfixé
                        raw = next(
                            (v for k, v in by_id.items() if k in id_news or id_news in k), {}
                        )

                    if not raw and id_news.startswith("notif_"):
                        # Recherche souple par id si format préfixé
                        raw = next(
                            (v for k, v in by_id.items() if k in id_news or id_news in k), {}
                        )

                    pdf_att = (
                        raw.get("attached_pdfs", [None])[0] if raw.get("attached_pdfs") else None
                    )
                    pdf_filename = pdf_att.get("filename") if pdf_att else None

                    # Préservation systématique du titre réel
                    structured["title"] = raw.get("title") or structured.get("title") or ""
                    structured["id_news"] = id_news
                    structured["has_pdf"] = bool(pdf_filename)
                    structured["pdf_filename"] = pdf_filename
                    structured["pdf_minio_key"] = f"pdfs/{pdf_filename}" if pdf_filename else None
                    structured["html_minio_key"] = f"html/news_{id_news}.html"
                    if "publication_date" not in structured or not structured["publication_date"]:
                        structured["publication_date"] = raw.get("date", "")
                    if "module_or_subject" not in structured:
                        structured["module_or_subject"] = ""
                    if "deadline" not in structured:
                        structured["deadline"] = ""
                    if "extra_info" not in structured or not isinstance(
                        structured.get("extra_info"), dict
                    ):
                        structured["extra_info"] = {}
                    results.append(structured)

                logger.info("Lot de %d annonces structuré avec succès par le LLM.", len(results))
                return results

        except Exception as exc:
            logger.warning(
                "Échec de la structuration LLM (bascule sur fallback heuristique) : %s", exc
            )

    # Fallback heuristique déterministe
    logger.info("Application de la structuration heuristique pour %d avis...", len(batch))
    return [heuristic_extract_notice(item) for item in batch]
