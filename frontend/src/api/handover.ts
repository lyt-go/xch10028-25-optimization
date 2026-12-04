/** 失联摄影交件单（中断恢复）专用接口封装。 */
import { request } from './client'

export type HandoverCheck = {
  code: string
  state?: string
  state_label?: string
  blocked?: boolean
  message: string
  [key: string]: unknown
}

export type HandoverReceipt = {
  回执编号?: string
  交件单号?: string
  影像编号?: string
  原待匹配编号?: string
  本探方?: string
  图纸员现在可交哪份材料?: string
  图纸员现在可交材料?: string
  可交材料明细?: Array<Record<string, unknown>>
  后续匹配须查的现场照片?: Array<Record<string, unknown>>
  后续匹配须查照片编号?: string[]
  归档凭据?: { 凭据编号?: string; 状态?: string } | null
  办理提示?: string[]
  [key: string]: unknown
}

export type HandoverTicket = {
  id: number
  交件单号: string
  影像编号: string
  临时编号?: string
  待匹配编号?: string
  本探方: string
  正式遗迹编号?: string
  交件人?: string
  绘图员?: string
  传输状态?: string
  已传数量?: number
  总数量?: number
  传输完整?: boolean
  编号核验状态?: string
  照片记录id?: number | null
  绘图记录id?: number | null
  绘图扫描状态?: string
  归档凭据编号?: string
  status: string
  pending?: boolean
  abnormal?: boolean
  备注说明?: string
  事件日志?: Array<{ 时间: string; 事件: string; 说明?: string }>
  [key: string]: unknown
}

export type HandoverDetail = {
  ok: boolean
  ticket: HandoverTicket
  photo_archive: Record<string, unknown> | null
  drawing_archive: Record<string, unknown> | null
  archives: { photo: Record<string, unknown> | null; drawing: Record<string, unknown> | null }
  checks: {
    photo: HandoverCheck
    drawing: HandoverCheck
    feature: HandoverCheck
    summary: string
    next_actions?: Array<{ action: string; hint: string; endpoint: string }>
    result_codes?: Record<string, string>
  }
  receipt: HandoverReceipt
  message?: string
}

export type HandoverResult = HandoverDetail & {
  ok: boolean
  duplicate?: boolean
  complete?: boolean
  message: string
  credential?: { 凭据编号?: string; [key: string]: unknown }
  drawing_entry?: Record<string, unknown> | null
  photo_entry?: Record<string, unknown> | null
  scan_check?: Record<string, unknown>
  match?: {
    code: string
    trench: string
    scoped: Array<Record<string, unknown>>
    foreign: Array<Record<string, unknown>>
  }
}

async function post<T>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  const response = await request(`/api${path}`, { method: 'POST', body: JSON.stringify(body) })
  const data = await response.json().catch(() => ({}))
  if (!response.ok && data?.detail) throw new Error(String(data.detail))
  return data as T
}

async function get<T>(path: string): Promise<T> {
  const response = await request(`/api${path}`)
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(String(data?.detail ?? `接口返回 ${response.status}`))
  }
  return (await response.json()) as T
}

export function listTickets(): Promise<{ ok: boolean; items: HandoverTicket[]; total: number }> {
  return get('/photo-handover/tickets?size=200')
}

export function registerTicket(values: Record<string, unknown>): Promise<HandoverResult> {
  return post('/photo-handover/tickets', values)
}

export function ticketDetail(ref: string | number): Promise<HandoverDetail> {
  return get(`/photo-handover/tickets/${encodeURIComponent(String(ref))}`)
}

export function resumeTransfer(ref: string | number, body: Record<string, unknown> = {}): Promise<HandoverResult> {
  return post(`/photo-handover/tickets/${encodeURIComponent(String(ref))}/resume`, body)
}

export function submitDrawing(ref: string | number, body: Record<string, unknown>): Promise<HandoverResult> {
  return post(`/photo-handover/tickets/${encodeURIComponent(String(ref))}/drawing`, body)
}

export function verifyMatch(ref: string | number, body: Record<string, unknown> = {}): Promise<HandoverResult> {
  return post(`/photo-handover/tickets/${encodeURIComponent(String(ref))}/verify-match`, body)
}

export function resolveFormal(ref: string | number, formalCode: string): Promise<HandoverResult> {
  return post(`/photo-handover/tickets/${encodeURIComponent(String(ref))}/resolve-formal`, {
    formal_code: formalCode,
  })
}

export function completeArchive(ref: string | number): Promise<HandoverResult> {
  return post(`/photo-handover/tickets/${encodeURIComponent(String(ref))}/complete-archive`, {})
}
