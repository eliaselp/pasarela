export type SettlementNetwork = 'bsc' | 'solana'

export type SettlementInfo = {
  key: SettlementNetwork
  label: string
  short: string
  chain: string
  token: string
  symbol: 'USDT'
  decimals: number
  addressPattern: RegExp
}

export const SETTLEMENTS: Record<SettlementNetwork, SettlementInfo> = {
  bsc: {
    key: 'bsc',
    label: 'USDT · BNB Smart Chain (BEP-20)',
    short: 'USDT · BSC',
    chain: 'eip155:56',
    token: '0x55d398326f99059fF775485246999027B3197955',
    symbol: 'USDT',
    decimals: 18,
    addressPattern: /^0x[a-fA-F0-9]{40}$/,
  },
  solana: {
    key: 'solana',
    label: 'USDT · Solana (SPL)',
    short: 'USDT · Solana',
    chain: 'solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp',
    token: 'Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB',
    symbol: 'USDT',
    decimals: 6,
    addressPattern: /^[1-9A-HJ-NP-Za-km-z]{32,44}$/,
  },
}

export function isSettlementNetwork(value: unknown): value is SettlementNetwork {
  return value === 'bsc' || value === 'solana'
}

export function settlementFor(value: unknown): SettlementInfo | undefined {
  return isSettlementNetwork(value) ? SETTLEMENTS[value] : undefined
}

export function isValidSettlementAddress(network: SettlementNetwork, address: string): boolean {
  const info = SETTLEMENTS[network]
  if (!address || address.toLowerCase() === '0x0000000000000000000000000000000000000000') return false
  return info.addressPattern.test(address)
}
