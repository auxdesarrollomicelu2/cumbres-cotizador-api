# Cumbres — API de cotización «Cotizar estadía» (Flask)

Proyecto **nuevo e independiente** (no comparte código, claves ni servicio con `districell/precios-api`; solo se tomó su estructura como referencia). Sustituye al subworkflow «LobbyPMS» de n8n. GHL lo llama con la acción «Cotizar estadía» (API Call); el servicio consulta `available-rooms` de LobbyPMS y devuelve el total ya calculado por cabaña. El agente nunca suma.

**[confirmado]** = visto en el JSON de n8n, en la captura de Postman o ejecutado en pruebas. **[por validar]** = comprobar en la cuenta real.

## Estructura

```
cumbres-cotizador-api/
├── app/
│   ├── __init__.py        # create_app(): registra rutas y errores en JSON
│   ├── config.py          # variables de entorno
│   ├── security.py        # clave X-Secret
│   ├── routes/
│   │   ├── cotizar.py     # POST /cotizar
│   │   ├── health.py      # GET /health y GET /ip
│   │   ├── reservas.py    # POST /reservar · GET /reserva/{id} · POST /reserva/{id}/cancelar
│   │   └── ui.py          # GET /  (vista de prueba)
│   ├── templates/         # base.html + index.html (solo estructura)
│   ├── static/
│   │   ├── css/styles.css # solo estilos
│   │   └── js/            # api.js (red) · view.js (DOM) · format.js · demo.js · main.js (enlaza todo)
│   └── services/
│       ├── validation.py  # fechas, adultos, niños, edades, mascotas
│       ├── lobbypms.py    # LobbyPMS: lectura (con reintento) y escritura (sin reintento)
│       ├── booking.py     # armado de la reserva: validación, rates_per_day, nota
│       ├── idempotency.py # evita crear la misma reserva dos veces
│       └── pricing.py     # cabañas, capacidad, tarifas, cargos
├── run.py   Procfile   requirements.txt
└── .env.example   .gitignore
```

No hay `models/` porque no usa base de datos. La pantalla de `static/` y `templates/` es solo una vista de prueba. Si más adelante se agregan las reservas (`POST /bookings`), irían en `services/` y `routes/`.

## Variables de entorno

| Variable | Qué es |
|---|---|
| `LOBBY_TOKEN` | Token de API de la cuenta de Cumbres en LobbyPMS. Solo vive en el servidor |
| `SERVICE_SECRET` | Clave inventada por nosotros. GHL la envía en la cabecera `X-Secret` |
| `LOBBY_BASE` | Por defecto `https://api.lobbypms.com/api/v1` |
| `LOBBY_AUTH_MODE` | `query` (parámetro `api_token`, por defecto) o `bearer` |
| `BOOKINGS_ENABLED` | `false` por defecto. Con `false`, crear y cancelar reservas está apagado (solo funciona `dry_run`) |
| `LOBBY_TIMEOUT`, `TIMEZONE` | Opcionales (20 s y `America/Bogota`) |

## Correr en local

```
python -m venv venv && venv\Scripts\activate      # Windows
pip install -r requirements.txt
copy .env.example .env                              # y llenar LOBBY_TOKEN y SERVICE_SECRET
python run.py                                       # http://127.0.0.1:8000
```

Desde tu computador la llamada a LobbyPMS sale por `186.83.155.42` (la IP ya autorizada), así que sirve para probar el servicio completo antes de desplegar [por validar mientras la IP no cambie].

## Desplegar en Railway (plan Pro)

1. Sube el proyecto a un repositorio nuevo (sin `.env`) y crea un servicio en Railway desde ese repositorio.
2. En Variables, crea `LOBBY_TOKEN` y `SERVICE_SECRET`.
3. El `Procfile` inicia `gunicorn run:app` con **1 proceso y 4 hilos**: la protección contra reservas duplicadas vive en memoria y no se comparte entre procesos. Railway lo detecta con `requirements.txt` [por validar en tu cuenta; no hace falta `nixpacks.toml`].
4. En la configuración de red del servicio, activa **IPs fijas de salida** y vuelve a desplegar.
5. Llama a `GET /ip` con `X-Secret` varias veces y anota todas las IPs distintas. Esas son las que se envían a LobbyPMS.

## Contrato

