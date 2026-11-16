import { motion, useReducedMotion, type Transition } from 'motion/react'
import { AGENTS, type AgentId, type AgentMeta } from '../assets/characters'

interface CharacterMascotProps {
  id: AgentId
  className?: string
  /** When true, play a short "noticed the URL" beat */
  noticing?: boolean
  size?: number
}

type IdleKind = AgentMeta['idle']

/** Approved idle loop: 2.7s = 162 frames at 60fps. */
const LOOP = 162
const IDLE_DURATION = 2.7
/** hold → action → mid hold → return → rest */
const IDLE_TIMES = [0, 24 / LOOP, 54 / LOOP, 87 / LOOP, 117 / LOOP, 1]

type IdleMotion = {
  x: number[]
  y: number[]
  rotate: number[]
  scale: number[]
  times: number[]
}

/** Stagger so the six characters never move in sync. */
const IDLE_DELAY: Record<IdleKind, number> = {
  peek: 0.1,
  type: 0.75,
  'shake-paper': 1.45,
  shrug: 0.35,
  nod: 2.0,
  read: 1.15,
}

function holdAt(rest: number, mid: number): number[] {
  return [rest, rest, mid, mid, rest, rest]
}

function idleMotion(kind: IdleKind): IdleMotion {
  switch (kind) {
    case 'peek':
      // URL peeks over the input (upper-left): lean slightly toward/over
      // the box, then back. Keep it modest so it still reads as peeking.
      return {
        x: holdAt(0, 5),
        y: holdAt(0, 3),
        rotate: holdAt(0, 5),
        scale: holdAt(1, 1),
        times: IDLE_TIMES,
      }
    case 'type': {
      // Laptop typing bounce, settled mid hold (eyes-closed stand-in),
      // side-to-side hint on the return, then rest.
      const times = [
        0,
        24 / LOOP,
        34 / LOOP,
        44 / LOOP,
        54 / LOOP,
        87 / LOOP,
        102 / LOOP,
        117 / LOOP,
        1,
      ]
      return {
        x: [0, 0, 0, 0, 0, 0, 4, 0, 0],
        y: [0, 0, 2.5, -1.5, 1.5, 1.5, 0.5, 0, 0],
        rotate: [0, 0, 1.2, -0.8, 0.4, 0.4, 1, 0, 0],
        scale: [1, 1, 1, 1, 0.985, 0.985, 1, 1, 1],
        times,
      }
    }
    case 'shake-paper': {
      // Paper-shake both ways, slight lift, mild mid tilt, then back.
      // Animate the whole sprite (paper and ! bubble stay attached).
      const times = [
        0,
        24 / LOOP,
        36 / LOOP,
        45 / LOOP,
        54 / LOOP,
        87 / LOOP,
        117 / LOOP,
        1,
      ]
      return {
        x: [0, 0, 0, 0, 0, 0, 0, 0],
        y: [0, 0, -4, -3, -3, -3, 0, 0],
        rotate: [0, 0, 6, -5, 3, 3, 0, 0],
        scale: [1, 1, 1.02, 1.01, 1.015, 1.015, 1, 1],
        times,
      }
    }
    case 'shrug': {
      // Shield-up shrug with a shoulder wiggle both sides, hold lifted, back.
      const times = [
        0,
        24 / LOOP,
        36 / LOOP,
        45 / LOOP,
        54 / LOOP,
        87 / LOOP,
        117 / LOOP,
        1,
      ]
      return {
        x: [0, 0, 0, 0, 0, 0, 0, 0],
        y: [0, 0, -5, -4, -5, -5, 0, 0],
        rotate: [0, 0, -3.5, 3.5, 0, 0, 0, 0],
        scale: [1, 1, 1.04, 1.03, 1.04, 1.04, 1, 1],
        times,
      }
    }
    case 'read':
      // Moderator looks down to check the clipboard, holds, looks back up.
      return {
        x: holdAt(0, 0),
        y: holdAt(0, 4),
        rotate: holdAt(0, 6),
        scale: holdAt(1, 1),
        times: IDLE_TIMES,
      }
    case 'nod':
      // Judge: brief considering nod (tilt forward + slight y), hold, back.
      // The gavel stays in-hand in the sprite and is not animated separately.
      return {
        x: holdAt(0, 0),
        y: holdAt(0, 3.5),
        rotate: holdAt(0, 4.5),
        scale: holdAt(1, 1),
        times: IDLE_TIMES,
      }
  }
}

function idleTransition(kind: IdleKind, times: number[]): Transition {
  return {
    duration: IDLE_DURATION,
    repeat: Infinity,
    // Cubic easeInOut, matching the approved storyboard interpolator.
    ease: [0.37, 0, 0.63, 1],
    times,
    delay: IDLE_DELAY[kind],
  }
}

const REST = { x: 0, y: 0, rotate: 0, scale: 1 }

const NOTICING = {
  x: 0,
  y: [0, -10, -4],
  scale: [1, 1.08, 1.04],
  rotate: [0, -4, 2],
}

const NOTICING_TRANSITION: Transition = { duration: 0.7, ease: 'easeOut' }

export function CharacterMascot({
  id,
  className = '',
  noticing = false,
  size,
}: CharacterMascotProps) {
  const agent = AGENTS[id]
  const reduceMotion = useReducedMotion()
  const imgStyle = size ? { width: size, height: 'auto' as const } : undefined
  const idle = idleMotion(agent.idle)

  return (
    <div className={`mascot-slot mascot-${id} ${className}`}>
      <motion.div
        className="mascot-anim"
        style={{ transformOrigin: '50% 85%' }}
        animate={
          noticing
            ? NOTICING
            : reduceMotion
              ? REST
              : {
                  x: idle.x,
                  y: idle.y,
                  rotate: idle.rotate,
                  scale: idle.scale,
                }
        }
        transition={
          noticing
            ? NOTICING_TRANSITION
            : reduceMotion
              ? { duration: 0.2 }
              : idleTransition(agent.idle, idle.times)
        }
      >
        <img
          src={agent.src}
          alt={agent.nameZh}
          draggable={false}
          className="mascot-img"
          style={imgStyle}
        />
      </motion.div>
    </div>
  )
}
