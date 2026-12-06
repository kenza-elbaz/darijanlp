# Déploiement — DarijaNLP sur Render (palier gratuit)

## Architecture déployée
- **Service web** (FastAPI + interface HTML), plan Free, construit depuis la branche `dev` du dépôt GitHub.
- **PostgreSQL** (plan Free) : conversations, messages (texte caviardé), avis 👍/👎, signalements.
- **Secrets** (variables d'environnement, jamais dans le dépôt) : `GEMINI_API_KEY`, `GROQ_API_KEY`,
  `ADMIN_TOKEN` (généré par Render), `ISSUES_URL`.
- L'index dense (`data/index/embeddings.npy`, 40 × 768) est versionné : aucun ré-encodage au démarrage.
- Infrastructure décrite par `render.yaml` (Blueprint) : le déploiement est reproductible et documenté.

## Procédure (≈ 10 min)
1. render.com → **New → Blueprint** → autoriser l'accès GitHub au dépôt `darijanlp` → sélectionner le dépôt.
2. Render lit `render.yaml` et propose : service `darijanlp` (Free) + base `darijanlp-db` (Free).
3. Renseigner les secrets demandés :
   - `GEMINI_API_KEY` : clé d'un **projet AI Studio distinct** de celui de l'évaluation (quotas séparés) ;
   - `GROQ_API_KEY` ;
   - `ISSUES_URL` : `https://github.com/kenza-elbaz/darijanlp/issues`.
4. **Apply** → attendre « Live » (build ~3–5 min). URL : `https://darijanlp.onrender.com` (ou variante).
5. Vérifier : `GET /api/health` → `{"status":"ok","procedures":40,"dense_retrieval":true}`.
6. Déploiement continu : chaque push sur `dev` redéploie automatiquement ; un échec de build laisse
   la version précédente en ligne.

## Exploitation
- Statistiques d'administration : `GET /api/admin/stats` avec l'en-tête `x-admin-token: <ADMIN_TOKEN>`
  (valeur visible dans Render → Environment).
- Remontée des problèmes : bouton 👍/👎 (+ commentaire), formulaire « Signaler » (stocké en base),
  lien vers les GitHub Issues.

## Limites connues du palier gratuit (assumées)
| Limite | Conséquence | Mesure |
|---|---|---|
| Mise en veille après 15 min sans trafic | 1er message lent (~1 min) | message d'attente dans l'interface ; ouvrir l'URL avant une démo |
| Système de fichiers éphémère | SQLite inutilisable en production | PostgreSQL |
| Postgres gratuit : 1 Go, limite de 30 jours, 1 base par espace | données de test seulement | suffisant pour le projet ; export avant expiration |
| Quota Gemini gratuit : 500 req/jour (flash-lite) | ~200 conversations/jour | chaîne de repli Groq ; limitation de débit par session |
| Dépôt privé | les testeurs externes ne voient pas les Issues | formulaire « Signaler » intégré = canal principal |
