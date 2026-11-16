import type { AgentId, HearingPhase } from './hearing'

export interface CharPose {
  x: number
  y: number
  rotate: number
  scale: number
  nod: number
  gavel: number
}

export interface PropPose {
  visible: number
  left: number
  top: number
  rotate: number
  scale: number
}

export interface SlipPose {
  visible: number
  left: number
  top: number
  scale: number
}

export interface ScenePoses {
  chars: Record<AgentId, CharPose>
  linkCard: PropPose
  clipboard: PropPose
  slips: Record<'url' | 'html' | 'semantic' | 'brand', SlipPose>
  laptopHtmlBounce: number
}

const REST: CharPose = { x: 0, y: 0, rotate: 0, scale: 1, nod: 0, gavel: 0 }

function clamp(t: number, a = 0, b = 1): number {
  return Math.min(b, Math.max(a, t))
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t
}

function smooth(t: number): number {
  const x = clamp(t)
  return x * x * (3 - 2 * x)
}

/** Smooth 0→1→0 over [start, mid, end]. */
function bump(elapsed: number, start: number, mid: number, end: number): number {
  if (elapsed <= start || elapsed >= end) return 0
  if (elapsed < mid) return smooth((elapsed - start) / (mid - start))
  return 1 - smooth((elapsed - mid) / (end - mid))
}

/** Smooth 0→1 over [start, end], holds after. */
function rise(elapsed: number, start: number, end: number): number {
  if (elapsed <= start) return 0
  if (elapsed >= end) return 1
  return smooth((elapsed - start) / (end - start))
}

function mixPose(a: CharPose, b: Partial<CharPose>, t: number): CharPose {
  const k = smooth(t)
  return {
    x: lerp(a.x, b.x ?? a.x, k),
    y: lerp(a.y, b.y ?? a.y, k),
    rotate: lerp(a.rotate, b.rotate ?? a.rotate, k),
    scale: lerp(a.scale, b.scale ?? a.scale, k),
    nod: lerp(a.nod, b.nod ?? a.nod, k),
    gavel: lerp(a.gavel, b.gavel ?? a.gavel, k),
  }
}

function withBreathe(
  pose: CharPose,
  elapsed: number,
  offset: number,
  amount: number,
): CharPose {
  const wave = Math.sin(elapsed / 700 + offset) * amount
  return { ...pose, y: pose.y + wave }
}

