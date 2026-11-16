import urlImg from './url.png'
import htmlImg from './html.png'
import semanticImg from './semantic.png'
import brandImg from './brand.png'
import moderatorImg from './moderator.png'
import judgeImg from './judge.png'

export type AgentId =
  | 'url'
  | 'html'
  | 'semantic'
  | 'brand'
  | 'moderator'
  | 'judge'

export type AgentRole = 'investigator' | 'moderator' | 'judge'

export interface AgentMeta {
  id: AgentId
  name: string
  nameZh: string
  role: AgentRole
  src: string
  /** Idle animation personality */
  idle: 'peek' | 'type' | 'shake-paper' | 'shrug' | 'nod' | 'read'
}

export const AGENTS: Record<AgentId, AgentMeta> = {
  url: {
    id: 'url',
    name: 'URL',
    nameZh: 'URL 调查员',
    role: 'investigator',
    src: urlImg,
    idle: 'peek',
  },
  html: {
    id: 'html',
    name: 'HTML',
    nameZh: 'HTML 调查员',
    role: 'investigator',
    src: htmlImg,
    idle: 'type',
  },
  semantic: {
    id: 'semantic',
    name: 'Semantic',
    nameZh: '语义调查员',
    role: 'investigator',
    src: semanticImg,
    idle: 'shake-paper',
  },
  brand: {
    id: 'brand',
    name: 'Brand',
    nameZh: '品牌调查员',
    role: 'investigator',
    src: brandImg,
    idle: 'shrug',
  },
  moderator: {
    id: 'moderator',
    name: 'Moderator',
    nameZh: '协调员',
    role: 'moderator',
    src: moderatorImg,
    idle: 'read',
  },
  judge: {
    id: 'judge',
    name: 'Judge',
    nameZh: '法官',
    role: 'judge',
    src: judgeImg,
    idle: 'nod',
  },
}

export const AGENT_ORDER: AgentId[] = [
  'url',
  'html',
  'brand',
  'semantic',
  'moderator',
  'judge',
]
