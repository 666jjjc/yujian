import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer'
import { createServer } from 'node:http'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const output = path.join(root, 'screenshots')
const base = process.env.COURT_BASE_URL || 'http://127.0.0.1:8000'
const executablePath = process.env.CHROME_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'
await mkdir(output, { recursive: true })
const browser = await puppeteer.launch({ executablePath, headless: true })
const errors = []
const modelCalls = []
const modelServer = createServer(async (request, response) => {
  let raw = ''
  for await (const chunk of request) raw += chunk
  const payload = JSON.parse(raw)
  const role = payload.messages[0].content.match(/ (url|html|semantic|brand|moderator|judge) Agent/)[1]
  const context = JSON.parse(payload.messages[1].content)
  modelCalls.push(role)
  let result
  if (role === 'moderator') {
    const tool = context.allowed_tools.includes('inspect_footer') ? 'inspect_footer' : 'none'
    result = { summary: '检查页面身份声明，再汇总不同视角。', action: tool === 'none' ? 'conclude' : 'supplement', tool, reason: '需要核对页面末尾声明。' }
  } else if (role === 'judge') {
    result = { summary: '依据已复核的线索给出风险提示。', conclusion: context.guardrail.conclusion, evidence_refs: [] }
  } else {
    const evidence = context.evidence[0]
    result = { assessment: 'suspicious', summary: '已核对引用材料，保留人工复核边界。', citations: [{ evidence_ref: evidence.id, quote: evidence.content.slice(0, 30) }] }
  }
  response.writeHead(200, { 'Content-Type': 'application/json' })
  response.end(JSON.stringify({ choices: [{ message: { content: JSON.stringify(result) } }] }))
})
await new Promise((resolve) => modelServer.listen(0, '127.0.0.1', resolve))
try {
  for (const [name, viewport] of [
    ['desktop', { width: 1440, height: 900 }],
    ['mobile', { width: 390, height: 844 }],
    ['small-mobile', { width: 360, height: 640 }],
  ]) {
    const page = await browser.newPage()
    page.on('pageerror', (error) => errors.push(error.message))
    await page.setViewport(viewport)
    await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }])
    let starts = 0
    page.on('request', (request) => { if (request.url().endsWith('/api/hearings/stream')) starts++ })
    await page.goto(base, { waitUntil: 'networkidle0' })
    await page.waitForSelector('.sample-link')
    assert.equal(await page.title(), '域鉴')
    assert.equal(await page.$eval('.brand-name', (element) => element.textContent), '域鉴')
    assert.equal(await page.$$eval('.mascot-img', (images) => images.length), 12)
    assert.equal(await page.$$eval('.mascot-img', (images) => images.every((image) => image.naturalWidth > 0)), true)
    await page.screenshot({ path: path.join(output, `${name}-home.png`) })
    await page.locator('.sample-link').click()
    await page.waitForSelector('[data-hearing-complete="true"]', { timeout: 20000 })
    assert.equal(await page.$eval('.brand-name', (element) => element.textContent), '域鉴')
    assert.equal(starts, 1, 'one user action must start exactly one hearing')
    assert.equal(await page.$$eval('.court-scene-layers img', (images) => images.every((image) => image.complete && image.naturalWidth > 0)), true)
    assert.equal(await page.$$eval('.evidence-slip', (items) => items.length), 4)
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)
    assert.equal(overflow, false, `${name} page overflows horizontally`)
    await page.screenshot({ path: path.join(output, `${name}-verdict.png`) })
    await page.locator('.report-open-btn').click()
    await page.waitForSelector('dialog[open]')
    assert.match(await page.$eval('.report-panel', (element) => element.textContent), /inspect_links/)
    assert.match(await page.$eval('.report-panel', (element) => element.textContent), /SHA-256|证据与独立验证/)
    const reportFits = await page.$eval('.report-panel', (element) => {
      const box = element.getBoundingClientRect()
      return box.left >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1
    })
    assert.equal(reportFits, true, `${name} report must fit the viewport`)
    await page.screenshot({ path: path.join(output, `${name}-report.png`) })
    const replay = await page.$eval('.report-actions a', (element) => element.href)
    await page.goto(replay, { waitUntil: 'networkidle0' })
    await page.waitForSelector('[data-hearing-complete="true"]')
    assert.equal(starts, 1, 'replay must load saved evidence without starting a scan')
    await page.goto(`${base}/court?url=https://no-such-fixture.test/`, { waitUntil: 'networkidle0' })
    await page.waitForSelector('[data-hearing-complete="true"]')
    assert.match(await page.$eval('.verdict-result', (element) => element.textContent), /证据不足/)
    assert.match(await page.$eval('.mobile-chips', (element) => element.textContent), /未验证/)
    await page.close()
    console.log(`${name}: input, six roles, report, replay, missing evidence passed`)
  }
  const page = await browser.newPage()
  await page.setViewport({ width: 1440, height: 900 })
  await page.goto(`${base}/court?url=https://court-demo.test/`, { waitUntil: 'networkidle0' })
  await page.waitForSelector('.speech-bubble')
  await page.screenshot({ path: path.join(output, 'desktop-hearing.png') })
  await page.locator('.bar-report-btn').click()
  await page.waitForSelector('[data-hearing-complete="true"]')
  const modelPage = await browser.newPage()
  modelPage.on('pageerror', (error) => errors.push(error.message))
  await modelPage.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }])
  await modelPage.goto(base, { waitUntil: 'networkidle0' })
  await modelPage.locator('.court-settings summary').click()
  await modelPage.locator('input[name=agent_enabled]').click()
  await modelPage.type('input[name=api_base_url]', `http://127.0.0.1:${modelServer.address().port}/v1`)
  await modelPage.type('input[name=model]', 'browser-test-model')
  await modelPage.type('input[name=api_key]', 'browser-test-secret')
  await modelPage.locator('.sample-link').click()
  await modelPage.waitForSelector('[data-hearing-complete="true"]', { timeout: 20000 })
  assert.match(await modelPage.$eval('.verdict-kicker', (element) => element.textContent), /模型会审/)
  await modelPage.locator('.report-open-btn').click()
  await modelPage.waitForSelector('dialog[open]')
  const text = await modelPage.$eval('.report-panel', (element) => element.textContent)
  assert.match(text, /inspect_footer/)
  assert.doesNotMatch(text, /模型降级/)
  assert.deepEqual([...new Set(modelCalls)].sort(), ['brand', 'html', 'judge', 'moderator', 'semantic', 'url'])
  const storage = await modelPage.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))
  assert.doesNotMatch(storage, /browser-test-secret/)
  await modelPage.screenshot({ path: path.join(output, 'desktop-model-report.png') })
  console.log('mock model: six HTTP model roles, moderator-selected footer supplement, report passed')
  assert.deepEqual(errors, [])
  console.log('browser verification passed; screenshots:', output)
} finally {
  await browser.close()
  await new Promise((resolve, reject) => modelServer.close((error) => error ? reject(error) : resolve()))
}
