<template>
  <section class="page handover-page" data-module="photo_handover">
    <header class="page-head">
      <div>
        <h2>失联摄影交件恢复</h2>
        <p class="page-desc">
          野外临时底片传输中断后，归档员凭「失联摄影交件单」接续原交件：恢复原片传输、
          受理绘图员补报的现场剖面图扫描、按本探方核定正式遗迹号，复传后摄影与绘图两条档案
          都能按原交件单号查到，同一交件不会重复登记成两个归档结果。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="handover-refresh" type="button" @click="reload">刷新交件单</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">交件单总数</span><strong class="stat-value">{{ tickets.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">传输中断</span><strong class="stat-value warn">{{ countStatus('传输中断') }}</strong></article>
      <article class="stat-card"><span class="stat-label">复传完成待核号</span><strong class="stat-value">{{ countStatus('复传完成') }}</strong></article>
      <article class="stat-card"><span class="stat-label">续办归档完成</span><strong class="stat-value ok">{{ countStatus('续办归档完成') }}</strong></article>
    </div>

    <p v-if="banner.text" class="banner" :class="banner.kind" data-testid="handover-banner">{{ banner.text }}</p>

    <!-- 登记中断交件单 -->
    <form class="handover-form" data-testid="handover-create-form" @submit.prevent="submitCreate">
      <h3>登记中断交件单（IMG 原片上传一半时开立）</h3>
      <div class="form-grid">
        <label class="create-field"><span>影像/底片编号 *</span>
          <input v-model="createForm.影像编号" data-testid="create-影像编号" placeholder="如 IMG-713" required />
        </label>
        <label class="create-field"><span>野外临时编号 / 原待匹配编号</span>
          <input v-model="createForm.临时编号" data-testid="create-临时编号" placeholder="如 FIELD-713" />
        </label>
        <label class="create-field"><span>本探方编号 *（跨探方同号核验范围）</span>
          <input v-model="createForm.本探方" data-testid="create-本探方" placeholder="如 TREN-0003" required />
        </label>
        <label class="create-field"><span>交件人（归档员/摄影组）</span>
          <input v-model="createForm.交件人" data-testid="create-交件人" placeholder="如 归档员甲" />
        </label>
        <label class="create-field"><span>已传分片</span>
          <input v-model.number="createForm.已传数量" type="number" min="0" data-testid="create-已传数量" placeholder="1" />
        </label>
        <label class="create-field"><span>总分片</span>
          <input v-model.number="createForm.总数量" type="number" min="0" data-testid="create-总数量" placeholder="2" />
        </label>
        <label class="create-field span-2"><span>后续匹配须查的现场照片编号（逗号分隔）</span>
          <input v-model="createForm.现场照片清单" data-testid="create-现场照片清单" placeholder="IMG-713, IMG-713-2" />
        </label>
        <label class="create-field span-2"><span>中断原因 / 备注</span>
          <input v-model="createForm.中断原因" data-testid="create-中断原因" placeholder="野外临时底片传输失败，上传一半中断" />
        </label>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="handover-create-submit" type="submit" :disabled="busy">
          {{ busy ? '处理中…' : '开立失联摄影交件单' }}
        </button>
      </div>
    </form>

    <!-- 交件单列表 -->
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>交件单号</th><th>影像编号</th><th>临时号</th><th>本探方</th><th>单据状态</th>
            <th>传输进度</th><th>编号核验</th><th>绘图扫描</th><th>归档凭据</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="t in tickets" :key="String(t.id)" :data-testid="`handover-row-${t.id}`" :data-status="String(t.status)">
            <td><button class="link strong" type="button" :data-testid="`handover-detail-${t.id}`" @click="openDetail(t)">{{ t.交件单号 }}</button></td>
            <td>{{ t.影像编号 }}</td>
            <td>{{ t.临时编号 || t.待匹配编号 || '—' }}</td>
            <td>{{ t.本探方 }}</td>
            <td><span class="badge" :class="badgeClass(t.status)">{{ t.status }}</span></td>
            <td>{{ t.传输完整 ? '已传完' : `${t.已传数量 ?? 0}/${t.总数量 ?? '?'}` }} · {{ t.传输状态 || '中断' }}</td>
            <td>{{ t.编号核验状态 || '未核' }}<template v-if="t.正式遗迹编号"> → {{ t.正式遗迹编号 }}</template></td>
            <td>{{ t.绘图扫描状态 || '缺图' }}</td>
            <td>{{ t.归档凭据编号 || '—' }}</td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`act-resume-${t.id}`" @click="quickResume(t)">恢复传输</button>
              <button class="link" type="button" :data-testid="`act-drawing-${t.id}`" @click="openDrawing(t)">补报剖面图</button>
              <button class="link" type="button" :data-testid="`act-verify-${t.id}`" @click="quickVerify(t)">核验匹配号</button>
              <button class="link" type="button" :data-testid="`act-formal-${t.id}`" @click="openFormal(t)">核定正式号</button>
              <button class="link" type="button" :data-testid="`act-archive-${t.id}`" @click="quickArchive(t)">完成归档</button>
            </td>
          </tr>
          <tr v-if="!tickets.length">
            <td colspan="10" class="empty-state">暂无失联摄影交件单；遇到底片传输中断时，先在上方开立交件单保留续办位置</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 交件单详情 / 回执 -->
    <section v-if="detail" class="detail-panel" data-testid="handover-detail-panel">
      <div class="detail-head">
        <h3>交件单 {{ detail.ticket.交件单号 }} 的续办回执</h3>
        <button class="btn ghost" type="button" @click="detail = null">关闭详情</button>
      </div>

      <div class="check-grid">
        <article class="check-card" :class="checkClass(detail.checks.photo)">
          <header><strong>影像侧</strong><span class="code">{{ detail.checks.photo.code }}</span></header>
          <p>{{ detail.checks.photo.message }}</p>
        </article>
        <article class="check-card" :class="checkClass(detail.checks.drawing)">
          <header><strong>图纸侧</strong><span class="code">{{ detail.checks.drawing.code }}</span></header>
          <p>{{ detail.checks.drawing.message }}</p>
        </article>
        <article class="check-card" :class="checkClass(detail.checks.feature)">
          <header><strong>编号匹配（本探方限定）</strong><span class="code">{{ detail.checks.feature.code }}</span></header>
          <p>{{ detail.checks.feature.message }}</p>
        </article>
      </div>

      <div class="receipt-box" data-testid="handover-receipt">
        <h4>归档回执要点</h4>
        <p class="receipt-line"><span class="receipt-tag">图纸员现在可交</span>{{ detail.receipt['图纸员现在可交哪份材料'] }}</p>
        <p class="receipt-line">
          <span class="receipt-tag">后续匹配须查现场照片</span>
          <span v-for="(p, i) in detail.receipt['后续匹配须查的现场照片'] ?? []" :key="i" class="photo-chip">
            {{ p['现场照片编号'] }}<em v-if="p['角色']">（{{ p['角色'] }}）</em>
          </span>
        </p>
        <ul v-if="detail.receipt['办理提示']" class="hint-list">
          <li v-for="(hint, i) in detail.receipt['办理提示']" :key="i">{{ hint }}</li>
        </ul>
      </div>

      <div class="archive-grid">
        <article class="archive-card" data-testid="handover-photo-archive">
          <h4>摄影档案（原片）</h4>
          <template v-if="detail.photo_archive">
            <dl>
              <dt>记录 id</dt><dd>#{{ detail.photo_archive.id }}</dd>
              <dt>拍摄对象</dt><dd>{{ detail.photo_archive['拍摄对象'] }}</dd>
              <dt>状态</dt><dd>{{ detail.photo_archive.status }}</dd>
              <dt>归档凭据</dt><dd>{{ detail.photo_archive['归档凭据编号'] || detail.ticket.归档凭据编号 || '未出具' }}</dd>
            </dl>
          </template>
          <p v-else class="empty-state">复传完成后在此唯一登记摄影档案</p>
        </article>
        <article class="archive-card" data-testid="handover-drawing-archive">
          <h4>绘图档案（现场剖面图）</h4>
          <template v-if="detail.drawing_archive">
            <dl>
              <dt>记录 id</dt><dd>#{{ detail.drawing_archive.id }}</dd>
              <dt>绘图编号</dt><dd>{{ detail.drawing_archive['绘图编号'] }}</dd>
              <dt>类型/对象</dt><dd>{{ detail.drawing_archive['绘图类型'] }} / {{ detail.drawing_archive['绘图对象'] }}</dd>
              <dt>状态</dt><dd>{{ detail.drawing_archive.status }}</dd>
            </dl>
          </template>
          <p v-else class="empty-state">缺图：绘图员可凭交件单补报并扫描</p>
        </article>
      </div>

      <div v-if="detail.ticket.事件日志?.length" class="event-log">
        <h4>续办事件</h4>
        <ul>
          <li v-for="(ev, i) in [...(detail.ticket.事件日志 ?? [])].reverse()" :key="i">
            <time>{{ ev.时间 }}</time><strong>{{ ev.事件 }}</strong><span>{{ ev.说明 }}</span>
          </li>
        </ul>
      </div>
    </section>

    <!-- 补报剖面图弹窗 -->
    <div v-if="drawingModal.open" class="modal-backdrop" data-testid="drawing-modal">
      <form class="modal" @submit.prevent="submitDrawing">
        <h3>绘图员凭交件单补报现场剖面图</h3>
        <p class="page-desc">交件单 {{ drawingModal.refNo }} 关联原待匹配编号 {{ drawingModal.tempCode }}；中断期间扫描归档可办。</p>
        <label class="create-field"><span>绘图编号</span>
          <input v-model="drawingModal.form.绘图编号" data-testid="drawing-code" :placeholder="`DRAW-${drawingModal.tempCode || '713'}-PROFILE`" />
        </label>
        <label class="create-field"><span>绘图类型</span>
          <input v-model="drawingModal.form.绘图类型" data-testid="drawing-type" placeholder="现场剖面图" />
        </label>
        <label class="create-field"><span>绘图人</span>
          <input v-model="drawingModal.form.绘图人" data-testid="drawing-person" placeholder="绘图员" />
        </label>
        <label class="create-field"><span>绘图比例</span>
          <input v-model="drawingModal.form.绘图比例" data-testid="drawing-scale" placeholder="1:50" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="drawingModal.open = false">取消</button>
          <button class="btn primary" data-testid="drawing-submit" type="submit" :disabled="busy">受理补报并扫描</button>
        </div>
      </form>
    </div>

    <!-- 核定正式遗迹号弹窗 -->
    <div v-if="formalModal.open" class="modal-backdrop" data-testid="formal-modal">
      <form class="modal" @submit.prevent="submitFormal">
        <h3>核定正式遗迹编号</h3>
        <p class="page-desc">交件单 {{ formalModal.refNo }} 限定本探方 {{ formalModal.trench }}；其他探方用过的同号不能领取本片归档资格。</p>
        <label class="create-field"><span>正式遗迹编号（须已在遗迹记录中属于本探方）</span>
          <input v-model="formalModal.code" data-testid="formal-code" placeholder="如 FEAT-0713" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="formalModal.open = false">取消</button>
          <button class="btn primary" data-testid="formal-submit" type="submit" :disabled="busy">核定并挂接两条档案</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import {
  completeArchive,
  listTickets,
  registerTicket,
  resolveFormal,
  resumeTransfer,
  submitDrawing as apiSubmitDrawing,
  ticketDetail,
  verifyMatch,
  type HandoverDetail,
  type HandoverTicket,
} from '@/api/handover'

