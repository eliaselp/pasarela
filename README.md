# Pasarela · Billing + OpenRampKit

Pasarela es una pila de facturación y cobro **on-chain** que combina:

- **Billing** (FastAPI + SQLite): facturas, clientes, PDFs, correo, panel y webhooks.
- **Payments** (Next.js + OpenRampKit): checkout con wallet EVM o Solana y bridge a **USDT o USDC**.
- **OpenRampKit** (MIT, vendorizado): planner y adaptadores **LI.FI + Relay** para mover cualquier cripto desde la wallet del pagador.

> **Alcance actual:** solo *bridge* desde wallet. No hay onramp, tarjeta, banco ni efectivo. La liquidación se configura en **USDT o USDC**, en **BNB Smart Chain (BEP-20)** o **Solana (SPL)**, y solo una pareja moneda/red por usuario.

## Cómo funciona

```text
Cliente                         Billing (FastAPI)                 Payments (Next.js)              LI.FI
  │                                  │                                  │                         │
  │  abre /i/<token>                 │                                  │                         │
  │─────────────────────────────────>│                                  │                         │
  │  pulsa Pagar                     │                                  │                         │
  │─────────────────────────────────>│  POST /api/checkout (app key)    │                         │
  │                                  │─────────────────────────────────>│  sessions.create         │
  │                                  │                                  │────────────────────────>│
  │                                  │  {checkoutUrl, sessionId}        │                         │
  │                                  │<─────────────────────────────────│                         │
  │  302 a /checkout                 │                                  │                         │
  │<─────────────────────────────────│                                  │                         │
  │  conecta wallet + firma          │                                  │  quote EXACT_OUTPUT      │
  │────────────────────────────────────────────────────────────────────>│────────────────────────>│
  │                                  │                                  │  bridge a USDT/USDC     │
  │                                  │  webhook session.succeeded       │                         │
  │                                  │<─────────────────────────────────│                         │
  │                                  │  factura = pagada                │                         │
```

1. Billing crea una factura en USD.
2. El cliente abre el enlace público y pulsa **Pagar**.
3. Billing pide a Payments una sesión de checkout con el importe exacto y la wallet de liquidación del usuario.
4. Payments crea una sesión de OpenRampKit con `allowedMethods: ['wallet']`, destino USDT/USDC (BSC o Solana) e `amountSide: 'destination'`.
5. El checkout conecta una wallet EVM (wagmi/RainbowKit) o Solana (Wallet Standard). OpenRampKit cotiza la ruta con **LI.FI** (cross-chain) o con una transferencia directa si el token y la red ya son los de liquidación. La UI muestra input, fee y mínimo garantizado.
6. El cliente firma. LI.FI hace el swap/bridge y entrega **el activo configurado** (USDT o USDC) en la dirección de liquidación; una transferencia directa llega 1:1.
7. Payments envía `session.succeeded` firmado a Billing. Billing acredita la factura una sola vez.

Cada usuario de Billing tiene su propia app key `ork_...` y su propio tenant. Payment rechaza que una clave opere sobre sesiones de otro usuario. La clave se rota desde **Configuración → OpenRampKit → Rotar clave de Payment**; la anterior se revoca al instante.

## Por qué este diseño

