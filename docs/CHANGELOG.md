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
