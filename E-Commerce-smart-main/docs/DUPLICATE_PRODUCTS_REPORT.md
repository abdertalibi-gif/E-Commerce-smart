# Rapport des doublons historiques — NON MODIFIÉS

Lecture seule effectuée sur Neon : **224 produits**, **201 `source_url` distinctes**, **23 lignes surnuméraires**. Aucune suppression, aucune fusion, aucune mise à jour de ces lignes n'a été effectuée.

Cause : l'UPSERT historique identifiait un produit uniquement par `model_ref`. La génération du `model_ref` a changé entre le 8 et le 13 décembre 2026, créant une seconde ligne pour la **même URL source**.

## Doublons Books to Scrape — 20 paires

`AUTH-<slug>INDEXHTML` (créés le 2026-12-08) ↔ `AUTH-BK-<id>` (créés le 2026-12-13 17:02–17:03) :

| ids | URL (catalogue) |
|---|---|
| 112 / 240 | a-light-in-the-attic_1000 |
| 113 / 241 | tipping-the-velvet_999 |
| 114 / 242 | soumission_998 |
| 115 / 243 | sharp-objects_997 |
| 116 / 244 | sapiens-a-brief-history-of-humankind_996 |
| 117 / 245 | the-requiem-red_995 |
| 118 / 246 | the-dirty-little-secrets-of-getting-your-dream-job_994 |
| 119 / 247 | the-coming-woman-..._993 |
| 120 / 248 | the-boys-in-the-boat-..._992 |
| 121 / 249 | the-black-maria_991 |
| 122 / 250 | starving-hearts-..._990 |
| 123 / 251 | shakespeares-sonnets_989 |
| 124 / 252 | set-me-free_988 |
| 125 / 253 | scott-pilgrims-precious-little-life-..._987 |
| 126 / 254 | rip-it-up-and-start-again_986 |
| 127 / 255 | our-band-could-be-your-life-..._985 |
| 128 / 256 | olio_984 |
| 129 / 257 | mesaerion-..._983 |
| 130 / 258 | libertarianism-for-beginners_982 |
| 131 / 259 | its-only-the-himalayas_981 |

## Doublons Jumia — 3 paires

| ids | URL source |
|---|---|
| 1 / 73 | itel-smart-tv-43-pouces-l4360-67498123.html |
| 9 / 93 | bein-sports-tv-box-67624805.html |
| 10 / 49 | generic-cable-hdmi-to-displayport-adapter-...-66151066.html |

## Prévention (nouveau code)

`upsert_product()` consulte d'abord `product_identities` avec la clé stable `SHA256(source | URL normalisée)[:32]`, puis seulement `model_ref`. Si la clé est déjà rattachée à une autre source, l'identité est ambiguë : **aucune fusion automatique**.

Cette table n'existe qu'après application de la migration `d4e5f6a7b8c9` (non exécutée). Tant qu'elle est absente, le comportement historique reste inchangé : aucun doublon supplémentaire n'est créé par les collectes observées depuis le redémarrage (224 produits avant et après, 0 nouveau produit).

## Nettoyage futur — proposition uniquement

- Backfill SQL fourni (commenté) dans le fichier de migration ; il choisit `MIN(id)` par URL normalisée.
- Aucune exécution sans validation manuelle des 23 paires ci-dessus.
- Aucune suppression automatique : les 23 lignes restent en base et restent comptées dans les KPI tant qu'une décision explicite n'est pas prise.
