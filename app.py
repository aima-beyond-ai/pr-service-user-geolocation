import asyncio
import json
import logging
import gc
import os

import aiohttp
import pymysql
import redis.asyncio as redis
from dotenv import load_dotenv
from zoneinfo import ZoneInfo
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler

#########################################################################################################

VERSION = 'v0.1.0'
TIMEZONE = ZoneInfo("Europe/Madrid")
DEBUG = False
SERVICE = 'app'

shutdown_event = asyncio.Event()

ENV_FILE_LOCAL = os.path.expanduser("C:/Users/ruben/.aima/env.dev")

if os.path.isfile(ENV_FILE_LOCAL):
    load_dotenv(dotenv_path=ENV_FILE_LOCAL)

# ENV_FILE_REMOTE = os.path.expanduser("/home/ec2-user/app/.env")
# if os.path.isfile(ENV_FILE_REMOTE):
#   load_dotenv(dotenv_path=ENV_FILE_REMOTE)
#   DEBUG = False

GOOGLE_MAPS_API_KEY = os.environ["GOOGLE_MAPS_API_KEY"]

REDIS_PATH = os.environ["REDIS_PATH"]
REDIS_QUEUE = f"queue:geolocation:{SERVICE}"

DATABASE_CONFIG = {
    'host': os.environ["DATABASE_HOST"],
    'port': 3307,
    'database': os.environ["DATABASE_SCHEMA"],
    'user': os.environ["DATABASE_USER_S1"],
    'password': os.environ["DATABASE_PASSWORD"],
    'autocommit': True,
}


#########################################################################################################
### REDIS ###############################################################################################
#########################################################################################################

async def redis_connect():
    try:
        client = redis.from_url(REDIS_PATH, db=0, encoding='utf-8', decode_responses=True)
        await client.ping()
        log.info(f"[{VERSION}][REDIS] >> connected!")
        return client
    except redis.ConnectionError:
        log.error(f"[{VERSION}][** REDIS:ERROR ** ] Connection failed!")
        return None
    except Exception as e:
        log.error(f"[{VERSION}][ ** REDIS:ERROR ** ] {e}", exc_info=True)
        return None


#########################################################################################################
### DATABASE ############################################################################################
#########################################################################################################

async def database_connect():
    try:
        client = pymysql.connect(**DATABASE_CONFIG)
        log.info(f"[{VERSION}][DATABASE] >> connected!")
        return client
    except pymysql.Error:
        log.error(f"[{VERSION}][** DATABASE:ERROR ** ] Connection failed!")
        return None
    except Exception as e:
        log.error(f"[{VERSION}][ ** DATABASE:ERROR ** ] {e}", exc_info=True)
        return None


def insert_in_database(conn, uuid, lat, lng, description, date):
    sql = """
          INSERT INTO user_geolocations (uuid, lat, lng, description, created_at, updated_at)
          VALUES (%s, %s, %s, %s, %s, %s)
          """
    values = (uuid, lat, lng, description, date, date)

    if DEBUG:
        log.warning(f"[{VERSION}][DATABASE] sql({sql})")
        log.warning(f"[{VERSION}][DATABASE] values({values})")

    try:
        with conn.cursor() as cur:
            cur.execute(sql, values)
        conn.commit()
        log.info(f"[{VERSION}][DATABASE] Inserción completada para usuario {uuid}")
    except Exception as e:
        conn.rollback()
        log.error(f"[{VERSION}][DATABASE:ERROR] {e}", exc_info=True)


#########################################################################################################
### SERVICE APP #########################################################################################
#########################################################################################################
async def get_location_info(lat: float, lon: float, api_key: str):
    url = f"https://maps.googleapis.com/maps/api/geocode/json?latlng={lat},{lon}&key={api_key}"
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status != 200:
                raise Exception(f"Error en API Google: status {response.status}")
            data = await response.json()
            if not data.get("results"):
                return None
            return data["results"][0]


