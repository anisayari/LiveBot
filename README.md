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

Chaque tour effectue un appel à chaque fournisseur, potentiellement facturé.
La limite par défaut est de six répliques au total. Le sujet et le contexte
sont transmis à OpenAI, le texte à lire à ElevenLabs. Les pistes audio restent
en mémoire. Éviter les informations confidentielles.

Appuyer sur **Échap** ou **q** pour fermer la fenêtre. Une génération déjà
envoyée peut encore se terminer. En cas d’erreur, vérifier les identifiants,
l’accès au modèle et aux voix, la connexion et la sortie audio.

`python -m unittest -v` vérifie le dialogue et la lecture simulée sans appel
externe, sans fenêtre et sans carte son.
