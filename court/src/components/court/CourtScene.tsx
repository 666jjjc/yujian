import type { CSSProperties } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import {
  SCENE_H,
  SCENE_W,
  courtAssets,
  courtLayout,
  type LayerBox,
} from '../../assets/court/assets'
import type { AgentId, Finding, SpeechBeat } from '../../data/hearing'
import {
  completedScene,
  sampleScene,
  type CharPose,
} from '../../data/hearingMotion'
import { EvidenceSlip } from './EvidenceSlip'
import { SpeechBubble } from './SpeechBubble'

const CHAR_ORDER: AgentId[] = [
  'judge',
  'url',
  'html',
  'semantic',
  'brand',
  'moderator',
]

function pct(n: number, total: number): string {
  return `${(n / total) * 100}%`
}

function layerStyle(box: LayerBox): CSSProperties {
  return {
    left: pct(box.x, SCENE_W),
    top: pct(box.y, SCENE_H),
    width: pct(box.w, SCENE_W),
    height: pct(box.h, SCENE_H),
    transformOrigin: box.origin
      ? `${box.origin[0] * 100}% ${box.origin[1] * 100}%`
      : '50% 90%',
  }
}

function CharacterLayer({
  id,
  pose,
  reduced,
}: {
  id: AgentId
  pose: CharPose
  reduced: boolean | null
}) {
  const box = courtLayout.characters[id]
  const src = courtAssets.characters[id]
  const nodSrc = id === 'judge' ? courtAssets.characters.judgeNod : null
  const transition = reduced
    ? { duration: 0 }
    : { type: 'spring' as const, stiffness: 180, damping: 22, mass: 0.9 }

  return (
    <motion.div
      className={`court-char char-${id}`}
      style={layerStyle(box)}
      animate={{
        x: `${pose.x}%`,
        y: `${pose.y}%`,
        rotate: pose.rotate,
        scale: pose.scale,
      }}
      transition={transition}
    >
      <img src={src} alt="" draggable={false} />
      {nodSrc ? (
        <motion.img
          src={nodSrc}
          alt=""
          draggable={false}
          className="char-nod-face"
          animate={{ opacity: pose.nod }}
          transition={reduced ? { duration: 0 } : { duration: 0.22 }}
        />
      ) : null}
    </motion.div>
  )
}

export function CourtScene({
  elapsed,
  complete,
  line,
  findings,
}: {
  elapsed: number
  complete: boolean
  line: SpeechBeat | null
  findings: Finding[]
}) {
  const reduced = useReducedMotion()
  const poses =
    reduced || complete ? completedScene() : sampleScene(elapsed, false)
  for (const finding of findings) poses.slips[finding.agent].visible = 1

  const plateJudge = courtLayout.furniture.plateJudge
  const plateSides = courtLayout.furniture.plateSides
  const plateModerator = courtLayout.furniture.plateModerator
  const laptopHtml = courtLayout.furniture.laptopHtml
  const laptopMod = courtLayout.furniture.laptopModerator
  const linkBox = courtLayout.props.linkCard
  const clipBox = courtLayout.props.clipboard

  return (
    <div className="court-scene-layers">
      <img
        src={courtAssets.bg}
        alt=""
        className="court-bg"
        draggable={false}
      />

      {CHAR_ORDER.map((id) => (
        <CharacterLayer
          key={id}
          id={id}
          pose={poses.chars[id]}
          reduced={reduced}
        />
      ))}

      <img
        src={courtAssets.furniture.plateJudge}
        alt=""
        className="court-furn furn-plate-judge"
        draggable={false}
        style={layerStyle(plateJudge)}
      />
      <img
        src={courtAssets.furniture.laptopHtml}
        alt=""
        className="court-furn furn-laptop-html"
        draggable={false}
        style={layerStyle(laptopHtml)}
      />
      <img
        src={courtAssets.furniture.plateSides}
        alt=""
        className="court-furn furn-plate-sides"
        draggable={false}
        style={layerStyle(plateSides)}
      />
      <img
        src={courtAssets.furniture.laptopModerator}
        alt=""
        className="court-furn furn-laptop-mod"
        draggable={false}
        style={layerStyle(laptopMod)}
      />
      <img
        src={courtAssets.furniture.plateModerator}
        alt=""
        className="court-furn furn-plate-moderator"
        draggable={false}
        style={layerStyle(plateModerator)}
      />
      <img
        src={courtAssets.furniture.nameplates}
        alt=""
        className="court-furn furn-nameplates"
        draggable={false}
      />

      <motion.img
        src={courtAssets.props.linkCard}
        alt=""
        className="court-prop prop-link-card"
        draggable={false}
        style={{
          width: pct(linkBox.w, SCENE_W),
          height: pct(linkBox.h, SCENE_H),
        }}
        initial={false}
        animate={{
          opacity: poses.linkCard.visible,
          left: `${poses.linkCard.left}%`,
          top: `${poses.linkCard.top}%`,
          rotate: poses.linkCard.rotate,
          scale: poses.linkCard.scale,
        }}
        transition={
          reduced
            ? { duration: 0 }
            : { type: 'spring', stiffness: 220, damping: 20 }
        }
      />
      <motion.img
        src={courtAssets.props.clipboard}
        alt=""
        className="court-prop prop-clipboard"
        draggable={false}
        style={{
          width: pct(clipBox.w, SCENE_W),
          height: pct(clipBox.h, SCENE_H),
        }}
        initial={false}
        animate={{
          opacity: poses.clipboard.visible,
          left: `${poses.clipboard.left}%`,
          top: `${poses.clipboard.top}%`,
          rotate: poses.clipboard.rotate,
          scale: poses.clipboard.scale,
        }}
        transition={
          reduced
            ? { duration: 0 }
            : { type: 'spring', stiffness: 220, damping: 20 }
        }
      />

      {findings.map((finding) => (
        <EvidenceSlip
          key={finding.agent}
          finding={finding}
          pose={poses.slips[finding.agent]}
        />
      ))}

      <SpeechBubble line={line} />
    </div>
  )
}
