import { useEffect, useRef } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import { AGENT_NAMES, SOURCE_LABEL, shortenUrl, type HearingResult } from '../../data/hearing'

export function VerdictPlate({ result, url, onOpenReport }: {
  result: HearingResult; url: string; onOpenReport: () => void
}) {
  const reduced = useReducedMotion()
  return (
    <motion.div className="verdict-plate" initial={reduced ? false : { opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }} transition={{ duration: reduced ? 0 : 0.4 }}>
      <p className="verdict-kicker">证据裁决 · {result.run_mode === 'live' ? '在线取证' : '离线样本'} · {result.decision_mode === 'online' ? '模型会审' : result.decision_mode === 'mixed' ? '部分模型降级' : '规则会审'}</p>
      <h2 className="verdict-result">{result.verdict.result}</h2>
      <p className="verdict-reason">{result.verdict.reasoning}</p>
      <p className="verdict-url" title={url}>待审网址 {shortenUrl(url, 48)}</p>
      <button type="button" className="report-open-btn" onClick={onOpenReport}>查看完整报告</button>
    </motion.div>
  )
}

export function ReportPanel({ result, url, open, onClose }: {
  result: HearingResult; url: string; open: boolean; onClose: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (open) dialog.current?.showModal()
    else dialog.current?.close()
  }, [open])

  function download() {
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' })
    const href = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = href
    anchor.download = `hearing-${result.hearing_id}.json`
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(href), 1000)
  }

  return (
    <dialog ref={dialog} className="report-overlay" aria-labelledby="report-title"
      onCancel={onClose} onClick={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <article className="report-panel">
        <header className="report-head">
          <div><p className="report-kicker">庭审报告</p><h2 id="report-title">多 Agent 协同结论</h2></div>
          <button type="button" className="report-close" onClick={onClose}>关闭</button>
        </header>
        <p className="report-url">待审网址 <strong>{shortenUrl(url, 64)}</strong></p>
        <p className="report-note">{result.run_mode === 'live' ? '在线页面取证' : '离线样本，未访问目标网站'} · {result.model_enabled ? '已启用模型' : '规则模式，未调用模型'} · {result.chain.rule_version}</p>
        {result.fetch_error && <p className="report-warning">页面取证未完成：{result.fetch_error}</p>}
        {result.degraded_roles.length > 0 && <p className="report-warning">模型降级：{result.degraded_roles.map((role) => AGENT_NAMES[role]).join('、')}</p>}
        <ul className="report-findings">
          {result.findings.map((finding) => (
            <li key={finding.agent} className={finding.status === '未见异常' ? 'is-ok' : 'is-warn'}>
              <div className="rf-head"><span className="rf-name">{finding.name}</span>
                <span className="rf-status">{finding.status}</span>
                <span className="rf-conf">{SOURCE_LABEL[finding.source]} · 第 {finding.round} 轮</span></div>
              <p>{finding.summary}</p>
              <small>证据：{finding.evidence_refs.join('、') || '材料不足'}</small>
              {finding.citations?.map((citation, index) => <blockquote key={index}>
                {citation.evidence_ref}：{citation.quote}
              </blockquote>)}
            </li>
          ))}
        </ul>
        <section className="report-block">
          <h3>Moderator 会审与补证</h3>
          {result.moderator.map((decision) => <p key={decision.round}>
            第 {decision.round} 轮 · {SOURCE_LABEL[decision.source]}：{decision.summary}
            {decision.action === 'supplement' ? ` 补证：${decision.tool}。${decision.reason}` : ''}
          </p>)}
        </section>
        <section className="report-block is-verdict">
          <h3>Judge · {SOURCE_LABEL[result.verdict.source]}</h3>
          <p className="report-verdict">{result.verdict.result}</p><p>{result.verdict.reasoning}</p>
          <p>启发式风险分 {result.verdict.heuristic_score}/100 · 证据{({ complete: '完整', incomplete: '不完整', conflicting: '冲突' })[result.verdict.evidence_status]}</p>
          <small>风险分未做概率校准，不能解释为正确概率。</small>
        </section>
        <section className="report-block">
          <h3>证据与独立验证</h3>
          {result.chain.signals.map((signal, index) => <p className="signal-row" key={index}>
            {signal.verified ? '通过' : '未通过'} · {signal.name} · {signal.evidence_ref} · {signal.weighted} 分<br />
            <small>{signal.verify_note}</small>
          </p>)}
          {result.evidence.map((item) => <details className="evidence-detail" key={item.id}>
            <summary>{item.id} · {item.note}</summary>
            <p className="evidence-hash">SHA-256 {item.sha256}</p>
            <p className="evidence-hash">来源 {item.source_url}</p>
            <pre>{item.content}</pre>
          </details>)}
        </section>
        <details className="report-block transcript"><summary>完整庭审记录 · {result.events.length} 个事件</summary>
          <ol>{result.events.filter((event) => event.type !== 'agent_start').map((event) => <li key={event.seq}>
            <strong>第 {event.round} 轮 · {AGENT_NAMES[event.agent]}</strong><p>{event.text}</p>
          </li>)}</ol>
        </details>
        <div className="report-actions">
          <button className="report-close" onClick={download}>导出证据报告</button>
          <a className="report-close" href={`/court?hearing=${result.hearing_id}`}>重放本次庭审</a>
        </div>
        <p className="report-note">{result.disclaimer}</p>
      </article>
    </dialog>
  )
}
