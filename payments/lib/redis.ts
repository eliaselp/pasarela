import { Redis } from 'ioredis'

let client: Redis | undefined

/** Una sola conexión Redis para el store de OpenRampKit y el registro de tenants. */
export function getRedis(): Redis {
  const url = process.env.REDIS_URL
  if (!url) throw new Error('REDIS_URL es obligatorio para el registro de tenants.')
  if (!client) client = new Redis(url, { maxRetriesPerRequest: 20 })
  return client
}
