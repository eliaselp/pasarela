import type { Metadata } from 'next'

export const dynamic = 'force-dynamic'

export const metadata: Metadata = {
  title: 'Pasarela · Payments',
  description: 'Servicio de checkout on-chain con OpenRampKit y Relay.',
  robots: { index: false, follow: false },
}

export default function Home() {
  const billingUrl =
    process.env.NEXT_PUBLIC_BILLING_URL || 'https://billing.accesscontrol.ink'

  return (
    <main className="page">
      <header className="top">
        <div className="brand">
          Pasarela <span>·</span> payment
          <small>Bridge on-chain · liquidación USDT o USDC</small>
        </div>
        <a className="ghost" href={billingUrl} rel="noreferrer">
          Ir a Billing
        </a>
      </header>

      <div className="wrap">
        <div className="grid">
          <section className="card stack">
            <div className="eyebrow">OpenRampKit</div>
            <h1>Servicio de pagos on-chain</h1>
            <p className="muted">
              Este subdominio procesa el checkout de las facturas de Billing. El cliente paga
              desde su wallet y Relay entrega USDT o USDC en la red de liquidación configurada.
            </p>
            <div className="row">
              <span className="pill">Relay bridge</span>
              <span className="pill">USDT o USDC · BSC o Solana</span>
              <span className="pill">Sin custodia</span>
            </div>
            <div className="notice">
              Para pagar una factura, abre el enlace <span className="mono">/checkout</span> que
              genera Billing. Si llegaste aquí directamente, entra a Billing y usa el enlace de tu
              factura.
            </div>
            <div className="row">
              <a className="ghost" href={billingUrl} rel="noreferrer">
                Abrir Billing
              </a>
              <a className="ghost" href="/api/health" rel="noreferrer">
                Estado del servicio
              </a>
            </div>
          </section>

          <aside className="card stack">
            <div className="eyebrow">Flujo</div>
            <ol className="muted small">
              <li>Billing crea la sesión de pago con el importe exacto.</li>
              <li>El cliente conecta una wallet EVM o Solana.</li>
              <li>OpenRampKit cotiza el bridge y muestra el fee antes de firmar.</li>
              <li>Relay liquida USDT o USDC en la wallet del comercio.</li>
              <li>Billing recibe el webhook firmado y marca la factura pagada.</li>
            </ol>
            <p className="small muted mb-0">
              No hay onramp fiat en este despliegue. Solo se aceptan cripto desde wallet.
            </p>
          </aside>
        </div>
      </div>

      <footer className="footer">
        OpenRampKit · Relay · USDT-USDC. Los pagos on-chain son finales.
      </footer>
    </main>
  )
}
