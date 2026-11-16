import { useEffect, useMemo, useRef, useState } from 'react'
import { useReducedMotion } from 'motion/react'
import { AGENT_NAMES, type Finding, type HearingEvent, type HearingResult,
  type SpeechBeat, type HearingPhase } from '../data/hearing'
import { loadHearing, startHearing, type HearingSettings } from '../lib/hearingApi'

const MOTION_STARTS: Record<HearingPhase, number> = {
  opening: 0, url: 4000, html: 10000, semantic: 14600, brand: 19600,
  moderator: 24100, verdict: 30800,
}

export function useHearing(url: string, settings: HearingSettings, replayId: string | null) {
  const reduced = useReducedMotion()
  const [events, setEvents] = useState<HearingEvent[]>([])
  const [cursor, setCursor] = useState(0)
  const [result, setResult] = useState<HearingResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [motionTime, setMotionTime] = useState(0)
  const skipRef = useRef(false)

  useEffect(() => {
    if (!url && !replayId) return
    const controller = new AbortController()
    // Defer dispatch so React StrictMode's discarded effect never starts a scan.
    const timer = window.setTimeout(() => {
      setEvents([])
      setCursor(0)
      setResult(null)
      setError(null)
      skipRef.current = false
      const promise = replayId
        ? loadHearing(replayId, controller.signal).then((record) => {
          if (!controller.signal.aborted) setEvents(record.events)
          return record
        })
        : startHearing(url, settings, (event) => {
          if (!controller.signal.aborted) setEvents((current) =>
            current.some((item) => item.seq === event.seq) ? current : [...current, event])
        }, controller.signal)
      promise.then((record) => {
        if (!controller.signal.aborted) setResult(record)
      }).catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : '庭审连接失败')
      })
    }, 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [url, settings, replayId, attempt])

  useEffect(() => {
    if (cursor >= events.length) return
    const previous = events[cursor - 1]
    const isSpeech = previous && ['finding', 'speech', 'verdict'].includes(previous.type)
    const delay = reduced || skipRef.current ? 0 : isSpeech ? 1800 : 70
    const timer = window.setTimeout(() => setCursor((current) => current + 1), delay)
    return () => clearTimeout(timer)
  }, [cursor, events, reduced])

  const shown = useMemo(() => events.slice(0, cursor), [events, cursor])
  const current = shown.at(-1)
  const phase = current?.phase ?? 'opening'
  const complete = result !== null && cursor >= events.length

  useEffect(() => {
    if (reduced || complete) return
    let raf = 0
    const origin = performance.now()
    const tick = (now: number) => {
      setMotionTime(MOTION_STARTS[phase] + Math.min(now - origin, 1400))
      if (now - origin < 1400) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [phase, current?.seq, reduced, complete])

  const findings = useMemo(() => {
    const byAgent = new Map<string, Finding>()
    for (const event of shown) if (event.finding) byAgent.set(event.finding.agent, event.finding)
    return [...byAgent.values()]
  }, [shown])
  const line: SpeechBeat | null = current ? {
    at: current.seq, until: Number.MAX_SAFE_INTEGER, phase,
    speaker: current.agent, name: AGENT_NAMES[current.agent], text: current.text,
  } : null

  return {
    elapsed: reduced || complete ? MOTION_STARTS[phase] : motionTime,
    phase, activeSeat: current?.agent ?? null, line,
    revealedFindings: findings, complete, reportReady: complete, result, error,
    round: current?.round ?? 1, events: shown,
    retry: () => setAttempt((value) => value + 1),
    skip: () => { skipRef.current = true; setCursor(events.length) },
  }
}
