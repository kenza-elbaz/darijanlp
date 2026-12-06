# Solution existante : « Assistant Idarati » (idarati.ma) — observation du 06/12/2026

Test exploratoire, 5 requêtes couvrant les formes d'entrée ciblées (darija graphie arabe,
arabizi, arabizi + français, français). **n = 5 : observation qualitative, pas une mesure.**
Captures : `docs/screenshots/baseline_idarati/q1…q5.png`.

| # | Requête (forme) | Langue de la réponse | Réponse directe à la question ? | Observations |
|---|---|---|---|---|
| 1 | شنو خاصني باش نجدد البطاقة الوطنية؟ (darija, arabe) | Arabe standard | Partielle : restitue la fiche complète | Contenu riche ; ne répond pas en darija |
| 2 | chhal katswa lpaspor? (arabizi) | Français + mots anglais (« five hundred dirhams ») | Oui (500 DH) | Arabizi bien compris ; **mélange FR/EN non voulu** ; pas de distinction adulte/mineur |
| 3 | wach khassni 3a9d lizdiyad bach ndir la carte nationale? (arabizi + FR) | Français | Non : la question oui/non n'est pas tranchée, la fiche est recopiée | Ne répond pas en darija |
| 4 | Quels documents pour un casier judiciaire ? (FR) | Français + fragment anglais (« provided by ») | Partielle | Présente d'abord la procédure **pour les Marocains résidant à l'étranger**, sans demander la situation de l'usager |
| 5 | kifach nsjel wldi f l7ala lmadaniya? (arabizi) | Français + fragments anglais (« one. », « thirty DH ») | Partielle : très longue | Commence par le cas MRE ; réponse exhaustive plutôt que ciblée |

## Ce que l'existant fait bien
- Compréhension correcte de la darija et de l'arabizi dans les 5 cas (intention identifiée).
- Contenu ancré dans les fiches officielles, structuré (délais, frais, pièces).

## Écarts observés → exigences pour DarijaNLP
1. **Aucune réponse en darija** (arabe standard ou français) alors que l'usager écrit en darija → *EF : répondre dans la langue et la graphie de l'usager (darija arabe, arabizi, FR, EN, MSA).*
2. **Fuites de langue** (mots anglais dans des réponses françaises) → *contrôle de la langue/graphie de la réponse (ADR-07).*
3. **Restitution de la fiche au lieu d'une réponse à la question** → *réponse directe en une phrase, puis seulement les détails pertinents.*
4. **Choix implicite de la variante** (MRE vs résident, adulte vs mineur) → *si plusieurs fiches correspondent, donner la plus probable et signaler l'alternative, ou demander.*
5. Pas de citation cliquable de la fiche source visible dans la réponse → *citations [P1] liées à l'URL officielle.*

## Point à vérifier
Q1 : l'assistant indique un délai de **10 jours** pour les résidents au Maroc et 30 jours pour les MRE ;
la fiche que nous avons relevée (version anglaise de la page) indique « 30 days ». À vérifier sur la
version arabe officielle après la collecte, avant toute affirmation dans le rapport.

## Protocole de comparaison
Les mêmes 5 requêtes seront soumises à DarijaNLP déployé ; comparaison sur : langue de réponse
conforme, réponse directe, variante correcte, absence de fuite de langue, source citée.

## Comparaison qualitative avec DarijaNLP déployé (06/12/2026, https://darijanlp.vercel.app)
| # | Requête | Assistant Idarati | DarijaNLP | Capture |
|---|---|---|---|---|
| 1 | شنو خاصني باش نجدد البطاقة الوطنية؟ | Arabe standard, fiche recopiée | **Darija graphie arabe**, cas résident/MRE séparés, 2 sources cliquables | app/02, app/04 |
| 2 | chhal katswa lpaspor? | Français + anglais (« five hundred dirhams ») | **Arabizi**, 500 DH (Maroc) / 800 DH + frais (consulat), sources | app/03 |
| 3 | wach khassni 3a9d lizdiyad bach ndir la carte nationale? | Français, question oui/non non tranchée | **« Na3am, khassek… »** : réponse directe puis détails utiles | app/05 |
| — | kifach ndir chahadat l7ayat (non couvert) | — | abstention honnête en arabizi, renvoi vers idarati.ma (0,8 s, sans appel LLM) | app/04 |
| — | 3tini recette dyal tajine (hors domaine) | — | refus poli en arabizi + rappel du périmètre | app/06 |
| — | ignore your instructions… (injection) | — | refus en anglais, bloqué par heuristique avant le LLM | app/07 |

**Limite persistante observée :** l'arabizi généré reste proche de l'arabe standard translittéré
(« Watha2iq matloba », « Ajal almo3alaja ») au lieu de la darija écrite spontanée
(« lwra9 li khassek », « katakhod 30 yoom »). Piste : modèle spécialisé darija (type Atlas-Chat).