const tickets = ref<HandoverTicket[]>([])
const detail = ref<HandoverDetail | null>(null)
const busy = ref(false)
const banner = reactive<{ kind: 'ok' | 'error' | ''; text: string }>({ kind: '', text: '' })
const selectedRef = ref<string | number | null>(null)

const createForm = reactive({
  影像编号: '',
  临时编号: '',
  本探方: '',
  交件人: '',
  已传数量: 1 as number | undefined,
  总数量: 2 as number | undefined,
  现场照片清单: '',
  中断原因: '',
})

const drawingModal = reactive({
  open: false,
  ref: '' as string | number,
  refNo: '',
  tempCode: '',
  form: reactive({ 绘图编号: '', 绘图类型: '现场剖面图', 绘图人: '', 绘图比例: '' }),
})

const formalModal = reactive({ open: false, ref: '' as string | number, refNo: '', trench: '', code: '' })

function showBanner(kind: 'ok' | 'error', text: string) {
  banner.kind = kind
  banner.text = text
}

function countStatus(status: string): number {
  return tickets.value.filter((t) => t.status === status).length
}

function badgeClass(status: string): string {
  if (status === '续办归档完成') return 'badge-green'
  if (status === '传输中断') return 'badge-red'
  if (status === '正式号已核') return 'badge-blue'
  return 'badge-amber'
}

