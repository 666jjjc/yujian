import layoutJson from './layout.json'
import bgEmpty from './court-bg-empty.png'
import charUrl from './char-url.png'
import charHtml from './char-html.png'
import charSemantic from './char-semantic.png'
import charBrand from './char-brand.png'
import charModerator from './char-moderator.png'
import charJudge from './char-judge.png'
import charJudgeNod from './char-judge-nod.png'
import furnPlateJudge from './furn-plate-judge.png'
import furnPlateSides from './furn-plate-sides.png'
import furnPlateModerator from './furn-plate-moderator.png'
import furnNameplates from './furn-nameplates.png'
import furnLaptopHtml from './furn-laptop-html.png'
import furnLaptopModerator from './furn-laptop-moderator.png'
import propLinkCard from './prop-link-card.png'
import propClipboard from './prop-clipboard.png'

export const SCENE_W = 1672
export const SCENE_H = 941

export interface LayerBox {
  x: number
  y: number
  w: number
  h: number
  origin?: [number, number]
}

export interface CourtLayout {
  view: [number, number]
  characters: Record<string, LayerBox>
  furniture: Record<string, LayerBox>
  props: Record<string, { w: number; h: number }>
  anchors: Record<string, { left: number; top: number; side: 'left' | 'right' }>
}

export const courtLayout = layoutJson as unknown as CourtLayout

export const courtAssets = {
  bg: bgEmpty,
  characters: {
    url: charUrl,
    html: charHtml,
    semantic: charSemantic,
    brand: charBrand,
    moderator: charModerator,
    judge: charJudge,
    judgeNod: charJudgeNod,
  },
  furniture: {
    plateJudge: furnPlateJudge,
    plateSides: furnPlateSides,
    plateModerator: furnPlateModerator,
    nameplates: furnNameplates,
    laptopHtml: furnLaptopHtml,
    laptopModerator: furnLaptopModerator,
  },
  props: {
    linkCard: propLinkCard,
    clipboard: propClipboard,
  },
} as const
