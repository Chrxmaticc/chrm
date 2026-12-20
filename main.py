"""Entry point for the local chrm build.

    python main.py      # read .env and local.json, then start the one local bot

There is no dashboard API and no database in this branch. See README.md.
"""
import asyncio

from dotenv import load_dotenv

# Load .env before anything reads os.environ (DISCORD_TOKEN, LAVALINK_URI, ...).
load_dotenv()

from core import chrm  # noqa: E402  -- must come after load_dotenv()


def run():
    asyncio.run(chrm.main())


if __name__ == "__main__":
    run()
