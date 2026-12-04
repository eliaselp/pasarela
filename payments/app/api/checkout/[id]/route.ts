import { NextResponse } from 'next/server'
import { getOpenRamp } from '@/lib/openramp'
import { tenantForApiKey } from '@/lib/tenant'

export const dynamic = 'force-dynamic'
export const runtime = 'nodejs'

export async function GET(request: Request, ctx: { params: Promise<{ id: string }> }) {
  const tenantId = await tenantForApiKey(request.headers.get('x-app-key') || '')
  if (!tenantId) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  }
  const { id } = await ctx.params
  const session = await getOpenRamp().sessions.retrieve(id)
  if (!session || session.userId !== `billing:${tenantId}`) {
    return NextResponse.json({ error: 'Not found' }, { status: 404 })
  }

  const result = session.result
  const output = result?.output
  const received =
    output && output.asset.kind === 'crypto' && ['USDT', 'USDC'].includes((output.asset.symbol || '').toUpperCase())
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
