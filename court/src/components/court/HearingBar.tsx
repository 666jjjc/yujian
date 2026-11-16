import { PHASE_LABEL, type HearingPhase } from '../../data/hearing'

export function HearingBar({
  phase,
  reportReady,
  onOpenReport,
  round,
  mode,
  modelEnabled,
  onSkip,
}: {
  phase: HearingPhase
  reportReady: boolean
  onOpenReport: () => void
  round: number
  mode: 'offline_fixture' | 'live'
  modelEnabled: boolean
  onSkip: () => void
}) {
  return (
    <div className="hearing-bar">
      <span className="bar-phase">{PHASE_LABEL[phase]}</span>
      <span className="bar-demo">第 {round} 轮 · {mode === 'live' ? '在线取证' : '离线样本'} · {modelEnabled ? '模型模式' : '规则模式'}</span>
      <button type="button" className="bar-report-btn" onClick={onSkip}>加快播放</button>
      {reportReady ? (
        <button type="button" className="bar-report-btn" onClick={onOpenReport}>
          查看完整报告
        </button>
      ) : null}
    </div>
  )
}