- **Sin custodia:** las claves de wallet y proveedores no pasan por Billing. El navegador solo recibe el secreto de una sesión.
- **Liquidación exacta:** se cotiza por `amountSide: 'destination'`; el importe de la factura es lo que debe llegar, no lo que se envía.
- **Importe fijado:** Payments guarda el importe de la factura en la sesión y la ruta de cotización rechaza cualquier otro importe o `amountSide`. Editar el `amount` del link no permite pagar menos.
- **Sin comisión de plataforma:** OpenRampKit no añade fee. LI.FI cobra su fee de ruta (0.25% por defecto) y la red cobra gas; ambos aparecen en la cotización. Una transferencia directa mismo token/red no tiene fee de bridge, solo gas.
- **Solo on-chain:** no se usan proveedores fiat/onramp. Todo el flujo es wallet → bridge → USDT/USDC.
- **Cobertura amplia de origen:** el checkout ofrece el token nativo y USDC de cada red soportada, más la lista de tokens verificados para las 10 redes EVM y Solana (hasta ~50 por red) en **“¿No ves tu token? Paga con otro”**. La lista se pide al servidor y se cachea; no se consultan saldos de todos los tokens.
- **Router no custodial:** LI.FI es un agregador no custodial; el allowlist de bridges incluye Across, StargateV2, Mayan, Allbridge, Polymer, Chainflip y Near. Relay queda en modo `directOnly`: solo construye transferencias mismo token/red y la lista de tokens, nunca cotiza cross-chain. No necesitas cuenta ni API key de Relay.
- **Una sola pareja de liquidación:** BSC (USDT o USDC BEP-20; USDC tiene 18 decimales) o Solana (USDT o USDC SPL; 6 decimales), configurable por usuario en Billing. El pagador puede usar cualquier token de origen; tú recibes siempre la misma pareja elegida.
- **Webhooks firmados:** Standard Webhooks (HMAC-SHA256) y deduplicación por `event.id` + `session.id`.

## Estructura

```text
.
├── billing/                  # FastAPI, panel, facturas, PDFs, webhooks
├── payments/                 # Next.js: checkout + OpenRampKit server
│   ├── app/api/openramp/     # handler de OpenRampKit
│   ├── app/api/checkout/     # API interna Billing -> Payments
│   └── app/checkout/         # UI con wagmi + Solana
├── vendor/openrampkit/       # OpenRampKit MIT vendorizado (parche mínimo de amountSide)
├── deploy/Caddyfile          # Billing/Billing admin + payment público
├── docker-compose.yml        # Caddy, cloudflared, billing, payments, Redis, sweeper
└── docs/
```

## Configuración de liquidación

En Billing → **Configuración → OpenRampKit**:

- **Moneda y red de liquidación:** una sola opción: `USDT/USDC · BNB Smart Chain` o `USDT/USDC · Solana`.
- **Wallet de liquidación:** dirección propia donde quieres recibir USDT o USDC, según la pareja elegida.

La dirección se valida contra la red y el activo. No se generan wallets ni se guardan claves privadas. El checkout usa esa dirección como destino de OpenRampKit.

## Puesta en marcha (desarrollo)

Requisitos: Docker + Docker Compose. No necesitas Node ni Python en el host.

```bash
cp .env.example .env
# rellena los secretos (nunca los subas)
docker compose build
docker compose up -d
```

Para desarrollo local sin Cloudflare, puedes ejecutar los servicios y probar por HTTP; en producción se usa el túnel.

### Pruebas de Billing

```bash
docker run --rm -v "$PWD/billing:/app" -w /app python:3.12-slim \
  bash -lc 'pip install -q -r requirements.lock pytest==9.1.1 respx==0.23.1 && pytest -q'
```

### Build de Payments

```bash
docker build -f payments/Dockerfile -t pasarela-payments .
```

## Producción

1. Copia `.env.example` a `.env` y genera secretos fuertes.
2. Configura `BILLING_DOMAIN`, `PAYMENT_DOMAIN`, `CLOUDFLARE_TUNNEL_TOKEN` y `PAY_PUBLIC_URL`.
3. Asegúrate de que el túnel de Cloudflare enruta ambos dominios a `caddy:80`.
4. `docker compose up -d --build`.
5. Entra a `https://billing.<dominio>` y configura la red y wallet de liquidación.
6. Crea una factura de prueba y verifica la cotización antes de cobrar.

### Variables críticas

