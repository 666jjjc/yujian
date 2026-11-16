export type AgentId = 'url' | 'html' | 'semantic' | 'brand' | 'moderator' | 'judge'
export type SpecialistId = Exclude<AgentId, 'moderator' | 'judge'>
export type HearingPhase = 'opening' | SpecialistId | 'moderator' | 'verdict'
export type FindingStatus = '可疑' | '未见异常' | '未验证'
export type DecisionSource = 'model' | 'rule' | 'fallback'

export interface Finding {
  agent: SpecialistId
  name: string
  status: FindingStatus
  assessment: 'suspicious' | 'clear' | 'insufficient'
  summary: string
  evidence_refs: string[]
  source: DecisionSource
  round: number
  citations?: { evidence_ref: string; quote: string }[]
}

export interface SpeechBeat {
  at: number
  until: number
  phase: HearingPhase
  speaker: AgentId | 'court'
  name: string
  text: string
}

export interface CourtVerdict {
  conclusion: 'suspect' | 'undetermined' | 'not_triggered'
  evidence_status: 'complete' | 'incomplete' | 'conflicting'
  heuristic_score: number
  result: string
  reasoning: string
  source: DecisionSource
}

export interface HearingEvent {
  seq: number
  type: 'speech' | 'agent_start' | 'finding' | 'tool_start' | 'tool_result' | 'fallback' | 'verdict'
  agent: AgentId
  phase: HearingPhase
  text: string
  round: number
  finding?: Finding
  verdict?: CourtVerdict
  evidence_refs?: string[]
}

export interface CourtEvidence {
  id: string
  content: string
  sha256: string
  source_url: string
  note: string
}

export interface HearingResult {
  hearing_id: string
  url: string
  official_domain: string
  run_mode: 'offline_fixture' | 'live'
  decision_mode: 'online' | 'mixed' | 'degraded'
  model_enabled: boolean
  degraded_roles: AgentId[]
  findings: Finding[]
  moderator: { summary: string; reason: string; action: string; tool: string; round: number; source: DecisionSource }[]
  supplements: { tool: string; evidence_ref: string; source_ref: string; round: number; reason: string }[]
  verdict: CourtVerdict
  evidence: CourtEvidence[]
  events: HearingEvent[]
  disclaimer: string
  fetch_error: string | null
  requests_used: number
  duration_ms: number
  chain: {
    rule_version: string
    self_loop_rounds: number
    signals: { name: string; raw_value: unknown; weighted: number; verified: boolean; verify_note: string; evidence_ref: string }[]
  }
}

export const PHASE_LABEL: Record<HearingPhase, string> = {
  opening: '取证', url: '协同', html: '协同', semantic: '协同', brand: '协同',
  moderator: '会审', verdict: '裁决',
}
export const INVESTIGATORS: SpecialistId[] = ['url', 'html', 'semantic', 'brand']
export const AGENT_NAMES: Record<AgentId, string> = {
  url: 'URL', html: 'HTML', semantic: 'Semantic', brand: 'Brand',
  moderator: 'Moderator', judge: 'Judge',
}
export const SOURCE_LABEL: Record<DecisionSource, string> = {
  model: '模型分析', rule: '规则分析', fallback: '降级规则',
}

export function shortenUrl(raw: string, max = 48): string {
  return raw.length <= max ? raw : `${raw.slice(0, max - 1)}…`
}

export function normalizeUrl(raw: string): string | null {
  const trimmed = raw.trim()
  if (!trimmed) return null
  try {
    const url = new URL(trimmed.includes('://') ? trimmed : `https://${trimmed}`)
    if (!['https:', 'http:'].includes(url.protocol) || !url.hostname.includes('.')
      || url.username || url.password || (url.port && !['80', '443'].includes(url.port))) return null
    url.hash = ''
    return url.toString()
  } catch {
    return null
  }
}
