# Journal des décisions techniques (ADR) — DarijaNLP

Chaque décision : contexte → options comparées → critères → choix → preuves / statut.
Statut « À valider » = hypothèse à confirmer par l'évaluation (étape 6 du guide).

## ADR-01 — Besoin ciblé : assistant des démarches administratives marocaines
- **Contexte.** Le guide exige un besoin réel, un public et un contexte. Un « chatbot darija » générique n'est ni évaluable ni défendable.
- **Constat.** Les fiches officielles (portail idarati.ma, loi 55.19) sont rédigées en **arabe standard (MSA)** ; les versions FR/EN sont des traductions automatiques signalées comme non officielles par le portail lui-même. Les usagers, eux, s'expriment majoritairement en darija (graphie arabe ou arabizi), souvent mélangée au français.
- **Choix.** Assistant RAG qui répond dans la langue/graphie de l'usager à partir des fiches officielles, avec citation de la source.
- **Valeur.** Écart dialecte ↔ standard + écart de graphie + code-switching = problème NLP réel et mesurable.

## ADR-02 — Stratégie de génération : RAG plutôt que fine-tuning
| Critère | Prompting seul | Fine-tuning (LoRA) d'un modèle darija | **RAG + LLM généraliste** |
|---|---|---|---|
| Exactitude des faits (pièces, frais, délais) | ✗ hallucinations | ✗ connaissances figées | ✓ ancré dans la fiche |
| Mise à jour quand la fiche change | ✗ | ✗ ré-entraînement | ✓ ré-indexation |
| Coût / ressources (budget = 0 €) | ✓ | ✗ GPU | ✓ |
| Traçabilité (citer la source) | ✗ | ✗ | ✓ |
- **Choix.** RAG. Un modèle spécialisé darija (Atlas-Chat, GemMaroc) reste une **piste de comparaison** si un GPU gratuit (Kaggle) est disponible, pas l'ossature.

## ADR-03 — Fournisseurs LLM gratuits avec repli
- Principal : API Gemini (palier gratuit) — `gemini-3.8-flash` (génération), `gemini-3.5-flash-lite` (analyse de requête, moins coûteux), `gemini-embedding-001` (768 dim).
- Repli : Groq (palier gratuit, API compatible OpenAI) — `openai/gpt-oss-120b`.
- **Justification.** Paliers gratuits sans carte bancaire ; le repli transforme une erreur 429 (quota) en bascule transparente.
- **Limite documentée.** Les données envoyées au palier gratuit Gemini peuvent servir à améliorer les produits Google → avertissement dans l'interface + caviardage des données personnelles dans les journaux.
- Tous les identifiants de modèles sont configurables (variables d'environnement).

## ADR-04 — Identification langue/graphie par règles + lexiques
- **Problème.** Les identificateurs de langue généralistes n'ont pas d'étiquette darija ni arabizi.
- **Choix.** Classification par jeton : marqueurs darija (graphie arabe), heuristique chiffres-lettres + lexique (arabizi), lexiques FR/EN.
- **Politique de réponse.** Principe de la *langue matrice* du code-switching : si des marqueurs grammaticaux darija sont présents, la darija est la langue matrice même si les noms sont en français (« شحال كتاخد la carte nationale ? » → réponse en darija). Choix explicite de l'utilisateur prioritaire (sélecteur dans l'interface ou demande explicite).
- **Statut.** À valider : exactitude de la langue de réponse mesurée sur le jeu de test.

## ADR-05 — Compréhension de requête : réécriture par LLM vs règles
- Variante « rules » : translittération arabizi → arabe + expansion par glossaire multi-graphies (data/glossary.json).
- Variante « llm » : le LLM produit une question autonome (résolution des références à l'historique) + requêtes MSA et FR en termes administratifs officiels.
- **Statut.** À valider : ablation raw / rules / llm sur Recall@k par forme d'entrée (darija arabe, arabizi, FR, EN, mixte).

## ADR-06 — Recherche hybride BM25 + dense, fusion RRF
- BM25 : robuste sur les termes officiels exacts après réécriture MSA ; aucun service externe.
- Dense : paraphrases et similarité interlingue.
- Fusion RRF (k = 60) : pas de calibration d'échelles de scores.
- Une fiche = une unité de recherche (fiches courtes et autonomes).
- Dégradation : si l'API d'embeddings échoue → BM25 seul.
- **Statut : RÉVISÉ par la mesure (v0.4).** Sur le split test, dense seul (Hit@1 0,97 avec
  requêtes « rules ») > hybride RRF (0,89) > BM25 (0,63). Le BM25 dégrade la fusion sur ce corpus
  (termes génériques partagés par toutes les fiches). Décision : `dense` par défaut, BM25 en repli.

## ADR-07 — Contrôle qualité des réponses
1. Abstention si la confiance de recherche est faible (seuils calibrés sur un jeu de développement).
2. Citations obligatoires [P1]… vérifiées après génération (citations invalides/absentes signalées).
3. Vérification de la graphie de la réponse ; une régénération en cas d'écart.
4. Refus sans appel LLM des injections de prompt détectées par heuristiques multilingues.
5. Mode dégradé déterministe (fiche brute) si tous les LLM échouent.

## ADR-08 — Plateforme et déploiement
- FastAPI + interface HTML/JS sans framework (RTL natif via `dir="auto"`), SQLAlchemy (SQLite en local, PostgreSQL en production).
- Hébergement : **révisé le 06/12** — Render (choix initial) exige désormais une carte bancaire même
  pour le plan gratuit. Retenu : **Vercel Hobby** (FastAPI en fonction serverless) + **Neon Free**
  (PostgreSQL serverless, sans limite de durée, contrairement à la base gratuite Render limitée à 30 jours).
  Coût : adaptation au serverless (initialisation paresseuse, état hors processus). Voir docs/DEPLOYMENT.md.
- Écarté : Hugging Face Spaces — depuis mi-2026, de nombreux comptes gratuits signalent que l'exécution sur CPU Basic exige l'abonnement PRO, contrairement à la documentation : risque trop élevé pour un délai d'une semaine.
- Remontée des problèmes : bouton 👍/👎 avec commentaire, formulaire « Signaler » (stocké en base), lien GitHub Issues, statistiques d'administration protégées par jeton.
- CI : GitHub Actions exécute la suite de tests à chaque push.
