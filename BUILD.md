## To launch your own bot

### Pre-requisites

- docker (avec le plugin `docker compose`)
- Telegram bot

Follow this [doc](https://core.telegram.org/bots#6-botfather) about how to create a bot

### Example

![](./resources/img/example.png)

### Getting started

```bash
git clone https://github.com/brut069/nymfrench-bot.git
cd nymfrench-bot
cp .env.example .env
```
In `.env` file, modify the value `TELEGRAM_TOKEN` by the token generated from [Botfather](https://t.me/botfather)

Start the bot `docker compose up -d --build`

### Mettre à jour

```bash
git pull
docker compose up -d --build
docker compose logs -f --tail 50
```

### Sauvegarder les inscriptions

Les nœuds inscrits par les opérateurs (`/ajouter`) sont dans le volume Docker `state`,
qui survit aux rebuilds et aux `git pull`. Pour en garder une copie :

```bash
docker compose cp nymfrench-bot:/app/state/inscrits.json ./inscrits-$(date +%F).json
```

Ne pas lancer `docker compose down -v` : `-v` efface le volume, donc les inscriptions.

### Sans Docker

Python 3.10 ou plus :

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python main.py
```
