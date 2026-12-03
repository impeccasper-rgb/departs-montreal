# Alertes Départs Montréal

Les données se mettent à jour toutes les 2 heures.

## Flux RSS
Ajoutez cette adresse dans votre lecteur (Feedly, Inoreader, NetNewsWire, Thunderbird) :

`https://impeccasper-rgb.github.io/departs-montreal/data/feed.xml`

Il contient les 40 meilleures offres, avec le rabais par rapport au prix habituel.

## Agenda
Dans Google Agenda (Autres agendas > À partir de l'URL), Apple Calendrier (Fichier > Nouvel abonnement) ou Outlook (Ajouter un agenda > S'abonner à partir du Web), collez :

`https://impeccasper-rgb.github.io/departs-montreal/data/calendar.ics`

Les 20 meilleures offres datées apparaissent sur leurs dates de voyage.

## Alertes Telegram (administrateur)
1. Dans Telegram, ouvrez @BotFather, envoyez `/newbot` et suivez les étapes. Copiez le jeton fourni.
2. Écrivez un message à votre nouveau bot (ou ajoutez-le à un groupe), puis ouvrez `https://api.telegram.org/bot<JETON>/getUpdates` et repérez `chat` > `id`.
3. Dans GitHub : Settings > Secrets and variables > Actions > New repository secret. Créez `TELEGRAM_BOT_TOKEN` (le jeton) et `TELEGRAM_CHAT_ID` (l'identifiant).

Sans ces secrets, aucune alerte n'est envoyée. Maximum de 5 messages par exécution, jamais deux fois la même offre.
