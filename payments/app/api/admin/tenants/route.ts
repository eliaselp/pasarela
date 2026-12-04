import { timingSafeEqual } from 'node:crypto'
import { NextResponse } from 'next/server'
import { rotateTenantKey, tenantKeyStatus } from '@/lib/tenant'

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
  const token = header.startsWith('Bearer ') ? header.slice(7) : ''
  return safeEqual(token, expected)
}

function cleanTenantId(value: unknown): string | null {
  const tenantId = typeof value === 'string' ? value.trim() : ''
  return /^[A-Za-z0-9_.:-]{1,120}$/.test(tenantId) ? tenantId : null
}

export async function GET(request: Request) {
  if (!masterOk(request)) return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  const tenantId = cleanTenantId(new URL(request.url).searchParams.get('tenantId'))
  if (!tenantId) return NextResponse.json({ error: 'tenantId is required' }, { status: 400 })
  return NextResponse.json(await tenantKeyStatus(tenantId), { headers: { 'Cache-Control': 'no-store' } })
}

export async function POST(request: Request) {
  if (!masterOk(request)) return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  let body: { tenantId?: unknown }
  try {
    body = (await request.json()) as { tenantId?: unknown }
  } catch {
    return NextResponse.json({ error: 'Invalid JSON' }, { status: 400 })
  }
  const tenantId = cleanTenantId(body.tenantId)
  if (!tenantId) return NextResponse.json({ error: 'tenantId is required' }, { status: 400 })
  const result = await rotateTenantKey(tenantId)
  return NextResponse.json(
    { tenantId, apiKey: result.apiKey, rotatedAt: result.rotatedAt },
    { status: 201, headers: { 'Cache-Control': 'no-store' } },
  )
}