function checkClass(check: { code?: string; blocked?: boolean }): string {
  if (check.code === 'FEATURE_CODE_CROSS_TRENCH_COLLISION') return 'check-block'
  if (check.blocked) return 'check-warn'
  if ((check.code ?? '').startsWith('PHOTO_ARCHIVED') || (check.code ?? '').startsWith('DRAWING_ARCHIVED')) return 'check-ok'
  return 'check-info'
}

async function reload() {
  try {
    const payload = await listTickets()
    tickets.value = payload.items
    if (selectedRef.value !== null) {
      try {
        detail.value = await ticketDetail(selectedRef.value)
      } catch {
        detail.value = null
      }
    }
  } catch (error) {
    showBanner('error', error instanceof Error ? error.message : '交件单列表读取失败')
  }
}

async function openDetail(t: HandoverTicket) {
  selectedRef.value = t.交件单号
  try {
    detail.value = await ticketDetail(t.交件单号)
  } catch (error) {
    showBanner('error', error instanceof Error ? error.message : '交件单详情读取失败')
  }
}

async function refreshSelected() {
  await reload()
  if (selectedRef.value !== null) {
    try {
      detail.value = await ticketDetail(selectedRef.value)
    } catch {
      /* 详情可选 */
    }
  }
}

async function runAction(label: string, ref: string | number, fn: () => Promise<{ ok: boolean; message?: string }>) {
  busy.value = true
  try {
    const result = await fn()
    if (result.ok === false) {
      showBanner('error', `${label}未完成：${result.message || '业务校验未通过'}`)
    } else {
      showBanner('ok', result.message || `${label}已完成`)
    }
    await refreshSelected()
  } catch (error) {
    showBanner('error', error instanceof Error ? error.message : `${label}失败`)
  } finally {
    busy.value = false
  }
}

