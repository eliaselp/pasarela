import { lifi } from '@openrampkit/adapter-lifi'
import { mockAdapter } from '@openrampkit/adapter-mock'
import { relay } from '@openrampkit/adapter-relay'
import { SOLANA_MAINNET } from '@openrampkit/core'
import {
  createOpenRamp,
  fromNodeRedis,
  memoryStore,
  redisStore,
} from '@openrampkit/server'
import { getRedis } from './redis'

const PUBLIC_ORIGIN = (process.env.PAY_PUBLIC_URL || 'https://payment.accesscontrol.ink').replace(/\/$/, '')
const BASE_URL = `${PUBLIC_ORIGIN}/api/openramp`
const MODE = (process.env.OPENRAMP_MODE || 'live').toLowerCase()
const IS_MOCK = MODE === 'mock'

const rpcUrls: Record<string, string> = {
  'eip155:1': process.env.ETH_RPC_URL || 'https://ethereum-rpc.publicnode.com',
  'eip155:56': process.env.BSC_RPC_URL || 'https://bsc-dataseed1.binance.org',
  'eip155:8453': process.env.BASE_RPC_URL || 'https://mainnet.base.org',
  'eip155:42161': process.env.ARBITRUM_RPC_URL || 'https://arb1.arbitrum.io/rpc',
  'eip155:10': process.env.OPTIMISM_RPC_URL || 'https://mainnet.optimism.io',
  'eip155:137': process.env.POLYGON_RPC_URL || 'https://polygon-rpc.com',
  [SOLANA_MAINNET]: process.env.SOLANA_RPC_URL || 'https://api.mainnet-beta.solana.com',
}

function buildAdapters() {
  if (IS_MOCK) return [mockAdapter({ crypto: true, bridge: true })]

  const adapters = []
  const relayEnabled = (process.env.RELAY_ENABLED || 'true') !== 'false'
  const lifiEnabled = (process.env.LIFI_ENABLED || 'false') === 'true'
  const list = (value: string | undefined): string[] =>
    (value || '').split(',').map((v) => v.trim()).filter(Boolean)

  if (relayEnabled) {
    adapters.push(
      relay({
        ...(process.env.RELAY_API_KEY ? { apiKey: process.env.RELAY_API_KEY } : {}),
        ...(process.env.RELAY_DIRECT_ONLY === 'true' ? { directOnly: true } : {}),
        rpcUrls,
        slippageBps: Number(process.env.RELAY_SLIPPAGE_BPS || '50'),
      }),
    )
  }
  if (lifiEnabled) {
    const allowBridges = list(process.env.LIFI_ALLOW_BRIDGES)
    const denyBridges = list(process.env.LIFI_DENY_BRIDGES)
    const preferBridges = list(process.env.LIFI_PREFER_BRIDGES)
    adapters.push(
      lifi({
        ...(process.env.LIFI_API_KEY ? { apiKey: process.env.LIFI_API_KEY } : {}),
        integrator: process.env.LIFI_INTEGRATOR || 'pasarela',
        order: 'CHEAPEST',
        slippageBps: Number(process.env.LIFI_SLIPPAGE_BPS || '50'),
        ...(allowBridges.length ? { allowBridges } : {}),
        ...(denyBridges.length ? { denyBridges } : {}),
        ...(preferBridges.length ? { preferBridges } : {}),
        rpcUrls,
        verifyOnChain: true,
      }),
    )
  }
  if (adapters.length === 0) {
    throw new Error('No hay adaptadores de bridge activos: activa Relay o LI.FI.')
  }
  return adapters
}

function buildStore() {
  const url = process.env.REDIS_URL
  if (!url) {
    if (process.env.NODE_ENV === 'production') {
      throw new Error('REDIS_URL es obligatorio en producción para el store de OpenRampKit.')
    }
    return memoryStore()
  }
  const client = getRedis() as unknown as Parameters<typeof fromNodeRedis>[0]
  return redisStore(fromNodeRedis(client), {
    prefix: 'pasarela:',
    sessionTtlSec: 7 * 24 * 3600,
  })
}

const relayEnabled = !IS_MOCK && (process.env.RELAY_ENABLED || 'true') !== 'false'
const lifiEnabled = !IS_MOCK && (process.env.LIFI_ENABLED || 'false') === 'true'

export const adapterIds = IS_MOCK
  ? ['mock']
  : [...(relayEnabled ? ['relay'] : []), ...(lifiEnabled ? ['lifi'] : [])]

let cached: ReturnType<typeof createOpenRamp> | undefined

export function getOpenRamp(): ReturnType<typeof createOpenRamp> {
  if (cached) return cached

  const secret = process.env.OPENRAMP_SECRET || ''
  if (secret.length < 32) {
    throw new Error('OPENRAMP_SECRET debe tener al menos 32 caracteres.')
  }
  const webhookUrl = process.env.BILLING_WEBHOOK_URL
  const webhookSecret = process.env.OPENRAMP_WEBHOOK_SECRET
  if (process.env.NODE_ENV === 'production' && (!webhookUrl || !webhookSecret)) {
    throw new Error('BILLING_WEBHOOK_URL y OPENRAMP_WEBHOOK_SECRET son obligatorios en producción.')
  }
  if (process.env.NODE_ENV === 'production' && (process.env.OPENRAMP_MASTER_KEY || '').length < 32) {
    throw new Error('OPENRAMP_MASTER_KEY debe tener al menos 32 caracteres en producción.')
  }

  const adapters = buildAdapters()

  cached = createOpenRamp({
    secret,
    baseUrl: BASE_URL,
    store: buildStore(),
    adapters,
    livemode: !IS_MOCK,
    policy: {
      // Solo bridge desde wallet: una pierna (wallet) que hace swap/bridge al destino.
      maxLegs: 1,
      outputToleranceBps: 100,
    },
    ...(webhookUrl && webhookSecret
      ? { webhooks: { url: webhookUrl, secret: webhookSecret, retryHours: 72, maxAttempts: 30 } }
      : {}),
    ...(process.env.OPENRAMP_TASKS_TOKEN ? { tasksToken: process.env.OPENRAMP_TASKS_TOKEN } : {}),
    // No usamos la página de pay-link integrada: el checkout es nuestra UI con
    // wallets EVM + Solana y el importe exacto en USDT.
    payPage: false,
    telemetry: {
      onMetric(name, value, tags) {
        // Sin datos sensibles: solo nombres de métricas y valores.
        console.info('[payments:metric]', name, value, tags ?? {})
      },
    },
  })
  return cached
}

export const isMockMode = IS_MOCK
export const publicOrigin = PUBLIC_ORIGIN