`POST /cotizar`, cabecera `X-Secret` (o campo `secret` en el cuerpo). Acepta números como texto, como los envía GHL.

| Campo | Ejemplo |
|---|---|
| `check_in`, `check_out` | `2027-03-05`, `2027-03-07` |
| `adults` | `2` |
| `children` | `1` |
| `child_ages` | `[6]` o `"[6]"` |
| `pet_count` | `1` |

Respuesta:

```json
{ "ok": true, "nights": 2, "adults_priced": 2,
  "available_cabins": [ { "name": "Black Forest", "total_final": 1060000,
      "lodging_total": 800000, "children_charge": 200000, "pets_charge": 60000 } ],
  "unavailable_cabins": ["Blue Haven"] }
```

- Los errores controlados responden 200 con `ok: false`, `error`, `message` y listas vacías: `INVALID_JSON`, `INVALID_DATE_FORMAT`, `PAST_DATE`, `INVALID_DATE_RANGE`, `GUEST_COMPOSITION_INVALID`, `CHILD_AGE_REQUIRED`, `INVALID_PET_COUNT`, `LOBBYPMS_ERROR` (incluye el 403 por IP no autorizada).
- Sin la clave correcta responde 401.
- Blue Haven en las noches del 24 dic, 31 dic o 1 ene no se cotiza: sale en `advisor_cabins` con `advisor_message`.

## Reservas (agendamiento)

Todo exige `X-Secret`. Crear y cancelar solo funcionan con `BOOKINGS_ENABLED=true`; `dry_run` y la consulta funcionan siempre.

### `POST /reservar`

| Campo | Ejemplo |
|---|---|
| `check_in`, `check_out`, `adults`, `children`, `child_ages`, `pet_count` | los mismos de `/cotizar` |
| `cabin` | `"Black Forest"` (sin importar mayúsculas ni tildes) o `27822` |
| `guest_name` | `"Ana Pérez"` (titular) |
| `guest_phone` | `"+573001234567"` (7 a 15 dígitos) |
| `guest_email` | opcional |
| `expected_total` | opcional: el total que se le dijo al huésped. Si cambió, responde `PRICE_CHANGED` y no reserva |
| `dry_run` | `true`: valida y arma la solicitud, **sin crear nada** |

Flujo: valida → consulta disponibilidad en vivo → recalcula el precio (el total nunca lo manda el cliente) → arma `rates_per_day` (una tarifa por noche; la suma es exactamente el total cotizado, con los niños en cada noche y las mascotas en la primera) → `POST /bookings`.

Datos del huésped: solo `holder_name`. Teléfono, correo y edades de los niños van en `note`.

Éxito: `{"ok": true, "booking_id", "room_id", "cabin", "total_final", "rates_per_day", ...}`. Si LobbyPMS devuelve `distributed`, se agrega `needs_review: true` y `booking_ids`.

| Error | Qué significa |
|---|---|
| `BOOKINGS_DISABLED` | Interruptor apagado |
| `CABIN_REQUIRED`, `CABIN_NOT_FOUND`, `GUEST_NAME_INVALID`, `GUEST_PHONE_INVALID`, `GUEST_EMAIL_INVALID`, `EXPECTED_TOTAL_INVALID` + los de `/cotizar` | Datos inválidos; no se llama a LobbyPMS |
| `CABIN_UNAVAILABLE` | Con `reason` (`CAPACITY`, `NO_AVAILABILITY`, `NO_RATE`, `NO_DATA`) y `nights` |
| `ADVISOR_REQUIRED` | Blue Haven en 24 dic, 31 dic o 1 ene: lo confirma una persona |
| `PRICE_CHANGED` | Con `current_total` |
| `LOBBYPMS_REJECTED` | LobbyPMS respondió 4xx: **no se creó nada**. Trae `lobby_status` y `lobby_error_code` |
| `BOOKING_STATE_UNKNOWN` | Timeout, error de red o 5xx: **puede haberse creado**. `do_not_retry: true`; verificar en LobbyPMS |
| `REQUEST_IN_PROGRESS` | Hay una solicitud idéntica en curso |

Protección contra duplicados: la misma solicitud (cabaña, fechas, personas, teléfono y nombre) dentro de 15 minutos devuelve el mismo resultado con `duplicate: true` y no vuelve a enviar el POST. Es en memoria (se pierde al reiniciar). La segunda defensa es que cada cabaña tiene un solo cuarto: una reserva igual encontraría la cabaña sin cupo al recotizar.

