import { timingSafeEqual } from 'node:crypto'
import { NextResponse } from 'next/server'
import { getOpenRamp } from '@/lib/openramp'

export const dynamic = 'force-dynamic'
export const runtime = 'nodejs'

function safeEqual(a: string, b: string): boolean {
  const left = Buffer.from(a)
  const right = Buffer.from(b)
  return left.length === right.length && timingSafeEqual(left, right)
}

function appKeyOk(request: Request): boolean {
  const expected = process.env.OPENRAMP_APP_KEY || ''
  if (!expected) return false
  return safeEqual(request.headers.get('x-app-key') || '', expected)
}

export async function GET(request: Request, ctx: { params: Promise<{ id: string }> }) {
  if (!appKeyOk(request)) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  }
  const { id } = await ctx.params
  const session = await getOpenRamp().sessions.retrieve(id)
  if (!session) return NextResponse.json({ error: 'Not found' }, { status: 404 })

  const result = session.result
  const output = result?.output
  const received =
    output && output.asset.kind === 'crypto' && output.asset.symbol?.toUpperCase() === 'USDT'
      ? output.value
      : result?.input?.value

  return NextResponse.json(
    {
      sessionId: session.id,
      status: session.status,
      stepState: session.step.state,
      amount: session.amountBounds?.max ?? null,
      received: received ?? null,
      receivedConfirmed: Boolean(result?.outputConfirmed),
      currency: output?.asset.kind === 'crypto' ? output.asset.symbol ?? null : null,
      delivery: result?.delivery ?? null,
      transactions:
        result?.transactions?.map((tx) => ({
          hash: tx.hash,
          role: tx.role,
          chain: tx.chain,
          explorerUrl: tx.explorerUrl,
        })) ?? [],
      expiresAt: session.expiresAt,
    },
    { headers: { 'Cache-Control': 'no-store' } },
  )
}
