# Arquitectura

## Servicios

| Servicio | Runtime | Responsabilidad |
|---|---|---|
| `billing` | FastAPI/Python | Facturas, clientes, PDF, correo, panel, webhook receptor y estado de pago. |
| `payments` | Next.js/Node | Checkout con wallet EVM/Solana + servidor OpenRampKit embebido. |
| `redis` | Redis 7 | Store durable de sesiones de OpenRampKit, outbox y colas del sweep. |
| `sweeper` | Alpine | Llama `POST /api/cron` cada 60 s para reintentar webhooks, refrescar pagos y expirar sesiones. |
| `caddy` | Caddy 2 | Enrutado por host, cabeceras y allowlist de IPs de Cloudflare para Billing. |
| `cloudflared` | Cloudflare Tunnel | Publica `billing` y `payment` sin abrir puertos en el host. |

## Fronteras

- **Billing** confía en su base SQLite y en el webhook firmado de Payments. No ve claves de proveedor ni secretos de wallet.
- **Payments** guarda `OPENRAMP_SECRET`, la master key, el webhook secret y la configuración de Relay. Cada usuario de Billing tiene su propia app key `ork_...` registrada por hash en Redis; nunca se envía al navegador.
- **Navegador** solo recibe el client secret de una sesión. Puede cotizar y firmar, pero no cambiar usuario, destino ni importe fuera de los límites.
- **Relay** es el proveedor de liquidez/bridge. No custodia el destino final; entrega a la wallet configurada.

## Flujo de pago

1. Billing `POST /api/checkout` a Payments con `X-App-Key` (solo red interna).
2. Payments valida la app key del tenant, que `tenantId` coincida, la red/activo/dirección, y crea una sesión OpenRampKit:
   - `destination`: USDT o USDC en BSC o Solana (una sola pareja por usuario).
   - `amountSide`: `destination`; el importe de la factura es lo que debe llegar.
   - `allowedMethods`: `['wallet']`.
   - `ttlMinutes`: hasta 7 días.
3. Payments devuelve un `checkoutUrl` con el client secret de la sesión. El tenant queda en `session.userId` y el estado solo es legible con la clave de ese tenant.
4. El cliente abre el checkout, conecta una wallet EVM o Solana y elige el token de origen. La UI muestra el token nativo y USDC de cada red, y **“¿No ves tu token? Paga con otro”** carga la lista de tokens verificados de Relay para las redes que esa wallet puede firmar (hasta ~50 por red). El destino no cambia.
5. OpenRampKit cotiza `EXACT_OUTPUT` contra Relay. La UI muestra input, output y fees.
6. Relay entrega USDT o USDC. OpenRampKit valida la entrega y emite `session.succeeded`.
7. Payments firma el webhook y lo envía a `billing:8000/webhooks/openrampkit`.
8. Billing verifica la firma, deduplica por `event.id` y marca la factura pagada.

## Datos

- **Billing**: SQLite (`/data/billing.db`), volumen `billing_data`.
- **Payments/OpenRampKit**: Redis (`REDIS_URL`), claves `pasarela:s:*`, `pasarela:k:*` y colas.
- **Sesiones**: TTL 7 días. La factura y el intento permanecen en Billing.
- **Webhooks**: outbox en Redis; Billing recibe y deduplica; el sweeper reintenta.

## Redes

- `edge`: Caddy, cloudflared, billing, payments, sweeper.
- `data` (interna): payments y Redis.
- Caddy es el único punto de entrada; no publica puertos en el host.
