import { Suspense } from 'react'
import { Checkout } from '@/components/Checkout'

export const dynamic = 'force-dynamic'

export default function CheckoutPage() {
  return (
    <Suspense fallback={<main className="wrap"><div className="card">Cargando checkout…</div></main>}>
      <Checkout />
    </Suspense>
  )
}
