# Despliegue

## Requisitos

- Docker Engine + Compose v2.
- Un túnel de Cloudflare con rutas para `billing.<dominio>` y `payment.<dominio>` hacia `http://caddy:80`.
- Los dominios y el token del túnel.

## 1. Preparar el servidor

```bash
git clone <repo> /opt/pasarela
cd /opt/pasarela
cp .env.example .env
chmod 600 .env
```

Rellena `.env` con secretos fuertes. No subas `.env` a Git.

## 2. Configurar Cloudflare Tunnel

El token va en `CLOUDFLARE_TUNNEL_TOKEN`. En el dashboard del túnel, las dos
hostnames deben apuntar a `http://caddy:80` (o al servicio `caddy` en la red de
Docker). No abras 80/443 en el host.

## 3. Levantar

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f payments
```

Comprueba:

```bash
curl -fsS https://payment.<dominio>/api/health
curl -fsS https://billing.<dominio>/healthz
```

## 4. Configurar la liquidación

1. Entra a `https://billing.<dominio>` (solo desde una IP permitida).
2. Ve a **Configuración → OpenRampKit**.
3. Elige una sola pareja: **USDT/USDC · BSC** o **USDT/USDC · Solana**.
4. Pega tu wallet de ese activo/red y guarda.
5. En la misma tarjeta, revisa la **clave de Payment** del usuario y usa **Rotar clave** si necesitas cambiarla.
5. Crea una factura de prueba y abre el enlace público.
6. Comprueba que la cotización aparece y que el destino es tu wallet.

## 5. Operación

- `sweeper` llama cada minuto a `/api/cron`; sin él no se reintentan webhooks ni se refrescan pagos.
- Redis conserva sesiones 7 días; no borres el volumen durante pagos abiertos.
- Billing SQLite está en el volumen `billing_data`; haz backups.
- Revisa `docker compose logs -f billing payments`.

## Backup

```bash
docker run --rm -v pasarela_billing_data:/data:ro -v "$PWD/backups:/backup" alpine \
  tar czf /backup/billing-$(date +%F).tar.gz -C /data .
```

## Actualizar

```bash
git pull
docker compose build
docker compose up -d
```

## Solución de problemas

| Síntoma | Revisa |
|---|---|
| Checkout sin métodos | `LIFI_ENABLED=true`, `RELAY_DIRECT_ONLY=true`, red/dirección de liquidación. |
| 401 en webhook | `OPENRAMP_WEBHOOK_SECRET` igual en ambos servicios; cabeceras Standard Webhooks. |
| 403 en panel | IP fuera de la allowlist de Caddy/Cloudflare. |
| Pagos no avanzan | `sweeper` activo y `CRON_SECRET` correcto. |
| No hay quotes | LI.FI público limita a 75 quotes/2h por IP; configura `LIFI_API_KEY`. Revisa `LIFI_ALLOW_BRIDGES` y `LIFI_DENY_BRIDGES`. |
