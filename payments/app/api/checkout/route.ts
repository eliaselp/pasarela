import { timingSafeEqual } from 'node:crypto'
import { NextResponse } from 'next/server'
import { getOpenRamp, publicOrigin } from '@/lib/openramp'
import {
  isSettlementNetwork,
  isValidSettlementAddress,
  SETTLEMENTS,
  type SettlementNetwork,
} from '@/lib/settlement'

export const dynamic = 'force-dynamic'
export const runtime = 'nodejs'

type CheckoutBody = {
  invoiceId?: unknown
  amount?: unknown
  email?: unknown
  settlementNetwork?: unknown
  settlementAddress?: unknown
  ttlMinutes?: unknown
  metadata?: unknown
}

function safeEqual(a: string, b: string): boolean {
  const left = Buffer.from(a)
  const right = Buffer.from(b)
  return left.length === right.length && timingSafeEqual(left, right)
}

function appKeyOk(request: Request): boolean {
  const expected = process.env.OPENRAMP_APP_KEY || ''
  if (!expected) return false
  const provided = request.headers.get('x-app-key') || ''
  return safeEqual(provided, expected)
}

function cleanMetadata(value: unknown, invoiceId: string): Record<string, string> {
  const out: Record<string, string> = { invoiceId, source: 'billing' }
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    for (const [key, raw] of Object.entries(value as Record<string, unknown>)) {
      if (Object.keys(out).length >= 40) break
      if (!/^[A-Za-z0-9_.:-]{1,40}$/.test(key)) continue
      if (typeof raw !== 'string' && typeof raw !== 'number' && typeof raw !== 'boolean') continue
      out[key] = String(raw).slice(0, 500)
    }
  }
  return out
}

export async function POST(request: Request) {
  if (!appKeyOk(request)) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  }

  let body: CheckoutBody
  try {
    body = (await request.json()) as CheckoutBody
  } catch {
    return NextResponse.json({ error: 'Invalid JSON' }, { status: 400 })
  }

  const invoiceId = typeof body.invoiceId === 'string' ? body.invoiceId.trim() : ''
  if (!invoiceId || invoiceId.length > 120) {
    return NextResponse.json({ error: 'invoiceId is required' }, { status: 400 })
  }

  const amount = typeof body.amount === 'string' ? body.amount.trim() : String(body.amount ?? '')
  if (!/^\d+(\.\d{1,18})?$/.test(amount) || Number(amount) <= 0) {
    return NextResponse.json({ error: 'amount must be a positive decimal' }, { status: 400 })
  }
  if (Number(amount) > 1_000_000) {
    return NextResponse.json({ error: 'amount is too large' }, { status: 400 })
  }

  if (!isSettlementNetwork(body.settlementNetwork)) {
    return NextResponse.json({ error: 'settlementNetwork must be bsc or solana' }, { status: 400 })
  }
  const network: SettlementNetwork = body.settlementNetwork
  const settlement = SETTLEMENTS[network]
  const settlementAddress =
    typeof body.settlementAddress === 'string' ? body.settlementAddress.trim() : ''
  if (!isValidSettlementAddress(network, settlementAddress)) {
    return NextResponse.json(
      { error: `settlementAddress is not a valid ${settlement.short} address` },
      { status: 400 },
    )
  }

  const ttlRaw = Number(body.ttlMinutes ?? 10080)
  const ttlMinutes = Number.isFinite(ttlRaw)
    ? Math.min(10080, Math.max(30, Math.floor(ttlRaw)))
    : 10080

  const email = typeof body.email === 'string' ? body.email.trim().slice(0, 254) : undefined
  const metadata = cleanMetadata(body.metadata, invoiceId)

  try {
    const session = await getOpenRamp().sessions.create({
      userId: `billing:${invoiceId}`.slice(0, 256),
      country: process.env.OPENRAMP_COUNTRY || 'US',
      locale: 'es',
      ...(email ? { email } : {}),
      destination: {
        type: 'crypto',
        chain: settlement.chain,
        token: settlement.token,
        symbol: settlement.symbol,
        decimals: settlement.decimals,
        address: settlementAddress,
      },
      amountBounds: { min: amount, max: amount, currency: settlement.symbol },
      allowedMethods: ['wallet'],
      ttlMinutes,
      metadata,
    })

    const checkout = new URL('/checkout', publicOrigin)
    checkout.searchParams.set('c', session.clientSecret)
    checkout.searchParams.set('amount', amount)
    checkout.searchParams.set('invoice', invoiceId)
    checkout.searchParams.set('network', network)

    return NextResponse.json({
      sessionId: session.id,
      checkoutUrl: checkout.toString(),
      amount,
      network,
      currency: settlement.symbol,
      expiresAt: session.expiresAt,
    })
  } catch (error) {
    console.error('[checkout] create failed', error instanceof Error ? error.message : 'unknown')
    return NextResponse.json(
      { error: 'No se pudo crear la sesión de pago. Intenta de nuevo.' },
      { status: 502 },
    )
  }
}
