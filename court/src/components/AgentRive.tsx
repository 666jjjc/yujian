/**
 * Rive runtime scaffold.
 * Real .riv files need `rive login` + `rive <project> --publish` from rive-src/.
 * Until those exist under src/assets/rive/, CharacterMascot is used.
 */
import { useRive } from '@rive-app/react-canvas'
import type { AgentId } from '../assets/characters'
import { CharacterMascot } from './CharacterMascot'

const RIVE_URLS: Partial<Record<AgentId, string>> = {
  // After publish, copy build/*.riv here and wire paths, e.g.:
  // url: new URL('../assets/rive/url.riv', import.meta.url).href,
}

interface AgentRiveProps {
  id: AgentId
  className?: string
  noticing?: boolean
}

function RivePlayer({
  id,
  src,
  className,
}: {
  id: AgentId
  src: string
  className?: string
}) {
  const { RiveComponent } = useRive({
    src,
    autoplay: true,
  })

  return (
    <div className={`mascot mascot-rive mascot-${id} ${className ?? ''}`}>
      <RiveComponent className="mascot-rive-canvas" />
    </div>
  )
}

export function AgentRive({ id, className, noticing }: AgentRiveProps) {
  const src = RIVE_URLS[id]
  if (!src) {
    return (
      <CharacterMascot id={id} className={className} noticing={noticing} />
    )
  }
  return <RivePlayer id={id} src={src} className={className} />
}
