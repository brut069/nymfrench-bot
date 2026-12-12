import logging
import os
import sys

from dotenv import load_dotenv

from bot import TelegramBot

NODES_FILE = "data/nodes.json"


def main(telegramToken):
    bot = TelegramBot(telegramToken, NODES_FILE)
    bot.startBot()


if __name__ == '__main__':
    load_dotenv()
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s : %(message)s", level=logging.INFO)
    # httpx journalise chaque requête en INFO, jeton du bot compris dans l'URL.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
    if not TELEGRAM_TOKEN:
        sys.exit("TELEGRAM_TOKEN manquant (fichier .env)")

    main(TELEGRAM_TOKEN)
