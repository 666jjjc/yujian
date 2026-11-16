import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { courtLayout } from '../../assets/court/assets'
import type { SpeechBeat } from '../../data/hearing'

export function SpeechBubble({ line }: { line: SpeechBeat | null }) {
  const reduced = useReducedMotion()
  const speaker = line && line.speaker !== 'court' ? line.speaker : 'judge'
  const anchor = courtLayout.anchors[speaker] ?? courtLayout.anchors.judge

  return (
    <AnimatePresence>
      {line ? (
        <motion.div
          key={`${line.at}-${line.text}`}
          className={`speech-bubble side-${anchor.side} speaker-${speaker}`}
          style={{ left: `${anchor.left}%`, top: `${anchor.top}%` }}
          initial={reduced ? false : { opacity: 0, y: 8, scale: 0.94 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={reduced ? { opacity: 0 } : { opacity: 0, y: 6, scale: 0.96 }}
          transition={
            reduced
              ? { duration: 0 }
              : { type: 'spring', stiffness: 380, damping: 28 }
          }
        >
          <span className="bubble-name">{line.name}</span>
          <p className="bubble-text">{line.text}</p>
        </motion.div>
      ) : null}
    </AnimatePresence>
  )
}
