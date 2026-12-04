export type SettlementNetwork = 'bsc' | 'solana'
export type SettlementAsset = 'USDT' | 'USDC'
export type SettlementOption = `${SettlementNetwork}:${SettlementAsset}`

export type SettlementInfo = {
  key: SettlementOption
  network: SettlementNetwork
  asset: SettlementAsset
  label: string
  short: string
  chain: string
  token: string
  symbol: SettlementAsset
  decimals: number
  addressPattern: RegExp
}

export const SETTLEMENTS: Record<SettlementOption, SettlementInfo> = {
  'bsc:USDT': {
    key: 'bsc:USDT',
    network: 'bsc',
    asset: 'USDT',
    label: 'USDT · BNB Smart Chain (BEP-20)',
    short: 'USDT · BSC',
    chain: 'eip155:56',
    token: '0x55d398326f99059fF775485246999027B3197955',
    symbol: 'USDT',
    decimals: 18,
    addressPattern: /^0x[a-fA-F0-9]{40}$/,
  },
  'bsc:USDC': {
    key: 'bsc:USDC',
    network: 'bsc',
    asset: 'USDC',
    label: 'USDC · BNB Smart Chain (BEP-20)',
    short: 'USDC · BSC',
    chain: 'eip155:56',
    token: '0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d',
    symbol: 'USDC',
    decimals: 18,
    addressPattern: /^0x[a-fA-F0-9]{40}$/,
  },
  'solana:USDT': {
    key: 'solana:USDT',
    network: 'solana',
    asset: 'USDT',
    label: 'USDT · Solana (SPL)',
    short: 'USDT · Solana',
    chain: 'solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp',
    token: 'Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB',
    symbol: 'USDT',
    decimals: 6,
    addressPattern: /^[1-9A-HJ-NP-Za-km-z]{32,44}$/,
  },
  'solana:USDC': {
    key: 'solana:USDC',
    network: 'solana',
    asset: 'USDC',
    label: 'USDC · Solana (SPL)',
    short: 'USDC · Solana',
    chain: 'solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp',
    token: 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v',
    symbol: 'USDC',
    decimals: 6,
    addressPattern: /^[1-9A-HJ-NP-Za-km-z]{32,44}$/,
  },
}

export const SETTLEMENT_OPTIONS = Object.values(SETTLEMENTS)

export function isSettlementNetwork(value: unknown): value is SettlementNetwork {
  return value === 'bsc' || value === 'solana'
}

export function isSettlementAsset(value: unknown): value is SettlementAsset {
  return value === 'USDT' || value === 'USDC'
}

export function settlementFor(network: unknown, asset: unknown): SettlementInfo | undefined {
  if (!isSettlementNetwork(network) || !isSettlementAsset(asset)) return undefined
  return SETTLEMENTS[`${network}:${asset}`]
}

export function isValidSettlementAddress(network: SettlementNetwork, address: string): boolean {
  const info = Object.values(SETTLEMENTS).find((item) => item.network === network)
  if (!info || !address) return false
  if (network === 'bsc' && address.toLowerCase() === '0x0000000000000000000000000000000000000000') {
    return false
  }
  return info.addressPattern.test(address)
}