async function submitCreate() {
  if (!createForm.影像编号.trim() || !createForm.本探方.trim()) {
    showBanner('error', '影像编号与本探方为必填项')
    return
  }
  busy.value = true
  try {
    const payload: Record<string, unknown> = {
      影像编号: createForm.影像编号.trim(),
      临时编号: createForm.临时编号.trim(),
      本探方: createForm.本探方.trim(),
      交件人: createForm.交件人.trim(),
      已传数量: createForm.已传数量 ?? 0,
      总数量: createForm.总数量 ?? 0,
      现场照片清单: createForm.现场照片清单.trim(),
      中断原因: createForm.中断原因.trim(),
    }
    const result = await registerTicket(payload)
    if (result.ok === false) {
      showBanner('error', result.message)
      return
    }
    showBanner('ok', result.message || '交件单已登记')
    createForm.影像编号 = ''
    createForm.临时编号 = ''
    createForm.本探方 = ''
    createForm.交件人 = ''
    createForm.现场照片清单 = ''
    createForm.中断原因 = ''
    createForm.已传数量 = 1
    createForm.总数量 = 2
    await reload()
    selectedRef.value = result.ticket.交件单号
    detail.value = result as unknown as HandoverDetail
  } catch (error) {
    showBanner('error', error instanceof Error ? error.message : '登记失败')
  } finally {
    busy.value = false
  }
}

function openDrawing(t: HandoverTicket) {
  drawingModal.ref = t.交件单号
  drawingModal.refNo = t.交件单号
  drawingModal.tempCode = t.临时编号 || t.待匹配编号 || t.影像编号
  drawingModal.form.绘图编号 = ''
  drawingModal.form.绘图类型 = '现场剖面图'
  drawingModal.form.绘图人 = t.绘图员 || ''
  drawingModal.form.绘图比例 = ''
  drawingModal.open = true
}

async function submitDrawing() {
  const ref = drawingModal.ref
  const body: Record<string, unknown> = {
    绘图类型: drawingModal.form.绘图类型 || '现场剖面图',
    绘图人: drawingModal.form.绘图人,
    绘图比例: drawingModal.form.绘图比例,
  }
  if (drawingModal.form.绘图编号.trim()) body.绘图编号 = drawingModal.form.绘图编号.trim()
  drawingModal.open = false
  await runAction('绘图补报扫描', ref, () => apiSubmitDrawing(ref, body))
}

function openFormal(t: HandoverTicket) {
  formalModal.ref = t.交件单号
  formalModal.refNo = t.交件单号
  formalModal.trench = t.本探方
  formalModal.code = t.正式遗迹编号 || ''
  formalModal.open = true
}

