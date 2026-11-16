import assert from 'node:assert/strict'
import test from 'node:test'
import { consumeHearingStream, startHearing, DEFAULT_SETTINGS } from '../src/lib/hearingApi.ts'
import { normalizeUrl } from '../src/data/hearing.ts'

function streamed(frames, chunkSize = 7) {
  const bytes = new TextEncoder().encode(frames)
  return new Response(new ReadableStream({
    start(controller) {
      for (let i = 0; i < bytes.length; i += chunkSize) controller.enqueue(bytes.slice(i, i + chunkSize))
      controller.close()
    },
  }), { headers: { 'Content-Type': 'text/event-stream' } })
}

const result = { hearing_id: 'a'.repeat(32), verdict: { result: '证据不足' }, events: [] }

test('Chinese events survive split UTF-8, CRLF, and multiple frames', async () => {
  const event = { seq: 1, type: 'speech', agent: 'judge', phase: 'opening', round: 1, text: '开庭。请核验证据。' }
  const frames = `: keepalive\r\n\r\ndata: ${JSON.stringify(event)}\r\n\r\ndata: ${JSON.stringify({ done: true, result })}\r\n\r\n`
  const events = []
  assert.deepEqual(await consumeHearingStream(streamed(frames, 1), (item) => events.push(item)), result)
  assert.deepEqual(events, [event])
})

test('a dropped stream never becomes a completed verdict', async () => {
  const frames = 'data: {"seq":1,"type":"speech","text":"still running"}\n\n'
  await assert.rejects(consumeHearingStream(streamed(frames), () => {}), /连接中断/)
})

test('server error frame and HTTP errors surface as failures', async () => {
  await assert.rejects(consumeHearingStream(streamed('data: {"error":"页面取证失败"}\n\n'), () => {}), /页面取证失败/)
  await assert.rejects(consumeHearingStream(new Response('{"error":"网址格式不正确"}', { status: 400 }), () => {}), /网址格式不正确/)
})

test('an incomplete final report is rejected', async () => {
  await assert.rejects(consumeHearingStream(streamed('data: {"done":true,"result":{}}\n\n'), () => {}), /格式不完整/)
})

test('disabled models do not send an API key; enabled models send it to the backend', async (context) => {
  const bodies = []
  context.mock.method(globalThis, 'fetch', async (_url, options) => {
    bodies.push(JSON.parse(options.body))
    return streamed(`data: ${JSON.stringify({ done: true, result })}\n\n`)
  })
  const settings = { ...DEFAULT_SETTINGS, api_key: 'test-secret' }
  await startHearing('https://example.com/', settings, () => {}, new AbortController().signal)
  await startHearing('https://example.com/', { ...settings, agent_enabled: true }, () => {}, new AbortController().signal)
  assert.equal('api_key' in bodies[0], false)
  assert.equal(bodies[1].api_key, 'test-secret')
})

test('URL normalization accepts paths but rejects unsupported protocols and credentials', () => {
  assert.equal(normalizeUrl(' example.com/path?a=1#fragment '), 'https://example.com/path?a=1')
  for (const value of ['ftp://example.com', 'https://user:password@example.com', 'https://example.com:8080', 'localhost', '']) {
    assert.equal(normalizeUrl(value), null)
  }
})
