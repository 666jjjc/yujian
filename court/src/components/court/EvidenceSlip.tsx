import { motion, useReducedMotion } from 'motion/react'
import { SOURCE_LABEL, type Finding } from '../../data/hearing'
import type { SlipPose } from '../../data/hearingMotion'

export function EvidenceSlip({
  finding,
  pose,
}: {
  finding: Finding
  pose: SlipPose
}) {
  const reduced = useReducedMotion()
  const statusClass = finding.status === '未见异常' ? 'is-ok' : 'is-warn'

  return (
    <motion.div
      className={`evidence-slip slip-${finding.agent} ${statusClass}`}
      style={{ left: `${pose.left}%`, top: `${pose.top}%` }}
      initial={false}
      animate={{
        opacity: pose.visible,
        scale: pose.scale * (0.92 + 0.08 * pose.visible),
        y: (1 - pose.visible) * 8,
      }}
      transition={
        reduced
          ? { duration: 0 }
          : { type: 'spring', stiffness: 320, damping: 26 }
      }
    >
      <span className="slip-agent">{finding.name}</span>
      <span className={`slip-status ${statusClass}`}>{finding.status}</span>
      <span className="slip-conf">{SOURCE_LABEL[finding.source]}</span>
    </motion.div>
  )
}
