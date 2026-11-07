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
| Q11 | Quels documents sont nécessaires pour un retrait temporaire du dossier ? | `https://ensah.ma/files/Retrait_temporaire_dossier.pdf` |
| Q12 | Quels documents sont nécessaires pour un retrait définitif du dossier ? | `https://ensah.ma/files/Retrait_definitif_dossier.pdf` |
| Q13 | Où trouver la convention et la demande de stage ? | Fichiers et formulaires |

## Corpus interne

Ces questions nécessitent une session e-Services valide et restent réservées aux tests
locaux du binôme.

| ID | Question | Source attendue | Statut |
| --- | --- | --- | --- |
| Q14 | Quels cours sont disponibles pour l'étudiant connecté ? | `rechercheCours.php` | À compléter après inspection |
| Q15 | Quelles ressources sont associées à un cours donné ? | `rechercheCours.php` | À compléter après inspection |

## Protocole d'évaluation

1. Exécuter le pipeline sur les pages publiques et, avec accord, sur la page interne.
2. Poser chaque question à l'API et relever les sources renvoyées.
3. Vérifier si la page attendue figure dans le top 5 (Recall@5).
4. Noter chaque réponse : exacte, partielle, incorrecte ou « information non trouvée ».
5. Consigner les limites : couverture du corpus, qualité du nettoyage, ambiguïtés.