async def worker_handler(clients, message):
    try:
        log.info(f"[{VERSION}][WORKER] message({message})")

        uuid = message.get("uuid")
        data = message.get("data", {})
        location = data.get("location", {})

        lat = location.get("lat")
        lon = location.get("long")

        # Validaciones básicas
        if not uuid:
            log.warning(f"[{VERSION}][WORKER] No se encontró uuid de usuario en el mensaje")
            return
        if lat is None or lon is None:
            log.warning(f"[{VERSION}][WORKER] No hay coordenadas válidas en el mensaje")
            return

        log.info(f"[{VERSION}][WORKER] Obteniendo info de coordenadas ({lat}, {lon})")

        # Llamada a Google API
        info = await get_location_info(lat, lon, GOOGLE_MAPS_API_KEY)
        if not info:
            log.warning(f"[{VERSION}][WORKER] No se encontró información para ({lat}, {lon})")
            return

        formatted_address = info.get("formatted_address", "Dirección no encontrada")
        log.info(f"[{VERSION}][WORKER] Dirección encontrada: {formatted_address}")

        # Inserción en base de datos
        conn = clients["database"]
        now_dt = datetime.now(TIMEZONE)
        insert_in_database(conn, uuid, lat, lon, formatted_address, now_dt)

        log.info(f"[{VERSION}][WORKER] Geolocalización guardada en BD para {uuid}")

        # Actualiza Redis
        redis_key = f"uuid:{uuid}:geolocation"
        payload = json.dumps({"lat": lat, "lng": lon, "address": formatted_address})
        await clients["redis"].set(redis_key, payload)
        log.info(f"[{VERSION}][WORKER:REDIS] Guardada key({redis_key})")

    except Exception as e:
        log.error(f"[{VERSION}][WORKER:ERROR] {e}", exc_info=True)
        raise


#########################################################################################################
### WORKER ##############################################################################################
#########################################################################################################
async def worker_get_job(redis_client, redis_queue):
    try:
        # log.warning(f"[{VERSION}][REDIS:QUEUE:LISTEN] queue({redis_queue})")
        msg = await redis_client.blpop(redis_queue, timeout=1)
        # log.warning(f"[{VERSION}][REDIS:QUEUE:GET] msg({msg})")
        if msg:
            job_data = json.loads(msg[1])
            # msg_age = took(timestamp(), job_data.get('timestamp'), False, False)
            # if msg_age > 10:
            #     log.warning(f"[{VERSION}][REDIS:JOB:EXPIRED] msg_age({msg_age}s) Skipping job")
            #     return None

            return job_data
        else:
            return None

    except (json.JSONDecodeError, IndexError) as e:
        log.error(f"[{VERSION}][REDIS:JOB:ERROR:1] {e}")
        return None
    except Exception as e:
        log.error(f"[{VERSION}][REDIS:JOB:ERROR:2] {e}", exc_info=True)
        return None


async def worker_middleware(clients):
    try:
        log.info(f"[{VERSION}][JOB:STARTED] waiting...")
        while True:
            job_data = await worker_get_job(clients['redis'], REDIS_QUEUE)
            if job_data:
                log.info(f"[{VERSION}][JOB:RECEIVED] data({job_data})")
                busy_time_took, _ = await worker_duration_controller(True)
                await worker_handler(clients, job_data)
                _, busy_time_duration = await worker_duration_controller(False, busy_time_took)
                log.info(f"[{VERSION}][JOB:COMPLETE] duration({busy_time_duration})")
            else:
                # log.warning(f"[{VERSION}][JOB:TIMEOUT] waiting...")
                await asyncio.sleep(1)
    except asyncio.CancelledError:
        log.warning(f"[{VERSION}][ -- JOB:CANCELLED -- ]")
    except Exception as e:
        log.error(f"[{VERSION}][JOB:ERROR] {e}", exc_info=True)
        raise
    finally:
        log.warning(f"[{VERSION}][ -- JOB:STOPPED -- ]")


async def worker_duration_controller(is_busy, busy_time_took=None):
    if is_busy:
        return timestamp(), "0ms"
    else:
        busy_time_duration = took(timestamp(), busy_time_took)
        return busy_time_took, busy_time_duration


#########################################################################################################
### PING ################################################################################################
#########################################################################################################

async def ping_middleware(clients):
    try:
        log.info(f"[{VERSION}][PING:STARTED]")
        while True:
            await ping_handler(clients)
            await asyncio.sleep(60)
    except asyncio.CancelledError:
        log.warning(f"[{VERSION}][ -- PING:CANCELLED -- ]")
    except Exception as e:
        log.error(f"[{VERSION}][PING:ERROR] {e}", exc_info=True)
        raise
    finally:
        log.warning(f"[{VERSION}][ -- PING:STOPPED -- ]")


async def ping_handler(clients):
    # log.info(f"[{VERSION}][PING:SEND]")
    await clients['redis'].set(f'ping:service:{SERVICE}', json.dumps([VERSION, now()]))


#########################################################################################################
### HELPERS #############################################################################################
#########################################################################################################

def timestamp():
    return float(datetime.now(TIMEZONE).timestamp())


def now():
    return datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")


def took(end, start, ms=True, txt=True):
    duration = end - start
    if ms:
        return f"{(duration * 1000):.0f}ms" if txt else int(duration * 1000)
    else:
        return f"{duration:.2f}s" if txt else int(duration)


def normalize_key(key: str) -> str:
    return '_'.join(key.strip().lower().split())


#########################################################################################################
### LOGGER ##############################################################################################
#########################################################################################################

