# Déploiement — DarijaNLP sur Vercel (Hobby) + Neon Postgres (Free)

## Pourquoi pas Render ? (décision révisée, voir ADR-08)
Render exigeait une carte bancaire, y compris pour le plan gratuit (Blueprint puis création manuelle),
le 06/12/2026. Contrainte du projet : budget nul, aucune carte. Vercel Hobby et Neon Free sont
gratuits sans carte.

## Architecture déployée
- **Vercel (Hobby)** : l'application FastAPI s'exécute en **fonction serverless** Python. Le preset
  FastAPI détecte automatiquement l'instance `app` dans `app/main.py` ; `vercel.json` fixe seulement
  la durée maximale (60 s). Une première version réécrivait toutes les routes vers `/api/index` :
  Vercel transmet alors le chemin réécrit et toutes les routes répondaient 404 (corrigé).
  Déploiement continu depuis la branche `dev` du dépôt GitHub (chaque push redéploie).
- **Neon (Free)** : PostgreSQL serverless (conversations, messages caviardés, avis, signalements).
  Mise en veille après 5 min d'inactivité, réveil en quelques centaines de ms.
- **Secrets** (variables d'environnement Vercel) : `GEMINI_API_KEY` (projet AI Studio distinct de
  l'évaluation), `GROQ_API_KEY`, `DATABASE_URL` (Neon), `ADMIN_TOKEN`, `ISSUES_URL`.
- L'index dense (`data/index/embeddings.npy`, 40 × 768) est versionné et embarqué dans la fonction.

## Adaptations du code au serverless
1. Initialisation **paresseuse et idempotente** (`init_state`) : la plateforme ne garantit pas
   l'exécution du hook ASGI « lifespan » → initialisation au premier appel (middleware).
2. URL de base de données normalisée vers le pilote psycopg 3 (`postgresql+psycopg://`).
3. Petit pool de connexions + `pool_pre_ping` (instances éphémères, base qui se met en veille).
4. Le limiteur de débit en mémoire est **par instance** : protection approximative, acceptable
   pour une démonstration (une solution multi-instance exigerait Redis).

## Procédure
### A. Base Neon (≈ 3 min)
1. https://console.neon.tech/signup (connexion GitHub ou Google) → créer un projet `darijanlp`,
   région **AWS Europe Central (Frankfurt)**.
2. Dashboard → **Connect** → copier la chaîne de connexion (`postgresql://…?sslmode=require`).
### B. Vercel (≈ 5 min)
1. https://vercel.com/signup → **Continue with GitHub** (plan Hobby).
2. **Add New → Project** → importer `kenza-elbaz/darijanlp` (autoriser l'accès au dépôt).
3. Framework : laisser la détection (ou *Other*). Ne rien changer aux commandes.
4. **Environment Variables** : `DATABASE_URL`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `ADMIN_TOKEN`
   (mot de passe long inventé), `ISSUES_URL` = `https://github.com/kenza-elbaz/darijanlp/issues`.
5. **Deploy**. Vérifier `https://<projet>.vercel.app/api/health` →
   `{"status":"ok","procedures":40,"dense_retrieval":true}`.

## Exploitation
- Statistiques : `GET /api/admin/stats` avec l'en-tête `x-admin-token: <ADMIN_TOKEN>`.
- Journaux : Vercel → projet → **Logs**. Retour arrière : Vercel → Deployments → *Promote* une version.

## Limites connues (assumées)
| Limite | Conséquence | Mesure |
|---|---|---|
| Démarrage à froid des fonctions + réveil Neon | 1er message plus lent | message d'attente dans l'interface |
| Limiteur de débit par instance | limitation approximative | suffisant pour la démo ; Redis en production |
| Quota Gemini gratuit (500 req/jour, flash-lite) | ~200 conversations/jour | chaîne de repli Groq ; projet AI Studio dédié |
| Plan Hobby = usage personnel non commercial | adapté à un projet académique | passage en Pro pour un usage réel |
| Dépôt privé | les testeurs ne voient pas les Issues | formulaire « Signaler » intégré = canal principal |
