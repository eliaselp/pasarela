# Aviso de terceros

Pasarela incluye una copia vendorizada de OpenRampKit, proyecto de código abierto
bajo licencia MIT:

- Upstream: https://github.com/yosriady/openrampkit
- Copyright: OpenRampKit contributors
- Licencia: MIT (ver `vendor/openrampkit/LICENSE`)

La copia se basa en el commit `824b8b263f0f0ec7c402c0511d84533daa19074d` y añade
un cambio local mínimo para permitir cotizar por importe de destino
(`amountSide: 'destination'`). El resto del código de OpenRampKit conserva su
licencia original.

Billing es código propio de Pasarela, licenciado MIT (ver `billing/LICENSE`).
