import logging
import os
import sys

from dotenv import load_dotenv

from bot import TelegramBot

NODES_FILE = "data/nodes.json"


def main(telegramToken, inscritsFile):
    bot = TelegramBot(telegramToken, NODES_FILE, inscritsFile)
    bot.startBot()


if __name__ == '__main__':
    load_dotenv()
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s : %(message)s", level=logging.INFO)
    # httpx journalise chaque requête en INFO, jeton du bot compris dans l'URL.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
    if not TELEGRAM_TOKEN:
        sys.exit("TELEGRAM_TOKEN manquant (fichier .env)")

    # Nœuds inscrits par les opérateurs (/ajouter) : fichier écrit par le bot, hors git.
    INSCRITS_FILE = os.getenv("INSCRITS_FILE", "state/inscrits.json")

    main(TELEGRAM_TOKEN, INSCRITS_FILE)