**Las escrituras nunca se reintentan automáticamente.** Un reintento tras un timeout podría duplicar la reserva.

### `GET /reserva/{id}`
Estado, fechas, cabaña, personas, total de hospedaje, plan y políticas. Sin datos personales del huésped.

### `POST /reserva/{id}/cancelar`
Cuerpo: `{"reason": "TTC", "description": "opcional"}`. Motivos: `NS` no show, `RC` cambio de habitación, `RE` error de registro, `TTC` cancelación oportuna del cliente, `CC` cliente sin comunicación, `OTH` otros. LobbyPMS solo deja cancelar reservas creadas por la API, sin pagos ni check-in.

## Reglas de cálculo [confirmado en el JSON de n8n]

- Tarifa por noche: la de LobbyPMS para `people` igual al número de **adultos**. La respuesta `v1` trae `prices` directo en la categoría [confirmado en Postman]; el servicio también acepta la forma `plans`/`STANDARD_RATE` de n8n.
- Niños de 5 años o más: $100.000 por niño y por noche. Menores de 5: gratis.
- Mascotas: $60.000 cada una, una sola vez por estadía (máximo 3).
- Una cabaña se ofrece solo si tiene cupo y tarifa **en todas las noches** y la capacidad es correcta (pareja: 1 a 3 adultos, o 2 adultos con 1 o 2 niños; Blue Haven: 1 a 8 personas).
- `category_id`: 27822 Black Forest, 27823 Rose Dinasty, 27824 Brown Lotus, 27825 Yellow Radiant, 45561 Blue Haven.

## Acción en GHL (API Call)

Nombre exacto `Cotizar estadía`. POST a `https://<dominio>/cotizar`, cabecera `X-Secret`, y los parámetros `check_in`, `check_out`, `adults`, `children`, `child_ages`, `pet_count`. Los nombres de los campos en la pantalla de GHL: [por validar].

## Seguridad

- El token no se escribe en GHL, en el prompt ni en el chat. Solo en las variables del servidor.
- Los mensajes de error y los registros no incluyen el token. Con `LOBBY_AUTH_MODE=query` el token viaja en la URL hacia LobbyPMS; si ellos aceptan `bearer`, es preferible.
- Sin `SERVICE_SECRET` configurada, todo responde 401.

## Pendientes

| # | Pendiente | Cómo |
|---|---|---|
| 1 | Que `v1` no traiga otros planes o tarifas además de `prices` (la captura solo muestra el principio) | Pegar la respuesta completa de una cabaña, sin token |
| 2 | Cómo se envía el token (parámetro o cabecera) | Pestaña Authorization de Postman; si falla con 401, `LOBBY_AUTH_MODE=bearer` |
| 3 | IPs de Railway autorizadas en LobbyPMS | Correo a soporte; luego `GET /ip` |
| 4 | Permisos del token para reservas | Pregunta 2 del correo a soporte |
| 5 | Alinear el prompt (4.5) con `advisor_cabins` en Blue Haven fin de año | Una línea del prompt |

## Pruebas de integración, en orden

| # | Prueba | Resultado esperado |
|---|---|---|
| 1 | En local con el token real: 2 adultos, 2 noches entre semana | `ok: true`, 5 cabañas, Black Forest 800000 |
| 2 | Misma consulta con 3 adultos | Black Forest 1000000 |
| 3 | 2 adultos y 1 niño de 6 años | +100000 por noche |
| 4 | 1 mascota en 3 noches | +60000 una sola vez |
| 5 | Sábado o víspera de festivo | La tarifa alta que traiga LobbyPMS (comparar con el doc 13) |
| 6 | Fechas sin cupo | `available_cabins` vacía, `ok: true` |
| 7 | Desplegado en Railway con IP autorizada: misma consulta que la 2 | La misma respuesta |
| 8 | Desplegado, desde una IP no autorizada | `LOBBYPMS_ERROR`, sin precios |
| 9 | Sin `X-Secret` | 401 |
| 10 | GHL → «Cotizar estadía» con los datos de la 2 | La misma respuesta |
| 11 | Agente en WhatsApp: pregunta con fechas | Presenta todas las cabañas con total, noches y adultos, sin recalcular |
