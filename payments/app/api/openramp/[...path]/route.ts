import { getOpenRamp } from '@/lib/openramp'

export const dynamic = 'force-dynamic'
export const runtime = 'nodejs'

export async function GET(request: Request) {
  return getOpenRamp().handle(request)
}

export async function POST(request: Request) {
  return getOpenRamp().handle(request)
}

export async function OPTIONS(request: Request) {
  return getOpenRamp().handle(request)
}
