# Geolocation service Prototype
## 1. `app.py` – Servicio principal

El servicio **`app.py`**:

- Escucha continuamente una cola Redis (`queue:geolocation:app`).
- Procesa mensajes JSON que contienen coordenadas de usuarios (`lat`, `long`, `uuid`).
- Consulta la **API de Google Maps Geocoding** para obtener la dirección asociada.
- Inserta los resultados en la base de datos (`user_geolocations`).
- Almacena en Redis una clave cacheada con la dirección obtenida.
- Registra logs en archivos rotativos (`logs/app.log` y `logs/error.log`).


---

## 2. `conv.py` – Envío de mensajes de prueba

El script **`conv.py`** sirve para enviar mensajes a la cola Redis y comprobar el flujo del sistema.  
Envía un mensaje con un `uuid` de usuario y coordenadas geográficas.

### Ejemplo de mensaje enviado:

```json
{
  "uuid": "38813dd1-28f6-4334-8bd2-e2e9bdf5d2ed",
  "data": {
    "location": {
      "lat": 41.3879,
      "long": 2.16992
    }
  }
}
```

---

# Tablas de base de datos

## 1. Tabla `user_geolocations`

Registra todas las ubicaciones geográficas de los usuarios junto con la dirección interpretada.

| Campo        | Tipo         | Descripción                                     |
|---------------|--------------|-------------------------------------------------|
| `id`          | INT (PK, AI) | Identificador único.                            |
| `uuid`        | VARCHAR(64)  | Identificador del usuario.                      |
| `lat`         | FLOAT        | Latitud.                                        |
| `lng`         | FLOAT        | Longitud.                                       |
| `description` | VARCHAR(255) | Dirección formateada (de Google Maps).          |
| `created_at`  | DATETIME     | Fecha de creación del registro.                 |
| `updated_at`  | DATETIME     | Última actualización.                           |

### Ejemplo de creación SQL

```sql
create table user_geolocations
(
    id          int auto_increment
        primary key,
    uuid        varchar(50)                          not null,
    lat         decimal(9, 6)                        not null,
    lng         decimal(9, 6)                        not null,
    description text                                 not null,
    created_at  datetime default current_timestamp() not null,
    updated_at  datetime default current_timestamp() not null on update current_timestamp(),
    constraint fk_user_geolocations_user
        foreign key (uuid) references users (uuid)
            on update cascade on delete cascade
)
    collate = utf8mb4_general_ci;
```

---

# Requisitos del entorno

- **Versión mínima de Python:** `3.10`

### Instalación de dependencias

```bash
pip install -r requirements.txt
```

### Contenido de `requirements.txt`

```txt
numpy>=1.26
aiohttp~=3.11.11
PyMySQL~=1.0.2
redis~=7.0.1
python-dotenv~=0.19.0
```

---

# Ejecución

### **Ejecutar el servicio principal**

```bash
python app.py
```

El servicio permanecerá escuchando trabajos en Redis y escribiendo logs en `logs/app.log`.

### **Enviar un mensaje de prueba**

```bash
python conv.py
```

Salida esperada:

```
[2025-11-04 10:31:27+01:00] Mensaje enviado a la cola: queue:geolocation:app
  Coordenadas: {'lat': 41.3879, 'long': 2.16992}
```

Y en `logs/app.log`:

```
[v0.1.0][WORKER] Geolocalización guardada en BD para 38813dd1-28f6-4334-8bd2-e2e9bdf5d2ed
```

---

# Redis Keys generadas

| Clave | Ejemplo | Descripción |
|-------|----------|-------------|
| `queue:geolocation:app` | — | Cola de entrada de geolocalizaciones. |
| `uuid:{uuid}:geolocation` | `uuid:38813dd1-28f6-4334-8bd2-e2e9bdf5d2ed:geolocation` | Caché con la última dirección obtenida. |
| `ping:service:app` | `[v0.1.0, "2025-11-04 10:33:00"]` | Ping de estado del servicio. |

