import { Link } from 'react-router-dom'
import { Logo } from '../components/common/Logo.tsx'

export function PlaceholderPage({ title, description }: { title: string; description: string }) {
  return (
    <main className="grid min-h-svh place-items-center bg-paper px-4 text-ink-soft">
      <div className="w-full max-w-lg rounded-3xl border border-line bg-white p-8 shadow-sm">
        <Logo />
        <p className="eyebrow mt-8 text-teal">Placeholder</p>
        <h1 className="mt-2 font-display text-4xl font-bold tracking-tight">{title}</h1>
        <p className="mt-3 text-muted">{description}</p>
        <Link to="/" className="mt-6 inline-flex rounded-xl bg-teal px-4 py-2.5 font-semibold text-white hover:bg-teal-deep">Back home</Link>
      </div>
    </main>
  )
}