export function sampleScene(elapsed: number, reduced: boolean): ScenePoses {
  if (reduced) return restScene()

  // Opening settle + breathe
  const open = rise(elapsed, 0, 800)

  // URL leans toward HTML and holds out a card (storyboard 1)
  const urlLean = bump(elapsed, 3800, 6200, 9300)
  const htmlLook = bump(elapsed, 4600, 6800, 9800)
  // HTML presents, laptop bounces
  const htmlTalk = bump(elapsed, 9600, 11200, 13800)
  // Semantic leans toward Brand with the paper (storyboard 2)
  const semLean = bump(elapsed, 14300, 16200, 18800)
  const brandLook = bump(elapsed, 15000, 16800, 19400)
  // Brand presents the shield
  const brandTalk = bump(elapsed, 19200, 20800, 23200)
  // Moderator lifts a clipboard toward the Judge (storyboard 3)
  const modPresent = bump(elapsed, 23800, 25800, 29200)
  // Judge reviews, nods, then a modest gavel beat
  const judgeReview = bump(elapsed, 29200, 30400, 33600)
  const judgeNod = bump(elapsed, 30800, 31600, 33200)
  const gavelDown = bump(elapsed, 31800, 32200, 32800)

  const url = withBreathe(
    mixPose(REST, { x: 14, y: 2, rotate: 9, scale: 1.03 }, urlLean),
    elapsed,
    0.2,
    lerp(1.6, 0.4, urlLean),
  )
  const html = withBreathe(
    mixPose(
      mixPose(REST, { x: -8, y: 1, rotate: -7, scale: 1.02 }, htmlLook),
      { x: 4, y: -3, rotate: -2, scale: 1.04 },
      htmlTalk,
    ),
    elapsed,
    1.1,
    lerp(1.4, 0.3, Math.max(htmlLook, htmlTalk)),
  )
  const semantic = withBreathe(
    mixPose(REST, { x: 16, y: 3, rotate: 8, scale: 1.03 }, semLean),
    elapsed,
    1.8,
    lerp(1.5, 0.4, semLean),
  )
  const brand = withBreathe(
    mixPose(
      mixPose(REST, { x: -10, y: 1, rotate: -8, scale: 1.02 }, brandLook),
      { x: 3, y: -4, rotate: 4, scale: 1.05 },
      brandTalk,
    ),
    elapsed,
    2.4,
    lerp(1.5, 0.3, Math.max(brandLook, brandTalk)),
  )
  const moderator = withBreathe(
    mixPose(REST, { y: -8, rotate: -3, scale: 1.04 }, modPresent),
    elapsed,
    0.7,
    lerp(1.8, 0.5, modPresent),
  )
  const judge = withBreathe(
    mixPose(
      mixPose(REST, { y: 3, rotate: 2, scale: 1.01 }, judgeReview),
      { y: 6, rotate: 5, nod: 1, gavel: 0, scale: 1.02 },
      judgeNod,
    ),
    elapsed,
    0.05,
    lerp(1.2, 0.2, Math.max(judgeReview, judgeNod)),
  )
  judge.gavel = gavelDown
  // a little extra downward dip when the gavel lands
  judge.y += gavelDown * 4
  judge.rotate += gavelDown * -3

  // Neighbour reactions
  html.rotate += urlLean * -2
  brand.rotate += semLean * -2
  // Judge watches Moderator present
  judge.rotate += modPresent * 2
  judge.y += modPresent * 1.5

  // Link card travels from URL's right hand toward HTML
  const cardT = rise(elapsed, 4000, 5200) * (1 - rise(elapsed, 8600, 9600))
  const cardTravel = rise(elapsed, 4800, 7000)
  const linkCard: PropPose = {
    visible: cardT * open,
    left: lerp(17.2, 23.6, cardTravel),
    top: lerp(45.5, 41.5, cardTravel),
    rotate: lerp(-8, 6, cardTravel),
    scale: lerp(0.86, 1, cardTravel),
  }

  // Clipboard rises from Moderator toward Judge
  const clipT = rise(elapsed, 23800, 24800) * (1 - rise(elapsed, 28400, 29600))
  const clipLift = rise(elapsed, 24400, 26200)
  const clipboard: PropPose = {
    visible: clipT * open,
    left: lerp(56.8, 58.4, clipLift),
    top: lerp(49.5, 34.5, clipLift),
    rotate: lerp(-6, 4, clipLift),
    scale: lerp(0.9, 1.05, clipLift),
  }

  // Evidence slips appear with each finding; they sit near the agents, not in the window niches
  const slips: ScenePoses['slips'] = {
    url: {
      visible: rise(elapsed, 5600, 6600),
      left: 4.6,
      top: 68.5,
      scale: 1,
    },
    html: {
      visible: rise(elapsed, 10800, 11800),
      left: 25.4,
      top: 68.0,
      scale: 1,
    },
    semantic: {
      visible: rise(elapsed, 16000, 17000),
      left: 67.8,
      top: 67.5,
      scale: 1,
    },
    brand: {
      visible: rise(elapsed, 20600, 21600),
      left: 84.6,
      top: 68.5,
      scale: 1,
    },
  }

  return {
    chars: { url, html, semantic, brand, moderator, judge },
    linkCard,
    clipboard,
    slips,
    laptopHtmlBounce: htmlTalk,
  }
}

export function restScene(): ScenePoses {
  const hidden: PropPose = {
    visible: 0,
    left: 0,
    top: 0,
    rotate: 0,
    scale: 1,
  }
  const noSlip: SlipPose = { visible: 0, left: 0, top: 0, scale: 1 }
  return {
    chars: {
      url: { ...REST },
      html: { ...REST },
      semantic: { ...REST },
      brand: { ...REST },
      moderator: { ...REST },
      judge: { ...REST },
    },
    linkCard: { ...hidden },
    clipboard: { ...hidden },
    slips: {
      url: { ...noSlip },
      html: { ...noSlip },
      semantic: { ...noSlip },
      brand: { ...noSlip },
    },
    laptopHtmlBounce: 0,
  }
}

export function completedScene(): ScenePoses {
  // After the hearing: agents rest, findings remain as quiet slips, no traveling props
  const scene = restScene()
  scene.slips.url = { visible: 1, left: 4.6, top: 68.5, scale: 0.92 }
  scene.slips.html = { visible: 1, left: 25.4, top: 68.0, scale: 0.92 }
  scene.slips.semantic = { visible: 1, left: 67.8, top: 67.5, scale: 0.92 }
  scene.slips.brand = { visible: 1, left: 84.6, top: 68.5, scale: 0.92 }
  return scene
}

export function phaseMotionName(phase: HearingPhase): string {
  return phase
}
