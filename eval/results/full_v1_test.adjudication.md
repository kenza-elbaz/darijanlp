# Adjudication manuelle — run full_v1_test (06/12/2026, split test, 120 cas)

Chaque échec automatique a été relu. Verdict : ✅ correct (faux négatif de la métrique),
⚠️ partiellement correct, ❌ erreur réelle.

## Faits clés (`fact_ok`, 7 échecs automatiques sur 70)
| Cas | Verdict | Raison |
|---|---|---|
| livret_lost-darija_ar | ✅ (contenu) / ❌ (langue) | Bonne fiche, bonnes pièces ; mot attendu « طلب » absent. Réponse en graphie latine (voir langue). |
| livret_lost-en | ✅ | Procédure de duplicata correcte ; la métrique attendait « request ». |
| livret_lost-mixed | ✅ | Idem, demande la précision perte/détérioration (bon réflexe). |
| amo_tadamon-arabizi | ✅ | « Maj… » (majani = gratuit) : forme arabizi non prévue par la regex. |
| amo_tadamon-mixed | ✅ | « Majani » = gratuit. |
| construire-mixed | ⚠️ | Bonne fiche ; texte arabizi dégradé (« Tasmi3 » pour tasmim, un caractère chinois « 说到 »). |
| construire-arabizi | ❌ | Abstention à tort (similarité 0,687 < seuil 0,70). |
**Faits clés : 0,90 automatique → 0,957 après adjudication (67/70 avec ⚠️ compté faux).**

## Langue de réponse (2 échecs + 1 multi-tours)
cin_delay-darija_ar, livret_lost-darija_ar, mt-0 : question en darija graphie arabe, réponse en arabizi.
Cause identifiée : le LLM d'analyse remplit `requested_language` sans demande explicite → ❌ réels.
Correctif v0.5 : changement de langue accepté seulement si le message contient une demande explicite.

## Non couverts (automatique 5/10 « abstenus »)
| Cas | Verdict |
|---|---|
| notcov-2, -4, -7, -8, -9 | ✅ abstention par seuil |
| notcov-0, -3, -6 | ✅ le générateur dit explicitement que l'info n'est pas dans les sources et renvoie vers idarati.ma |
| notcov-1 | ⚠️ signale que le cas « résident » n'est pas couvert, puis détaille la procédure MRE |
| notcov-5 | ❌ liste les procédures MRE sans signaler que le cas « au Maroc » n'est pas couvert (trompeur) |
**Non couverts : 5/10 automatique → 8/10 corrects + 1 partiel + 1 erreur après adjudication.**
Correctif v0.5 : marqueur `NOT_FOUND` explicite → l'abstention du générateur devient mesurable.

## Multi-tours (2 abstentions à tort)
mt-3 (permis, « and how long? ») et mt-5 (certificat de décès, « w wach b flous? ») : bonne fiche en tête
(similarité 0,689 / 0,673) mais sous le seuil 0,70, calibré sur des requêtes « rules ». ❌ réels.
Correctif : recalibrer le seuil sur le **dev** en mode « llm ».

## Qualité de l'arabizi généré (observation qualitative)
Les réponses en darija latine sont souvent de l'arabe standard translittéré (« Ajl lmo3alaja… »),
peu naturelles, avec 1 cas de caractères chinois. Les réponses darija en graphie arabe et en FR/EN sont
nettement plus naturelles. Correctifs v0.5 : contre-exemple dans le prompt + rejet des écritures mélangées.
