import { timingSafeEqual } from 'node:crypto'
import { NextResponse } from 'next/server'
import { tenantKeyMatches } from '@/lib/tenant'

export const dynamic = 'force-dynamic'
export const runtime = 'nodejs'

function safeEqual(a: string, b: string): boolean {
  const left = Buffer.from(a)
  const right = Buffer.from(b)
  return left.length === right.length && timingSafeEqual(left, right)
}

function masterOk(request: Request): boolean {
  const expected = process.env.OPENRAMP_MASTER_KEY || ''
  if (!expected) return false
  const header = request.headers.get('authorization') || ''
  return safeEqual(header.startsWith('Bearer ') ? header.slice(7) : '', expected)
}

export async function POST(request: Request) {
  if (!masterOk(request)) return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  let body: { tenantId?: unknown; apiKey?: unknown }
  try {
    body = (await request.json()) as { tenantId?: unknown; apiKey?: unknown }
  } catch {
    return NextResponse.json({ error: 'Invalid JSON' }, { status: 400 })
  }
  const tenantId = typeof body.tenantId === 'string' ? body.tenantId.trim() : ''
  const apiKey = typeof body.apiKey === 'string' ? body.apiKey : ''
  if (!/^[A-Za-z0-9_.:-]{1,120}$/.test(tenantId) || !apiKey) {
    return NextResponse.json({ error: 'tenantId and apiKey are required' }, { status: 400 })
  }
  const valid = await tenantKeyMatches(tenantId, apiKey)
  return NextResponse.json({ valid }, { status: valid ? 200 : 404, headers: { 'Cache-Control': 'no-store' } })
}
