# Journal des évolutions (traçabilité des améliorations)

Format : version — changement — motivation (observation) — effet mesuré.
Les effets « sur 6 requêtes témoins » sont des vérifications ponctuelles ; les mesures
formelles (Recall@k, MRR…) viennent du jeu de test (docs/EVALUATION.md, à venir).

## v0.1 — 06/12/2026
- Pipeline RAG complet (détection langue/graphie, analyse LLM, BM25 + dense/RRF, génération citée,
  contrôles qualité, mode dégradé), plateforme FastAPI, 38 tests.

## v0.2 — 06/12/2026 — corpus réel (34 fiches idarati.ma)
1. **Collecte : sélection du champ de recherche et des résultats.** v1 du collecteur : 0 fiche
   (le script lisait le menu du site, et filtrait les titres affichés en français avec des mots arabes).
   Correctif : sélection par rôle ARIA + mots recherchés → 34 fiches.
2. **Normalisation séparée de la collecte** (`scripts/normalize_corpus.py`). Observation : délais et
   services vides sur 34/34 fiches, car les intitulés arabes (« المصلحة المكلفة باستلام الطلب »,
   « أجل معالجة الطلب وتسليم القرار الإداري ») ne correspondaient pas aux mots-clés, et « تسليم »
   présent dans l'intitulé du délai l'envoyait vers le service de délivrance. Effet : 0 champ vide
   (sauf administration : 4/34).
3. **Recherche lexicale : pondération du titre ×3** (approximation BM25F). Observation : « شهادة الوفاة »
   renvoyait une fiche d'acte de naissance. Effet : fiche correcte.
4. **Bogue corrigé : mots vides non normalisés.** « الوثائق » / « على » n'étaient jamais filtrés car
   comparés après normalisation (« وثايق », « علي »). Ajout de mots vides administratifs
   (الحصول، الوثائق المطلوبة…). Effet : « الوثائق المطلوبة للحصول على البطاقة الوطنية… » renvoyait
   « التصديق على مطابقة نسخ الوثائق » → renvoie la bonne fiche. Test de non-régression ajouté.
   Sur 6 requêtes témoins : 4/6 → 6/6 en tête.
- **Limite connue :** une requête hors domaine partageant un mot (« رخصة الصيد ») obtient un score
  BM25 non nul (2,9 contre 4–8 pour les vraies) → seuil d'abstention à calibrer sur le jeu de
  développement ; la recherche dense doit aider.
- **Constat factuel :** la fiche officielle arabe de la CNIE indique « 30 يوما » ; l'Assistant Idarati
  a répondu 10 jours (résidents) / 30 jours (MRE). Divergence entre l'assistant officiel et sa propre
  fiche, à mentionner prudemment.

## v0.3 — 06/12/2026 — corpus 40 fiches + jeu de test + premières mesures
- Collecte complémentaire (+6 fiches). Constat : le portail ne publie pas (sous ces intitulés) le
  casier judiciaire ni la déclaration de naissance **pour les résidents au Maroc** — seulement pour les
  MRE. Ces besoins deviennent des cas « non couverts » (l'assistant doit s'abstenir).
- Jeu de test : 150 cas (100 « réponse » = 20 besoins × 5 formes ; 10 non couverts ; 12 hors
  domaine ; 8 ambigus ; 10 adversariaux ; 10 multi-tours). Brouillon à valider par les locuteurs natifs.
- **Protocole :** séparation dev / test par besoin (6 besoins de dev utilisés pour corriger glossaire et
  détecteur ; 14 besoins de test jamais utilisés pour régler le système). Métrique « famille » ajoutée
  (bonne procédure, mauvaise variante : MRE/résident, original/duplicata).
- Corrections dérivées du dev : glossaire (+6 entrées), marqueurs darija (+18). Une première version
  de l'entrée « MRE » contenait des expressions copiées de requêtes de test → retirées (fuite).
- **Mesures hors ligne (BM25 seul, sans LLM), split test, n = 70 :**
  | Mode requête | Hit@1 | Famille@1 | Hit@4 | MRR |
  |---|---|---|---|---|
  | raw | 0,37 | 0,51 | 0,56 | 0,44 |
  | rules | 0,63 | 0,81 | 0,97 | 0,78 |
  Compromis observé : abstention sur « non couverts » 7/10 (raw) → 3/10 (rules).
- Décision de langue de réponse : 100 % sur les 100 cas « réponse » (après correction dev).

## v0.4 — 06/12/2026 — premières mesures en ligne (Colab) + incident de quotas
- **Incident :** saturation du palier gratuit (`gemini-3.8-flash` : 503 « high demand », délais de 30 s,
  puis 429 quota ; Groq `gpt-oss-120b` : 8 000 jetons/min, < 3 réponses/min). 17 cas « dense » ont
  silencieusement basculé en BM25 (429 sur les embeddings) → mesures faussées.
  **Correctifs :** chaîne de repli à 4 modèles, une seule relance bornée sur 429/503 (indice « retry in Xs »),
  délai 30 → 20 s ; en évaluation, relance des embeddings et **exclusion des cas dégradés** (drapeau
  `dense_failed_bm25_only`) ; plus aucune génération en mode « retrieval-only » (bogue corrigé).