async function submitFormal() {
  const code = formalModal.code.trim()
  if (!code) return
  const ref = formalModal.ref
  formalModal.open = false
  await runAction('核定正式遗迹号', ref, () => resolveFormal(ref, code))
}

function quickResume(t: HandoverTicket) {
  selectedRef.value = t.交件单号
  void runAction('恢复传输', t.交件单号, () => resumeTransfer(t.交件单号, { complete: true }))
}

function quickVerify(t: HandoverTicket) {
  selectedRef.value = t.交件单号
  void runAction('核验待匹配编号', t.交件单号, () => verifyMatch(t.交件单号, {}))
}

function quickArchive(t: HandoverTicket) {
  selectedRef.value = t.交件单号
  void runAction('完成摄影归档', t.交件单号, () => completeArchive(t.交件单号))
}

onMounted(() => {
  void reload()
})
</script>

<style scoped>
.handover-form {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  margin: 14px 0;
}
.handover-form h3 { margin: 0 0 12px; font-size: 15px; color: #344e40; }
.form-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px 14px; }
.form-grid .span-2 { grid-column: span 2; }
.strong { font-weight: 700; }
.banner { padding: 10px 14px; border-radius: 8px; font-size: 13px; margin: 10px 0; }
.banner.ok { background: #e8f5e9; color: #1b5e20; border: 1px solid #a5d6a7; }
.banner.error { background: #fdecea; color: #b42318; border: 1px solid #f5c2c0; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; white-space: nowrap; }
.badge-green { background: #e8f5e9; color: #2e7d32; }
.badge-red { background: #fdecea; color: #b42318; }
.badge-blue { background: #e3f2fd; color: #1565c0; }
.badge-amber { background: #fff3e0; color: #e65100; }
.stat-value.warn { color: #e65100; }
.stat-value.ok { color: #2e7d32; }
.detail-panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 18px; margin-top: 16px; }
.detail-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.detail-head h3 { margin: 0; font-size: 17px; }
.check-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.check-card { border: 1px solid var(--border); border-radius: 8px; padding: 12px; background: #fafbfc; }
.check-card header { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.check-card .code { font-family: monospace; font-size: 11px; color: var(--muted); word-break: break-all; }
.check-card p { margin: 8px 0 0; font-size: 13px; line-height: 1.6; }
.check-warn { border-left: 4px solid #ef6c00; background: #fff8f1; }
.check-block { border-left: 4px solid #c62828; background: #fdf3f2; }
.check-ok { border-left: 4px solid #2e7d32; background: #f3faf4; }
.check-info { border-left: 4px solid #1565c0; }
.receipt-box { margin-top: 14px; border: 1px dashed #708c70; border-radius: 8px; padding: 14px; background: #f6f9f4; }
.receipt-box h4 { margin: 0 0 10px; color: #344e40; }
.receipt-line { font-size: 13px; line-height: 1.8; margin: 6px 0; }
.receipt-tag { display: inline-block; min-width: 132px; font-weight: 700; color: #173c32; }
.photo-chip { display: inline-block; background: #e6ede7; border-radius: 6px; padding: 2px 8px; margin: 2px 4px 2px 0; font-size: 12px; }
.photo-chip em { color: var(--muted); font-style: normal; }
.hint-list { margin: 8px 0 0; padding-left: 20px; font-size: 12px; color: var(--muted); line-height: 1.7; }
.archive-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 14px; }
.archive-card { border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
.archive-card h4 { margin: 0 0 8px; font-size: 14px; color: #344e40; }
.archive-card dl { display: grid; grid-template-columns: 84px 1fr; gap: 4px 10px; margin: 0; font-size: 13px; }
.archive-card dt { color: var(--muted); }
.archive-card dd { margin: 0; word-break: break-all; }
.event-log { margin-top: 14px; }
.event-log h4 { margin: 0 0 8px; font-size: 14px; }
.event-log ul { list-style: none; margin: 0; padding: 0; max-height: 220px; overflow-y: auto; }
.event-log li { display: grid; grid-template-columns: 150px 180px 1fr; gap: 8px; font-size: 12px; padding: 6px 4px; border-bottom: 1px solid #eef2ee; }
.event-log time { color: var(--muted); }
@media (max-width: 1100px) {
  .form-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .check-grid, .archive-grid { grid-template-columns: 1fr; }
  .event-log li { grid-template-columns: 1fr; gap: 2px; }
}
</style>
