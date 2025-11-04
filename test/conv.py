import asyncio
import os
import json
import redis.asyncio as redis
from dotenv import load_dotenv
from zoneinfo import ZoneInfo
from datetime import datetime

# ------------------------------------------------
# CONFIGURACIÓN
# ------------------------------------------------
TIMEZONE = ZoneInfo("Europe/Madrid")

ENV_FILE_LOCAL = os.path.expanduser("/Users/zguillez/.aima/.env.dev")
if os.path.isfile(ENV_FILE_LOCAL):
    load_dotenv(dotenv_path=ENV_FILE_LOCAL)

# Redis
REDIS_PATH = 'redis://127.0.0.1:6380'
QUEUE_NAME = "queue:geolocation:app"

# UUID fijo de prueba
UUID = "38813dd1-28f6-4334-8bd2-e2e9bdf5d2ed"

# Coordenadas de ejemplo
LOCATION = {
    "lat": 41.3879,
    "long": 2.16992
}

# ------------------------------------------------
# MAIN
# ------------------------------------------------
async def main():
    client = redis.from_url(REDIS_PATH, db=0, encoding='utf-8', decode_responses=True)

    message = {
        "uuid": UUID,
        "data": {
            "location": LOCATION
        }
    }

    await client.rpush(QUEUE_NAME, json.dumps(message))

    print(f"[{datetime.now(TIMEZONE)}] Mensaje enviado a la cola: {QUEUE_NAME}")
    print(f"  Coordenadas: {message['data']['location']}")

    await client.close()


# ------------------------------------------------
# RUN
# ------------------------------------------------
if __name__ == "__main__":
    asyncio.run(main())
