# Seguridad

## Secretos

Viven solo en `.env` del servidor (modo 600), nunca en Git:

- `OPENRAMP_SECRET`: firma las sesiones y URLs. 32+ caracteres.
- `OPENRAMP_APP_KEY` / `OPENRAMP_API_KEY`: autenticación Billing → Payments.
- `OPENRAMP_WEBHOOK_SECRET`: Standard Webhooks, `whsec_` + base64.
- `REDIS_PASSWORD`: Redis.
- `CRON_SECRET`: sweeper.
- `RELAY_API_KEY`: opcional pero recomendado.
- `SECRET_KEY`, `ADMIN_PASSWORD_HASH`, `BILLING_API_KEY`: Billing.

Genera con `openssl rand -hex 32` / `openssl rand -base64 32`. No reutilices valores.

## Controles implementados

- Billing no expone el panel admin a Internet: Caddy solo permite las IPs de Cloudflare configuradas.
- `/api/checkout` y `/api/cron` están bloqueados en el host público de Payments; solo se usan por la red interna.
- El webhook de Payments se verifica con HMAC-SHA256 sobre `id.timestamp.body`; tolerancia de 5 minutos.
- Deduplicación por `webhook-id`/`event.id` y por `session.id` al acreditar.
- El destino y el importe los fija Billing; el navegador no puede cambiarlos.
- OpenRampKit valida direcciones, URLs de superficies, cuerpos y límites.
- Redis tiene contraseña y vive en una red interna.
- No se guardan claves privadas de wallets. El cliente firma; Relay entrega a la dirección del comercio.

## Responsabilidades del operador

1. Configura la wallet de liquidación correcta; verifica la red (BSC vs Solana) y la dirección.
2. Usa una `RELAY_API_KEY` de producción.
3. Rota secretos si sospechas exposición.
4. Revisa los logs de `webhook moved to dead letter`, `sweep` y `checkout`.
5. Prueba con importes mínimos antes de facturar importes altos.
6. Mantén el servidor y las imágenes actualizadas.
7. No publiques `.env`, dumps de SQLite ni logs con cabeceras.

## Limitaciones

- Relay keyless puede dejar de funcionar; configura API key.
- Un bridge puede tardar; el sweeper sigue el estado y reintenta webhooks.
- Si el bridge entrega menos del mínimo, la factura queda parcial; revisa manualmente.
- Los pagos on-chain son finales; no hay reembolso automático.
