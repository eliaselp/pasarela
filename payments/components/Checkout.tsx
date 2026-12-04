'use client'

import { ConnectButton } from '@rainbow-me/rainbowkit'
import { combineWallets } from '@openrampkit/core'
import type { WalletAdapter } from '@openrampkit/core'
import { OpenRampEmbedded, OpenRampProvider, darkTheme } from '@openrampkit/react'
import { solanaWallet } from '@openrampkit/solana'
import { wagmiWallet } from '@openrampkit/wagmi'
import { useSearchParams } from 'next/navigation'
import { useMemo, useState } from 'react'
import { useAccount } from 'wagmi'
import { SETTLEMENTS, settlementFor } from '@/lib/settlement'
import { wagmiConfig } from '@/lib/wagmi'

export function Checkout() {
  const params = useSearchParams()
  const credential = params.get('c') || ''
  const amount = params.get('amount') || ''
  const invoice = params.get('invoice') || ''
  const networkParam = params.get('network')
  const assetParam = params.get('asset')
  const settlement = settlementFor(networkParam, assetParam) ?? SETTLEMENTS['bsc:USDT']
  const { isConnected } = useAccount()

  const sol = useMemo(() => solanaWallet(), [])
  const [solAddress, setSolAddress] = useState<string>()
  const [solError, setSolError] = useState<string>()
  const [completed, setCompleted] = useState(false)

  const wallet: WalletAdapter | undefined = useMemo(() => {
    if (isConnected && solAddress) return combineWallets(wagmiWallet(wagmiConfig), sol)
    if (isConnected) return wagmiWallet(wagmiConfig)
    if (solAddress) return sol
    return undefined
  }, [isConnected, solAddress, sol])

  async function connectSolana() {
    setSolError(undefined)
    try {
      const address = await sol.connect()
      if (!address) throw new Error('La wallet no devolvió una cuenta.')
      setSolAddress(address)
    } catch (error) {
      setSolError(error instanceof Error ? error.message : 'No se pudo conectar la wallet de Solana.')
    }
  }

  if (!credential || !amount) {
    return (
      <main className="page">
        <div className="wrap">
          <div className="card stack">
            <div className="eyebrow">Checkout</div>
            <h1>Enlace de pago inválido</h1>
            <p className="muted">Falta la credencial de la sesión o el importe. Pide un nuevo link de pago.</p>
          </div>
        </div>
      </main>
    )
  }

  return (
    <main className="page">
      <header className="top">
        <div className="brand">Pasarela <span>·</span> payment<small>Bridge on-chain · liquidación {settlement.symbol}</small></div>
        <div className="row">
          {solAddress ? (
            <span className="pill">Solana: {solAddress.slice(0, 4)}…{solAddress.slice(-4)}</span>
          ) : (
            <button className="ghost" type="button" onClick={() => void connectSolana()}>
              Conectar Solana
            </button>
          )}
          <ConnectButton showBalance={false} chainStatus="icon" accountStatus="address" />
        </div>
      </header>

      <div className="wrap">
        <div className="grid">
          <section className="card stack">
            <div className="eyebrow">Factura {invoice || '—'}</div>
            <h1>Paga desde cualquier wallet</h1>
            <p className="muted">
              Elige la cripto con la que quieres pagar. OpenRampKit cotiza la ruta de bridge y liquida
              exactamente en <strong>{settlement.short}</strong> en tu wallet de liquidación.
            </p>
            <div className="amount">{amount} <span>{settlement.symbol}</span></div>
            <div className="row">
              <span className="pill">Red destino: {settlement.label}</span>
              <span className="pill">Sin comisión de plataforma</span>
              <span className="pill">On-chain</span>
            </div>
            <div className="notice">
              Relay cobra su fee de bridge y la red cobra gas; ambos se muestran en la cotización antes
              de firmar. Pasarela no añade ningún fee propio.
            </div>
            {solError ? <div className="notice warn">{solError}</div> : null}
            {!wallet ? (
              <div className="notice">
                Conecta una wallet EVM con el botón superior o una wallet Solana. Después podrás elegir
                el token y la red de origen.
              </div>
            ) : null}
          </section>

          <section className="card">
            <div className="eyebrow">Pago</div>
            {completed ? (
              <div className="stack">
                <h2>Pago completado</h2>
                <p className="muted">
                  La sesión terminó. Billing recibirá el webhook firmado y actualizará la factura.
                </p>
              </div>
            ) : !wallet ? (
              <div className="stack">
                <h2>Conecta tu wallet</h2>
                <p className="muted">
                  Conecta una wallet EVM o Solana para cotizar el bridge. Después podrás elegir el
                  token y la red de origen.
                </p>
              </div>
            ) : (
              <OpenRampProvider
                key={`${isConnected ? 'evm' : ''}:${solAddress ?? ''}`}
                baseUrl="/api/openramp"
                wallet={wallet}
                theme={darkTheme({ accent: '#34d399' })}
              >
                <OpenRampEmbedded
                  clientSecret={credential}
                  flow={{ amount, amountSide: 'destination' }}
                  messages={{ amountLabel: `${settlement.symbol} a recibir` }}
                  onComplete={() => setCompleted(true)}
                />
              </OpenRampProvider>
            )}
          </section>
        </div>
      </div>

      <footer className="footer">
        Pago no custodial. OpenRampKit no custodia fondos ni claves. La liquidación se envía directamente
        a la wallet configurada por el comercio.
      </footer>
    </main>
  )
}
