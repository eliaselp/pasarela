import { NextResponse } from 'next/server'
import { adapterIds, isMockMode } from '@/lib/openramp'

export const dynamic = 'force-dynamic'
export const runtime = 'nodejs'

export function GET() {
  return NextResponse.json(
    {
      ok: true,
      service: 'pasarela-payments',
      mode: isMockMode ? 'mock' : 'live',
      adapters: adapterIds,
    },
    { headers: { 'Cache-Control': 'no-store' } },
  )
}
