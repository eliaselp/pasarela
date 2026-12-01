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

export async function POST(request: Request) {
  const secret = process.env.CRON_SECRET || ''
  if (!secret) return NextResponse.json({ error: 'Cron disabled' }, { status: 503 })
  const header = request.headers.get('authorization') || ''
  const token = header.startsWith('Bearer ') ? header.slice(7) : ''
  if (!safeEqual(token, secret)) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  }
  const result = await getOpenRamp().sweep({ limit: 50 })
  return NextResponse.json(result, { headers: { 'Cache-Control': 'no-store' } })
}