log = logging.getLogger(f"service-{SERVICE}")
log.setLevel(logging.DEBUG)

info_handler = TimedRotatingFileHandler(
    filename="logs/app.log",
    when="midnight",
    interval=1,
    backupCount=15,
    encoding="utf-8"
)
info_handler.setLevel(logging.INFO)
info_handler.addFilter(lambda record: record.levelno < logging.ERROR)
formatter = logging.Formatter('[%(asctime)s - %(levelname)s] %(message)s')
info_handler.setFormatter(formatter)
log.addHandler(info_handler)

error_handler = TimedRotatingFileHandler(
    filename="logs/error.log",
    when="midnight",
    interval=1,
    backupCount=15,
    encoding="utf-8"
)
error_handler.setLevel(logging.ERROR)
error_formatter = logging.Formatter('[%(asctime)s - %(levelname)s] %(message)s')
error_handler.setFormatter(error_formatter)
log.addHandler(error_handler)


#########################################################################################################


async def main():
    log.info(f"[{VERSION}][ == SERVICE:START == ]")

    # Inicializar todas las conexiones
    clients = {
        'redis': await redis_connect(),
        'database': await database_connect()
    }

    # Validar conexiones
    if not clients['redis']:
        log.error(f"[{VERSION}][SERVICE:REDIS:ERROR] could not connect to Redis: {REDIS_PATH}")
        return
    if not clients['database']:
        log.error(f"[{VERSION}][SERVICE:DATABASE:ERROR] could not connect Database: {DATABASE_CONFIG}")
        return

    while not shutdown_event.is_set():
        tasks = []
        try:
            worker_task = asyncio.create_task(worker_middleware(clients))
            ping_task = asyncio.create_task(ping_middleware(clients))
            tasks.append(worker_task)
            tasks.append(ping_task)
            log.info(f"[{VERSION}][SUPERVISOR:START]")
            await asyncio.gather(*tasks)

        except Exception as e:
            log.error(f"[{VERSION}][SUPERVISOR:ERROR] {e}", exc_info=True)

        finally:
            log.warning(f"[{VERSION}][SUPERVISOR:CLEANUP]")
            for task in tasks:
                if not task.done():
                    log.warning(f"[{VERSION}][SUPERVISOR:TASK:CANCEL]")
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if shutdown_event.is_set():
                break

            log.warning(f"[{VERSION}][SUPERVISOR:RETRYING] wait(10)")
            await asyncio.sleep(10)

    # Cerrar conexiones
    if clients['redis']:
        await clients['redis'].aclose()
        log.warning(f"[{VERSION}][ -- REDIS:CLOSE --]")

    if clients['database']:
        clients['database'].close()
        log.warning(f"[{VERSION}][ -- DATABASE:CLOSE --]")

    gc.collect()
    log.warning(f"[{VERSION}][ -- SERVICE:SHUTDOWN -- ]")


def shutdown_handler(signal):
    global shutdown_event
    log.warning(f"[{VERSION}][ -- SIGNAL:RECEIVED -- ] signal({signal})")
    shutdown_event.set()
    return True


if __name__ == "__main__":
    try:
        log.info('-------------------------------------------------------')
        log.info('----------------@@@@@@-----------@@@@@@----------------')
        log.info('-------------@@@@-----@@@@---@@@@-----@@@@-------------')
        log.info('-----------@@------------@@@@@------------@@-----------')
        log.info('---------@@@--------------@@@@-------------@@@---------')
        log.info('-------@@@--------------@@---@@--------------@@@-------')
        log.info('-----@@@--------------@@-------@@--------------@@@-----')
        log.info('---@@@--------------@@@----------@@--------------@@@---')
        log.info('--@@---------------@@-------------@@---------------@@--')
        log.info('--@@--------------@@---------------@@--------------@@--')
        log.info('-@@---------------@@---------------@@---------------@@-')
        log.info('--@---------------@@---------------@@---------------@--')
        log.info('--@@---------------@@-------------@@---------------@@--')
        log.info('---@@@----------@@@@@@-----------@@@@@@----------@@@---')
        log.info('-----@@@@-----@@@----@@@@-----@@@@----@@@------@@@-----')
        log.info('--------@@@@@@-----------@@@@@-----------@@@@@@--------')
        log.info('-------------------------------------------------------')
        n = int((30 - len(SERVICE)) / 2)
        log.info(f'{"-" * n}service-{SERVICE}-{VERSION}---by-ZgZ!{"-" * n}')
        log.info('-------------------------------------------------------')

        asyncio.run(main())
    except KeyboardInterrupt:
        log.warning(f"[{VERSION}][ ** KEYBOARD INTERRUPT: SHUTTING DOWN ** ]")
    finally:
        log.warning(f"[{VERSION}][ ** SERVICE:EXIT ** ]")