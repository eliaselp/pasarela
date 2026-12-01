import { redirect } from 'next/navigation'

export default function Home() {
  redirect(process.env.NEXT_PUBLIC_BILLING_URL || 'https://billing.accesscontrol.ink')
}
