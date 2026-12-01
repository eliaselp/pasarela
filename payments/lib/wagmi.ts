import { connectorsForWallets } from '@rainbow-me/rainbowkit'
import { injectedWallet, metaMaskWallet, rabbyWallet } from '@rainbow-me/rainbowkit/wallets'
import { createConfig, http } from 'wagmi'
import {
  arbitrum,
  avalanche,
  base,
  bsc,
  linea,
  mainnet,
  optimism,
  polygon,
  scroll,
  zkSync,
} from 'wagmi/chains'

const projectId = process.env.NEXT_PUBLIC_WALLETCONNECT_PROJECT_ID || 'pasarela-browser-wallets'

const connectors = connectorsForWallets(
  [{ groupName: 'Wallets', wallets: [injectedWallet, metaMaskWallet, rabbyWallet] }],
  { appName: 'Pasarela', projectId },
)

export const wagmiConfig = createConfig({
  connectors,
  chains: [mainnet, base, arbitrum, optimism, polygon, bsc, avalanche, linea, scroll, zkSync],
  transports: {
    [mainnet.id]: http(),
    [base.id]: http(),
    [arbitrum.id]: http(),
    [optimism.id]: http(),
    [polygon.id]: http(),
    [bsc.id]: http(process.env.NEXT_PUBLIC_BSC_RPC_URL || 'https://bsc-dataseed1.binance.org'),
    [avalanche.id]: http(),
    [linea.id]: http(),
    [scroll.id]: http(),
    [zkSync.id]: http(),
  },
  ssr: true,
})
