import { Link } from 'react-router-dom'
import { Logo } from './Logo'

export function SiteHeader() {
  return (
    <header className="site-header">
      <Link to="/" className="brand">
        <Logo size={28} />
        <span className="brand-name">AI Security Court</span>
      </Link>
      <nav>
        <a className="nav-link" href="#about">
          About
        </a>
      </nav>
    </header>
  )
}
