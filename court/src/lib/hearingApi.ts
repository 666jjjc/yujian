import type { HearingEvent, HearingResult } from '../data/hearing.ts'

export interface HearingSettings {
  official_domain: string
  run_mode: 'offline_fixture' | 'live'
  agent_enabled: boolean
  api_base_url: string
  model: string
  api_key: string
}

export const DEFAULT_SETTINGS: HearingSettings = {
  official_domain: '', run_mode: 'offline_fixture', agent_enabled: false,
  api_base_url: '', model: '', api_key: '',
}

interface StreamMessage extends Partial<HearingEvent> {
  done?: boolean
  result?: HearingResult
  error?: string
}

export async function consumeHearingStream(
  response: Response,
  onEvent: (event: HearingEvent) => void,
): Promise<HearingResult> {
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.error || `庭审服务返回 HTTP ${response.status}`)
  }
  if (!response.body) throw new Error('庭审服务没有返回事件流')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let result: HearingResult | null = null
  function parse(frame: string) {
    const data = frame.split('\n').filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart()).join('\n')
    if (!data) return
    const message = JSON.parse(data) as StreamMessage
    if (message.error) throw new Error(message.error)
    if (message.done) {
      if (!message.result?.hearing_id || !message.result.verdict || !message.result.events) {
        throw new Error('庭审报告格式不完整')
      }
      result = message.result
    } else if (typeof message.seq === 'number' && message.type) {
      onEvent(message as HearingEvent)
    }
  }
  try {
    while (true) {
      const { value, done } = await reader.read()
      buffer = (buffer + decoder.decode(value, { stream: !done })).replace(/\r\n/g, '\n')
      let boundary: number
      while ((boundary = buffer.indexOf('\n\n')) !== -1) {
        parse(buffer.slice(0, boundary))
        buffer = buffer.slice(boundary + 2)
      }
      if (done) {
        if (buffer.trim()) parse(buffer)
        break
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
  if (!result) throw new Error('庭审连接中断，尚未收到完整裁决，请重试')
  return result
}

export async function startHearing(url: string, settings: HearingSettings,
  onEvent: (event: HearingEvent) => void, signal: AbortSignal): Promise<HearingResult> {
  const { api_key, ...publicSettings } = settings
  const response = await fetch('/api/hearings/stream', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, signal,
    body: JSON.stringify({ url, ...publicSettings, ...(settings.agent_enabled ? { api_key } : {}) }),
  })
  return consumeHearingStream(response, onEvent)
}

export async function loadHearing(id: string, signal: AbortSignal): Promise<HearingResult> {
  if (!/^[0-9a-f]{32}$/.test(id)) throw new Error('庭审记录编号无效')
  const response = await fetch(`/api/hearings/${id}`, { signal })
  const body = await response.json()
  if (!response.ok) throw new Error(body.error || '无法读取庭审记录')
  return body
}
