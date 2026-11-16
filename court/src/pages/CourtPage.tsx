import { Link, useLocation, useNavigate } from 'react-router-dom'
import { motion } from 'motion/react'
import { useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Logo } from '../components/Logo'
import { CourtScene } from '../components/court/CourtScene'
import { HearingBar } from '../components/court/HearingBar'
import { ReportPanel, VerdictPlate } from '../components/court/VerdictReport'
import { INVESTIGATORS, AGENT_NAMES, shortenUrl } from '../data/hearing'
import { useHearing } from '../hooks/useHearing'
import { useCourtSettings } from '../hooks/courtSettingsContext'
import type { HearingSettings } from '../lib/hearingApi'

interface CourtState {
  url?: string
  settings?: HearingSettings
}

function useContainedImageBox(
  frameRef: RefObject<HTMLDivElement | null>,
) {
  const [box, setBox] = useState({ top: 0, left: 0, width: 0, height: 0 })

  useEffect(() => {
    const frame = frameRef.current
    if (!frame) return

    const update = () => {
      const fr = frame.getBoundingClientRect()
      const nw = 1672
      const nh = 941
      const imageAspect = nw / nh
      const elAspect = fr.width / fr.height || imageAspect
      let width: number
      let height: number
      let left = 0
      let top = 0
      if (imageAspect > elAspect) {
        width = fr.width
        height = fr.width / imageAspect
        top = (fr.height - height) / 2
      } else {
        height = fr.height
        width = fr.height * imageAspect
        left = (fr.width - width) / 2
      }
      setBox({ top, left, width, height })
    }

    update()
    const ro = new ResizeObserver(update)
    ro.observe(frame)
    window.addEventListener('resize', update)
    return () => {
      ro.disconnect()
      window.removeEventListener('resize', update)
    }
  }, [frameRef])

  return box
}

export function CourtPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const state = (location.state ?? {}) as CourtState
  const stateUrl = state.url
  const { settings } = useCourtSettings()
  const replayId = new URLSearchParams(location.search).get('hearing')
  const [reportOpen, setReportOpen] = useState(false)

  useEffect(() => {
    if (!stateUrl) {
      const q = new URLSearchParams(location.search).get('url')
      if (!q && !replayId) navigate('/', { replace: true })
    }
  }, [stateUrl, location.search, navigate, replayId])

  const displayUrl = useMemo(() => {
    if (stateUrl) return stateUrl
    return new URLSearchParams(location.search).get('url') ?? ''
  }, [stateUrl, location.search])

  const hearing = useHearing(displayUrl, state.settings ?? settings, replayId)
  const targetUrl = hearing.result?.url ?? displayUrl

  const frameRef = useRef<HTMLDivElement>(null)
  const imageBox = useContainedImageBox(frameRef)

  if (!displayUrl && !replayId) return null

  const showPlate = hearing.reportReady

  return (
    <motion.div
      className="page court-page"
      data-hearing-phase={hearing.phase}
      data-hearing-complete={hearing.complete ? 'true' : 'false'}
      data-report-ready={hearing.reportReady ? 'true' : 'false'}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
    >
      <header className="court-topbar">
        <Link to="/" className="brand">
          <Logo size={24} />
          <span className="brand-name">AI Security Court</span>
        </Link>
        <div className="court-url-pill" title={targetUrl}>
          <span className="pill-label">待审网址</span>
          <span className="pill-url">{shortenUrl(targetUrl, 64)}</span>
        </div>
        <Link to="/" className="back-link">
          ← 返回首页
        </Link>
      </header>

      <div className="court-stage" ref={frameRef}>
        <div
          className="court-scene-frame"
          style={{
            top: imageBox.top,
            left: imageBox.left,
            width: imageBox.width,
            height: imageBox.height,
          }}
        >
          <CourtScene
            elapsed={hearing.elapsed}
            complete={hearing.complete}
            line={hearing.line}
            findings={hearing.revealedFindings}
          />
        </div>
      </div>

      {hearing.line ? (
        <p className="court-mobile-caption" aria-live="polite">
          <strong>{hearing.line.name}</strong>
          {hearing.line.text}
        </p>
      ) : (
        <p className="court-mobile-caption is-empty" />
      )}

      <div className="mobile-chips" aria-label="取证摘要">
        {INVESTIGATORS.map((agent) => {
          const finding = hearing.revealedFindings.find((item) => item.agent === agent)
          return (
            <span
              key={agent}
              className={`mobile-chip ${finding ? (finding.status === '未见异常' ? 'is-ok' : 'is-warn') : 'is-pending'}`}
            >
              <b>{AGENT_NAMES[agent]}</b>
              {finding ? finding.status : '等待核验'}
            </span>
          )
        })}
      </div>

      {hearing.error ? (
        <div className="court-error" role="alert">
          <p>{hearing.error}</p>
          <button className="report-close" onClick={hearing.retry}>重试</button>
          <Link to="/">返回设置</Link>
        </div>
      ) : showPlate && hearing.result ? (
        <VerdictPlate
          result={hearing.result}
          url={targetUrl}
          onOpenReport={() => setReportOpen(true)}
        />
      ) : (
        <HearingBar
          phase={hearing.phase}
          reportReady={false}
          round={hearing.round}
          mode={hearing.result?.run_mode ?? state.settings?.run_mode ?? settings.run_mode}
          modelEnabled={hearing.result?.model_enabled ?? state.settings?.agent_enabled ?? settings.agent_enabled}
          onSkip={hearing.skip}
          onOpenReport={() => setReportOpen(true)}
        />
      )}

      {hearing.result && <ReportPanel
        result={hearing.result}
        url={targetUrl}
        open={reportOpen}
        onClose={() => setReportOpen(false)}
      />}
    </motion.div>
  )
}
