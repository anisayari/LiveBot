# LiveBot

Deux robots débattent à tour de rôle en français. Chaque réplique est générée
par OpenAI, lue par ElevenLabs et diffusée pendant que le robot correspondant
s’allume. Les neuf dernières répliques servent de contexte.

## Utilisation

Prévoir Python 3.10+, Tk, un écran et une sortie audio. Depuis ce dossier,
exécuter `python -m pip install -r requirements.txt`. Copier `.env-example`
dans `.env`, puis y renseigner les clés des deux fournisseurs et deux
identifiants de voix ElevenLabs autorisées. Le champ `OPENAI_ORGA` est facultatif.

```sh
python main.py --topic "Le télétravail améliore la créativité." --turns 4
```

Sans erreur, chaque tour effectue un appel à chaque fournisseur,
potentiellement facturé.
La limite par défaut est de six répliques au total. Le sujet et le contexte
sont transmis à OpenAI, le texte à lire à ElevenLabs. Les pistes audio restent
en mémoire. Éviter les informations confidentielles.

Appuyer sur **Échap** ou **q** pour fermer la fenêtre. Une génération déjà
envoyée peut encore se terminer. En cas d’erreur, vérifier les identifiants,
l’accès au modèle et aux voix, la connexion et la sortie audio.

La reprise est manuelle. Si le texte a déjà été généré, une nouvelle
tentative de synthèse réutilise ce texte et ne sollicite qu’ElevenLabs.
Si la piste est déjà en mémoire, la relire ne demande aucun appel externe.
La limite `--turns` compte les répliques terminées. Une tentative échouée peut
avoir été facturée par le fournisseur. Le bouton de reprise précise si la
nouvelle tentative est susceptible d’entraîner des frais.

`python -m unittest -v` vérifie le dialogue et la lecture simulée sans appel
externe, sans fenêtre et sans carte son.
