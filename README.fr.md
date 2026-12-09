# JobFacts — en bref (français)

*Version complète en anglais : [README.md](README.md).*

**Démo en ligne : [jobfacts.vercel.app](https://jobfacts.vercel.app)**

JobFacts transforme une offre d'emploi en télétravail, écrite en texte libre, en une **fiche de faits validée** : salaire (tel qu'écrit et converti en dollars par an), type de contrat, mode de travail, pays éligibles, exclus ou privilégiés, fuseau horaire, séniorité, langues exigées, parrainage de visa. Il répond à la question du candidat : **« puis-je postuler depuis le Sénégal ? »**

## La question posée

Pour une plateforme d'emploi, vaut-il mieux faire cette extraction avec :

1. des **règles** (expressions régulières) ;
2. un **grand LLM appelé par API** (payé à chaque appel) ;
3. un **petit modèle open source affiné en QLoRA** et hébergé soi-même (coût fixe) ;
4. un **système hybride** : le petit modèle par défaut, l'API seulement quand il doute ?

Le projet y répond avec des mesures, pas des opinions. Les quatre moteurs sont évalués par le même code sur le même jeu de test.

## Ce qui est déjà mesuré

La baseline à règles, écrite à partir des seules formulations d'entraînement, obtient 100 % sur les formulations connues mais seulement **14 %** d'annonces entièrement correctes sur le jeu de test, dont les formulations sont inédites. C'est la limite que le modèle affiné doit dépasser.

Les lignes des modèles se remplissent en exécutant le [notebook Colab](notebooks/finetune_qlora.ipynb) sur un GPU T4 gratuit. Aucun chiffre n'est estimé.

## Données et RGPD

- **Données 100 % synthétiques**, générées par le code : entreprises inventées, adresses `example.com`, numéros fictifs. Aucune donnée personnelle réelle.
- **Confidentialité par défaut** : e-mails, téléphones et liens de profil masqués avant tout appel à un modèle ; texte non conservé sauf demande explicite (30 jours maximum) ; droit à l'effacement via un endpoint d'administration.
- Le détail (tables, droits d'accès, durées de conservation, principes du RGPD et loi sénégalaise n° 2008-12) est dans [docs/BACKEND_SCHEMA.md](docs/BACKEND_SCHEMA.md).

## Lancer le projet

```bash
docker compose up --build        # http://localhost:8000
# ou
pip install -r requirements-dev.txt && python scripts/make_dataset.py && pytest
uvicorn jobfacts.api.app:app --reload
```