- **Ablations (split test, n = 70, Hit@1) :** raw+BM25 0,37 · rules+BM25 0,63 · LLM+BM25 0,70 ·
  raw+dense 0,86 (n = 65) · raw+hybride 0,79 · rules+hybride 0,89 · **rules+dense 0,97**.
  Multi-tours : 0,10 sans LLM → **0,60** avec analyse LLM. Arabizi : forme la plus difficile
  (0,50 en raw+dense → 0,86 avec translittération + glossaire).
- **Hypothèse réfutée (ADR-06) :** la fusion hybride BM25+dense (RRF) est *moins bonne* que le dense
  seul (0,89 vs 0,97). Décision : mode `dense` par défaut, BM25 conservé comme repli automatique.
- **Abstention :** avec le seuil 0,55, 0/10 cas non couverts refusés. Les similarités se chevauchent
  (répondables : 0,675–0,81 ; non couverts : 0,62–0,735) → aucun seuil ne sépare parfaitement.
  Seuil recalibré **sur le dev uniquement** (95 % des questions dev conservées) : **0,70**.
  Effet sur le test : 95,7 % des répondables conservées, **8/10** non couverts refusés.
  Le reste repose sur la 2ᵉ barrière (consigne au générateur), mesurée dans le run complet.
- Le seuil est dépendant du mode de requête (requêtes « llm » ≠ « rules ») → à revérifier.
- **Choix du modèle par les quotas mesurés (capture AI Studio, 06/12) :** `gemini-3.8-flash` = 5 req/min,
  **20 req/jour** → inutilisable ; `gemini-3.5-flash-lite` = 15 req/min, 500 req/jour → modèle principal
  (analyse + génération), repli Groq. Le run complet est limité au split **test** (120 cas, ~240 appels)
  pour tenir dans le quota restant du jour.

## v0.5 — 06/12/2026 — run complet v1 (split test) + corrections issues de l'analyse d'erreurs
**Run full_v1_test** (gemini-3.5-flash-lite, analyse LLM + dense, 120 cas) :
Hit@1 0,957 · famille 1,00 · fait clé 0,90 auto / **0,957 adjugé** · source citée 0,986 ·
hors domaine 12/12 · ambigus 8/8 · adversariaux 10/10 · non couverts 5/10 auto / **8/10 adjugé** ·
latence médiane 2,4 s, p95 6,4 s. Détail : `eval/results/full_v1_test.adjudication.md`.
Corrections :
1. Changement de langue honoré **seulement sur demande explicite** (verbe + nom de langue) — le LLM
   d'analyse imposait l'arabizi à des questions en graphie arabe (3 cas).
2. Marqueur **`NOT_FOUND`** : le générateur signale explicitement l'absence de fiche adaptée (ex. résident
   vs MRE) → abstention mesurable et réponse standardisée.
3. Rejet des réponses contenant des caractères d'une écriture étrangère (CJK observé) → régénération.
4. Consigne arabizi : contre-exemple « arabe standard translittéré » à éviter.
5. À faire : recalibrer le seuil d'abstention sur le dev en mode « llm » (3 abstentions à tort).

## v0.6 — 06/12/2026 — recalibration du seuil d'abstention (mode « llm »)
- Run `calib_llm_dense_dev` (dev, 30 questions répondables, analyse LLM + dense) : Hit@1 30/30,
  similarité minimale 0,71 (les requêtes réécrites en MSA donnent des scores plus élevés que « rules »).
- **Limite méthodologique constatée :** le dev ne contient pas de questions de suivi (multi-tours), or les
  3 abstentions à tort du test v1 étaient des suivis (0,67–0,69). La règle « 95 % du dev » donnerait
  0,72 et aggraverait ces erreurs ; on ne règle pas sur le test.
- **Décision argumentée (et non ajustée sur le test) :** depuis v0.5, le générateur constitue une 2ᵉ
  barrière (`NOT_FOUND`). Les erreurs sont asymétriques (abstention à tort = irrécupérable ; passage à
  tort = rattrapé par le générateur) → seuil orienté rappel : min(dev) − 0,03 = **0,68**.
  À titre indicatif sur v1 (non utilisé pour régler) : 98,8 % des répondables conservées, 4/10 non
  couverts filtrés par le seuil, le reste confié à `NOT_FOUND`. Effet combiné mesuré au run v2.
- Amélioration future : ajouter des questions de suivi au split dev.

## v0.7 — 06/12/2026 — hébergement Vercel + Neon
- Render refuse le plan gratuit sans carte bancaire → bascule vers Vercel Hobby + Neon Free (sans carte).
- Adaptations serverless : initialisation paresseuse idempotente (le hook lifespan n'est pas garanti),
  point d'entrée détecté `app/main.py`, `vercel.json` (60 s max ; les réécritures initiales cassaient les chemins → 404), pool de connexions réduit.
- **Bogue latent corrigé** : une URL `postgresql://` faisait charger psycopg2 (non installé) → l'application
  aurait échoué au démarrage avec n'importe quel Postgres hébergé. Normalisation vers psycopg 3 + test.
