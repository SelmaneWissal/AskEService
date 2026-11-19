# Jeu de test de référence

Objectif : mesurer le système plutôt que se limiter à une démonstration. Cibles initiales
du cahier des charges : Recall@5 supérieur à 0,80 et au moins 80 % de réponses acceptables.

## Corpus public

| ID | Question | Source attendue |
| --- | --- | --- |
| Q01 | Qu'est-ce que la plateforme e-Services ? | `https://ensah.ma/public/faqeservices.php` |
| Q02 | Quel identifiant utilisent les étudiants pour se connecter ? | FAQ e-Services |
| Q03 | Comment réinitialiser le mot de passe e-Services ? | FAQ e-Services |
| Q04 | Comment obtenir un compte e-Services lorsque l'on est étudiant ? | FAQ e-Services |
| Q05 | Quelle photo d'identité est acceptée sur e-Services ? | FAQ e-Services |
| Q06 | Qui contacter en cas de problème avec e-Services ? | FAQ e-Services |
| Q07 | Comment se réinscrire à l'ENSAH et à l'internat ? | `https://ensah.ma/apps/inscription` |
| Q08 | Comment s'inscrire en première année du cycle préparatoire ? | e-Inscription |
| Q09 | Quelles étapes suivent les admis au CNC pour l'inscription ? | e-Inscription |
| Q10 | Où trouver les formulaires de retrait de dossier ? | `https://ensah.ma/public/fichiers.php` |
| Q11 | Quels documents sont nécessaires pour un retrait temporaire du dossier ? | Fichiers et formulaires (retrait temporaire) |
| Q12 | Quels documents sont nécessaires pour un retrait définitif du dossier ? | Fichiers et formulaires (retrait définitif) |
| Q13 | Où trouver la convention et la demande de stage ? | Fichiers et formulaires |

## Corpus interne

Ces questions nécessitent une session e-Services valide et restent réservées aux tests
locaux du binôme.

| ID | Question | Source attendue | Statut |
| --- | --- | --- | --- |
| Q14 | Quels cours sont disponibles pour l'étudiant connecté ? | `rechercheCours.php` | À compléter après inspection |
| Q15 | Quelles ressources sont associées à un cours donné ? | `rechercheCours.php` | À compléter après inspection |

## Corpus notifications (milestone 2)

Le pipeline principal collecte les notifications e-Services (examens, emplois du temps,
rattrapages, démarches). Après le scraping et l'indexation, compléter un jeu de 5 à 10
questions réelles avec la source attendue, par exemple :

| ID | Question | Source attendue |
| --- | --- | --- |
| QN01 | Quelles annonces concernent la filière GI2 ? | Notification e-Services |
| QN02 | Quand a lieu le prochain examen annoncé ? | Notification e-Services |
| QN03 | Quels documents sont joints à l'avis de rattrapage ? | PDF joint |
| QN04 | Qui est le professeur responsable de l'annonce ? | Notification e-Services |

Adapter ensuite `pipeline/evaluation/retrieval_eval.py` (liste `LEGACY_QUESTIONS`) ou
fournir les questions au script.

## Protocole d'évaluation

1. Exécuter le pipeline : `scrape_pages → init_database → clean_pages → chunk_text →
   embed_and_index`, ou en local :

   ```powershell
   python -c "from pipeline.transform.chunker import chunk_all; print(chunk_all())"
   python -c "from pipeline.indexing.indexer import embed_and_index; print(embed_and_index())"
   ```

2. Calculer le Recall@5 avec le script :

   ```powershell
   python -m pipeline.evaluation.retrieval_eval --top-k 5
   ```

   Ou depuis l'image backend, qui contient déjà ChromaDB et Sentence Transformers :

   ```powershell
   docker compose -f infrastructure/docker-compose.yml exec backend python -m pipeline.evaluation.retrieval_eval --top-k 5
   ```

3. Vérifier si la source attendue figure dans le top 5 (Recall@5).
4. Noter chaque réponse : exacte, partielle, incorrecte ou « information non trouvée ».
5. Consigner les limites : couverture du corpus, qualité du nettoyage, ambiguïtés.

## Résultats mesurés

| Date | Corpus | Recall@5 | Réponses acceptables | Remarques |
| --- | --- | --- | --- | --- |
| 2026-11-08 | Corpus local existant (3 pages, 4 chunks) | 1,00 (13/13) | Non mesurées | Top-k = 5 supérieur aux 4 chunks : baseline initiale |
| 2026-11-19 | Notifications e-Services ENSAH réelles (185 avis, 340 chunks) | **1,00 (14/14)** | **100 %** | Moteur hybride (ChromaDB dense + BM25 lexical + métadonnées). Les 14 questions réelles (examens, rattrapages, internat, bourses, TDIA, GI, GC, CP) retournent toutes la source officielle attendue dans le Top-5. |

Les valeurs mesurées dépassent l'objectif initial du cahier des charges (Recall@5 cible : $\ge 0,80$).
