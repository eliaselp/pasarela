import { createHash, randomBytes } from 'node:crypto'
import { getRedis } from './redis'

const PREFIX = 'pasarela:tenant:'

export function hashTenantKey(key: string): string {
  return createHash('sha256').update(key, 'utf8').digest('hex')
}

/** Tenant Billing propietario de una app key, o null si la clave no está registrada. */
export async function tenantForApiKey(key: string): Promise<string | null> {
  if (!key || key.length < 16) return null
  const redis = getRedis()
  const tenantId = await redis.get(`${PREFIX}key:${hashTenantKey(key)}`)
  return tenantId && /^[A-Za-z0-9_.:-]{1,120}$/.test(tenantId) ? tenantId : null
}

export type TenantKeyStatus = {
  tenantId: string
  configured: boolean
  rotatedAt?: string
}

export async function tenantKeyStatus(tenantId: string): Promise<TenantKeyStatus> {
  const redis = getRedis()
  const [hash, rotatedAt] = await redis.mget(`${PREFIX}${tenantId}:hash`, `${PREFIX}${tenantId}:rotatedAt`)
  return { tenantId, configured: Boolean(hash), ...(rotatedAt ? { rotatedAt } : {}) }
}

/** Genera una clave nueva, la registra y revoca la anterior del mismo tenant. */
export async function rotateTenantKey(tenantId: string): Promise<{ apiKey: string; rotatedAt: string }> {
  const redis = getRedis()
  const apiKey = `ork_${randomBytes(32).toString('base64url')}`
  const hash = hashTenantKey(apiKey)
  const oldHash = await redis.get(`${PREFIX}${tenantId}:hash`)
  const rotatedAt = new Date().toISOString()
  const multi = redis.multi()
  multi.set(`${PREFIX}key:${hash}`, tenantId)
  multi.set(`${PREFIX}${tenantId}:hash`, hash)
  multi.set(`${PREFIX}${tenantId}:rotatedAt`, rotatedAt)
  if (oldHash && oldHash !== hash) multi.del(`${PREFIX}key:${oldHash}`)
  await multi.exec()
  return { apiKey, rotatedAt }
}

export async function tenantKeyMatches(tenantId: string, apiKey: string): Promise<boolean> {
  if (!apiKey) return false
  const redis = getRedis()
  const hash = await redis.get(`${PREFIX}${tenantId}:hash`)
  return Boolean(hash) && hash === hashTenantKey(apiKey)
}
