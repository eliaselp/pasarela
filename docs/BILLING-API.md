# API de Billing

Base URL:

```text
https://billing.accesscontrol.ink/api/v1
```

La API JSON permite crear y consultar facturas y generar links de pago. Cada
usuario de Billing tiene su propia API key; todas las facturas, links y claves
de Payment quedan aislados por usuario.

## Autenticación

Envía la API key del usuario en la cabecera:

```http
X-API-Key: <api-key>
```

La clave de esta API se genera al crear el usuario (desde **Billing → Usuarios**, superadministrador) y solo se muestra completa una vez. No es la clave de Payment: esa se rota en **Configuración → OpenRampKit**. La app key de Payment es server-to-server y no se expone.

Sin clave o con una clave inválida:

```json
{"detail":"API key inválida."}
```

con estado `401`.

## Aislamiento

- La API key resuelve un `user_id`; todas las consultas filtran por ese usuario.
- Una factura de otro usuario responde `404`, no `403`, para no filtrar su
  existencia.
- Cada usuario tiene su propia app key de Payment (`ork_...`) y su propio
  tenant. Payment rechaza sesiones de otro tenant.
- Rotar la clave de Payment invalida la anterior de inmediato.

## Salud

```http
GET /health
```

No requiere autenticación. Respuesta:

```json
{"ok":true}
```

## Crear factura

```http
POST /invoices
Content-Type: application/json
X-API-Key: <api-key>
```

```json
{
  "customer_name": "ACME S.A.",
  "customer_email": "pagos@acme.example",
  "customer_phone": "+15550100",
  "description": "Servicios de octubre",
  "notes": "Gracias por su compra.",
  "items": [
    {"description": "Consultoría", "quantity": 2, "unit_price": 50.00}
  ],
  "tax_rate": 0,
  "due_date": "2026-12-31",
  "external_id": "order-123",
  "send_email": false
}
```

- `items[].unit_price` está en USD.
- `tax_rate` es un porcentaje (`0` a `100`).
- `external_id` es idempotente por usuario: repetir la misma petición devuelve
  la misma factura. No puede repetirse en otro usuario.
- `send_email` intenta enviar la factura por SMTP; si falla, la factura se crea
  igualmente y el error se devuelve en `email_error`.

Respuesta `201`:

```json
{
  "number": "INV-2026-00001",
  "external_id": "order-123",
  "status": "open",
  "customer": {
    "name": "ACME S.A.",
    "email": "pagos@acme.example",
    "phone": "+15550100"
  },
  "currency": "USD",
  "subtotal_usd": "100.00",
  "tax_rate_percent": "0.00",
  "tax_usd": "0.00",
  "total_usd": "100.00",
  "paid_usd": "0.00",
  "issue_date": "2026-12-03",
  "due_date": "2026-12-31",
  "payment": {
    "reference_id": "ors_...",
    "checkout_url": "https://payment.accesscontrol.ink/checkout?c=...",
    "state": "OPEN"
  },
  "urls": {
    "public": "https://billing.accesscontrol.ink/i/...",
    "pdf": "https://billing.accesscontrol.ink/i/.../pdf"
  },
  "items": [
    {
      "description": "Consultoría",
      "quantity": "2.000",
      "unit_price_usd": "50.00",
      "line_total_usd": "100.00"
    }
  ]
}
```

`checkout_url` contiene el client secret de **una** sesión. Trátalo como un
secreto de pago: no lo publiques en logs ni en analítica.

## Consultar factura

```http
GET /invoices/{number}
X-API-Key: <api-key>
```

Devuelve el mismo objeto que la creación. Úsalo para polling de estado o para
reconciliación.

## Generar un link nuevo

```http
POST /invoices/{number}/link?force_new=true
X-API-Key: <api-key>
```

Genera una sesión nueva de Payment y devuelve:

```json
{
  "number": "INV-2026-00001",
  "reference_id": "ors_...",
  "checkout_url": "https://payment.accesscontrol.ink/checkout?c=...",
  "expires_at": "2026-12-10T18:00:00+00:00"
}
```

`force_new=false` reutiliza un intento abierto si todavía es válido.

## Sincronizar estado

```http
POST /invoices/{number}/refresh
X-API-Key: <api-key>
```

Consulta el estado actual en Payment y actualiza la factura. Devuelve la factura
actualizada. Si Payment no responde, `502`.

## PDF

```http
GET /invoices/{number}/pdf
X-API-Key: <api-key>
```

Devuelve `application/pdf` con `Content-Disposition: attachment`.

## Códigos de error

| Estado | Significado |
|---|---|
| `400` | Datos inválidos, factura anulada, importe fuera de límites o error de negocio. |
| `401` | API key ausente o inválida. |
| `404` | Factura inexistente o de otro usuario. |
| `502` | Payment/Relay no disponible al generar o consultar el link. |
| `503` | Payment no configurado para esa cuenta (falta liquidación o clave). |

Formato:

```json
{"detail":"Mensaje seguro para el cliente"}
```

## Webhooks y estado

Billing recibe los webhooks firmados de Payment de forma interna y actualiza la
factura. **Billing no envía webhooks salientes a tus sistemas en esta versión.**
Para integrar, consulta `GET /invoices/{number}` periódicamente o usa el estado
público `GET /i/{token}/status` de la factura.

## Rotación de la app key de Payment

No se hace por esta API. Cada usuario la rota desde:

**Billing → Configuración → OpenRampKit → Rotar clave de Payment**

La clave nueva se muestra una sola vez. La anterior se revoca en Payment al
mismo tiempo. La rotación no cambia las facturas ni los links ya generados.

## Límites operativos

- Importe mínimo de factura: USD 1.00.
- Importe máximo: USD 1,000,000.
- Hasta 50 líneas por factura.
- La sesión de checkout dura hasta 7 días, según `invoice_link_ttl_days`.
- Los pagos on-chain son finales; los reembolsos se gestionan manualmente.