| Variable | Uso |
|---|---|
| `OPENRAMP_SECRET` | Firma sesiones/start URLs. 32+ caracteres. |
| `OPENRAMP_APP_KEY` | Legacy global; ya no se usa para sesiones de usuario. |
| `OPENRAMP_MASTER_KEY` | Billing → Payments para crear/rotar la app key de cada tenant. 32+ caracteres. |
| `OPENRAMP_API_KEY` | Legacy; se rota por usuario desde Billing. |
| `OPENRAMP_WEBHOOK_SECRET` | Firma Standard Webhooks Payments → Billing. `whsec_...` |
| `REDIS_PASSWORD` | Redis de sesiones de OpenRampKit. |
| `CRON_SECRET` | Sweeper → `/api/cron`. |
| `LIFI_ENABLED` | `true` en la configuración recomendada. LI.FI es el router cross-chain. |
| `LIFI_API_KEY` | Opcional. Sin key: 75 cotizaciones cada 2 horas por IP. Key gratuita en el Partner Portal para producción. |
| `LIFI_ALLOW_BRIDGES` | Allowlist de bridges no custodiales (Across, StargateV2, Mayan, Allbridge, Polymer, Chainflip, Near). |
| `LIFI_DENY_BRIDGES` | `relay,relaydepository` para que LI.FI no enrute por Relay. |
| `RELAY_ENABLED` | `true` solo para transferencias mismo token/red y la lista de tokens. |
| `RELAY_DIRECT_ONLY` | `true`: Relay no cotiza cross-chain ni llama a su API para ello. No requiere cuenta ni API key. |
| `RELAY_API_KEY` | Opcional; ya no se necesita para el flujo normal. |

Genera valores con:

```bash
openssl rand -hex 32
openssl rand -base64 32
```

## Documentación de la API

La API JSON de Billing está documentada en [`docs/BILLING-API.md`](docs/BILLING-API.md). Incluye autenticación por usuario, endpoints, errores, idempotencia y aislamiento.

## Seguridad

- **Ningún secreto en el repositorio.** `.env` está ignorado; `.env.example` solo tiene placeholders.
- Billing guarda la app key en su base de datos y la enmascara en la UI; nunca la envía al navegador.
- Payments no expone `/api/checkout` ni `/api/cron` a Internet; Caddy los bloquea.
- El webhook se verifica con HMAC-SHA256 sobre el cuerpo crudo y se deduplica.
- El navegador solo recibe el client secret de una sesión; no puede elegir usuario ni destino.
- No se usan claves privadas ni custodia: la wallet del cliente firma; el router (LI.FI o una transferencia directa) entrega a la wallet del comercio.
- Revisa `docs/SECURITY.md` antes de producción.

## Límites y notas

- **Solo bridge:** no hay onramp/fiat. Si el usuario no tiene cripto en una wallet compatible, no puede pagar.
- **LI.FI keyless:** la API pública funciona sin cuenta, pero permite 75 cotizaciones cada 2 horas por IP. Para producción, saca una key gratuita en el LI.FI Partner Portal (sin KYC). No necesitas la cuenta de Relay.
- **Billing vs. router:** Billing no llama a LI.FI ni a Relay. Login, usuarios, facturas, PDFs, enlaces de pago y API funcionan sin claves de router. Lo que depende del router es la cotización del checkout.
- **Fees:** OpenRampKit/Pasarela no cobran comisión propia. LI.FI cobra su fee de ruta (0.25% por defecto) y la red cobra gas; se muestran antes de firmar. La transferencia directa mismo token/red no tiene fee de bridge.
- **Exactitud:** la cotización es `EXACT_OUTPUT`; LI.FI puede entregar unos centavos más por el buffer de la ruta, nunca menos. Si el bridge entregara menos, la factura queda parcial y se revisa.
- **Descentralización:** LI.FI es un agregador no custodial, no una DAO. Las rutas se limitan con `LIFI_ALLOW_BRIDGES` a bridges no custodiales. Si necesitas un único protocolo descentralizado, la alternativa es deBridge DLN, con menos cobertura y un modo exact-output menos maduro.
- **No hay recuperación de claves:** la wallet de liquidación es tuya; si la pierdes, los fondos se pierden.
- **Prueba primero con importes mínimos.**

## Licencia y atribución

- Código de Pasarela/Billing: MIT (ver `billing/LICENSE`).
- OpenRampKit: MIT, upstream <https://github.com/yosriady/openrampkit>. La copia vendorizada conserva su licencia y README en `vendor/openrampkit/`.
- Cambio local en OpenRampKit: `FlowOptions.amountSide` para cotizar por importe de destino (`vendor/openrampkit/packages/client/src/controller.ts` y `packages/web/src/view.ts`). Documentado para que pueda upstreamearse.
