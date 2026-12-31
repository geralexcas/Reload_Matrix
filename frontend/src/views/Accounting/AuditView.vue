<template>
  <section class="audit">
    <h1>{{ $t('accountingAudit.title') }}</h1>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="!company">Seleccione una empresa.</p>
    <template v-else-if="can('read')">
      <form class="filters" @submit.prevent="submit">
        <label>Período
          <select v-model="periodId" @change="choosePeriod">
            <option :value="null">Seleccione</option>
            <option v-for="p in configuration.periods" :key="p.id" :value="p.id">{{ p.start }} a {{ p.end }}{{ p.closed ? ' · Cerrado' : '' }}</option>
          </select>
        </label>
        <label>Corte <input v-model="cutoff" type="date" :min="period?.start" :max="period?.end" @change="refresh" /></label>
        <button v-if="can('run')" type="submit" :disabled="busy || !periodId || !cutoff || pending">Ejecutar controles</button>
        <button type="button" :disabled="busy || !periodId" @click="refresh">Actualizar</button>
      </form>
      <p v-if="!configuration.periods.length">Esta empresa todavía no tiene períodos fiscales.</p>
      <p v-else-if="!run">Aún no hay una ejecución para este corte.</p>
      <template v-else>
        <div class="summary" role="status">
          <strong>{{ label(run.state) }}</strong>
          <span v-if="run.stale">Evidencia desactualizada</span>
          <span v-if="run.finished_at">Último resultado {{ time(run.finished_at) }}</span>
          <span v-if="lastSuccessful">Última ejecución completa {{ time(lastSuccessful.finished_at) }}</span>
        </div>
        <ul class="controls">
          <li v-for="r in run.results" :key="r.control">
            <button type="button" @click="filterControl(r.control)">
              <strong>{{ r.control }} · {{ r.name }}</strong><span>{{ label(r.state) }}</span>
              <small>{{ r.detail }} · {{ r.tested }} comparaciones</small>
            </button>
          </li>
        </ul>
        <div v-if="can('close') && period && !period.closed" class="filters">
          <button :disabled="busy || pending" @click="checkClose(false)">Simular cierre</button>
          <button :disabled="busy || !preview?.eligible" @click="checkClose(true)">Cerrar período</button>
        </div>
        <ul v-if="preview?.obstacles?.length" aria-label="Obstáculos del cierre">
          <li v-for="(item, i) in preview.obstacles" :key="i">
            <button v-if="item.finding" @click="open(item.finding)">{{ item.control }} · {{ item.detail }}</button>
            <span v-else>{{ item.control }} {{ item.detail }}</span>
          </li>
        </ul>
      </template>
      <h2 v-if="periodId">Hallazgos</h2>
      <form v-if="periodId" class="filters" @submit.prevent="offset = 0; loadFindings()">
        <label>Control <select v-model="filters.control"><option value="">Todos</option><option v-for="i in 12" :key="i">{{ 'C' + String(i).padStart(2, '0') }}</option></select></label>
        <label>Severidad <select v-model="filters.severity"><option value="">Todas</option><option value="critical">Crítica</option><option value="warning">Advertencia</option></select></label>
        <label>Estado <select v-model="filters.state"><option value="">Todos</option><option v-for="s in findingStates" :key="s" :value="s">{{ label(s) }}</option></select></label>
        <label>Módulo <select v-model="filters.source"><option value="">Todos</option><option v-for="s in Object.keys(support)" :key="s" :value="s">{{ support[s][0] }}</option></select></label>
        <label>Documento <input v-model.number="filters.document" type="number" min="1" /></label>
        <label>Tercero <input v-model.number="filters.partner" type="number" min="1" /></label>
        <label>Cuenta <input v-model="filters.account" /></label>
        <label>Responsable <select v-model="filters.assignee"><option value="">Todos</option><option v-for="a in configuration.assignees" :key="a.id" :value="a.id">{{ a.name }}</option></select></label>
        <label>Buscar <input v-model="filters.search" maxlength="120" /></label>
        <button>Filtrar</button><button v-if="can('export')" type="button" @click="download">Exportar CSV</button>
      </form>
      <div v-if="periodId" class="table-wrap">
        <table>
          <thead><tr><th>Control</th><th>Hallazgo</th><th>Severidad</th><th>Estado</th><th>Esperado</th><th>Observado</th><th>Diferencia</th></tr></thead>
          <tbody><tr v-for="f in entries" :key="f.id">
            <td>{{ f.control }}</td><td><button @click="open(f.id)">{{ f.detail }}</button></td><td>{{ label(f.severity) }}</td><td>{{ label(f.state) }}</td>
            <td>{{ number(f.expected) }}</td><td>{{ number(f.observed) }}</td><td>{{ number(f.difference) }}</td>
          </tr></tbody>
        </table>
        <p v-if="!entries.length">Sin hallazgos para los filtros seleccionados.</p>
        <div v-if="total > limit" class="filters">
          <button :disabled="offset === 0" @click="page(-1)">Anterior</button><span>{{ offset + 1 }}–{{ Math.min(offset + limit, total) }} de {{ total }}</span>
          <button :disabled="offset + limit >= total" @click="page(1)">Siguiente</button>
        </div>
      </div>
      <aside v-if="selected" class="detail" aria-label="Detalle del hallazgo">
        <button @click="selected = null">Cerrar detalle</button>
        <h2>{{ selected.control }} · {{ selected.detail }}</h2>
        <p>Corte {{ selected.cutoff }} · {{ label(selected.state) }}</p>
        <p>Esperado {{ number(selected.expected) }} · Observado {{ number(selected.observed) }} · Diferencia {{ number(selected.difference) }}</p>
        <p v-if="selected.document">Documento {{ selected.document }} <router-link v-if="supportPath" :to="supportPath">Consultar soporte</router-link></p>
        <router-link v-if="selected.entry" :to="'/accounting/journal-entries/' + selected.entry">Ver asiento {{ selected.entry }}</router-link>
        <p v-if="selected.assignee">Responsable {{ configuration.assignees.find(a => a.id === selected.assignee)?.name || selected.assignee }}</p>
        <h3>Historial</h3>
        <ul>
          <li v-for="(a,i) in selected.actions" :key="'a'+i">{{ time(a.date) }} · {{ a.detail }}</li>
          <li v-for="o in selected.observations" :key="'o'+o.run">Ejecución {{ o.run }} · {{ o.evidence.detail }} · {{ number(o.evidence.difference) }}</li>
        </ul>
        <form v-if="selected.state !== 'resolved' && (can('manage') || can('justify'))" class="filters" @submit.prevent="act">
          <label>Acción <select v-model="action.kind">
            <template v-if="can('manage')"><option value="comment">Comentar</option><option value="assign">Asignar</option><option value="verify">Solicitar comprobación</option>
              <option v-if="selected.severity === 'warning'" value="request_justification">Solicitar justificación</option>
            </template>
            <option v-if="can('justify') && selected.severity === 'warning' && selected.requested_by && selected.requested_by !== configuration.user" value="justify">Justificar</option>
          </select></label>
          <label v-if="action.kind === 'assign'">Responsable <select v-model="action.assignee" required><option v-for="a in configuration.assignees" :key="a.id" :value="a.id">{{ a.name }}</option></select></label>
          <label v-if="action.kind === 'justify'">Vence <input v-model="action.until" type="date" required /></label>
          <label>Evidencia o comentario <input v-model="action.detail" maxlength="2000" required /></label>
          <button :disabled="busy">Guardar</button>
        </form>
      </aside>
    </template>
  </section>
</template>

<script>
const freshFilters = () => ({ control: '', severity: '', state: '', source: '', document: '', partner: '', account: '', assignee: '', search: '' })
const freshAction = () => ({ kind: 'comment', detail: '', assignee: null, until: null })
const support = {
  invoice: ['Ventas', '/invoicing'], purchase: ['Compras', '/purchases'], repair: ['Taller', '/repair'],
  journal: ['Asientos', '/accounting/journal-entries'], product: ['Inventario', '/inventory'],
  cash: ['Caja', '/treasury'], bank: ['Bancos', '/treasury'], wallet: ['Billeteras', '/wallet']
}
export default {
  name: 'AuditView',
  data: () => ({ epoch: 0, periodId: null, cutoff: '', run: null, lastSuccessful: null, preview: null, busy: false,
    error: '', entries: [], offset: 0, limit: 30, total: 0, filters: freshFilters(), selected: null, action: freshAction(),
    support, findingStates: ['open', 'review', 'pending', 'justified', 'resolved'], timer: null }),
  computed: {
    company() { return this.$store.getters['company/selectedCompanyId'] },
    configuration() { return this.$store.state.accountingAudit },
    period() { return this.configuration.periods.find(p => p.id === this.periodId) },
    pending() { return ['queued', 'running'].includes(this.run?.state) },
    supportPath() {
      const f = this.selected
      if (!f || !this.support[f.source]) return null
      if (f.source === 'journal') return '/accounting/journal-entries/' + f.document
      if (f.source === 'repair') return '/repair/' + f.document
      return { path: this.support[f.source][1], query: { audit_document: f.document } }
    }
  },
  watch: { company: { immediate: true, handler: 'changeCompany' } },
  beforeUnmount() { clearTimeout(this.timer); this.epoch++ },
  methods: {
    can(permission) { return this.configuration.permissions.includes(permission) },
    request(path, extra = {}) { return this.$store.dispatch('accountingAudit/request', { path, ...extra }) },
    number(value) { return value == null ? '—' : new Intl.NumberFormat('es-CO', { minimumFractionDigits: 2 }).format(value) },
    time(value) { return new Date(value).toLocaleString('es-CO', { timeZone: 'America/Bogota' }) },
    label(status) {
      return this.$te('accountingAudit.states.' + status) ? this.$t('accountingAudit.states.' + status) : status
    },
    async handle(fn) {
      const epoch = this.epoch
      try { await fn(epoch) } catch (error) {
        if (epoch === this.epoch) {
          const detail = error.response?.data?.detail
          this.error = (typeof detail === 'string' ? detail : detail?.message) || 'No se pudo completar la consulta'
          if (detail?.obstacles) this.preview = { eligible: false, obstacles: detail.obstacles }
        }
      }
    },
    async changeCompany(company) {
      this.epoch++
      clearTimeout(this.timer)
      Object.assign(this, { periodId: null, cutoff: '', entries: [], selected: null, run: null, lastSuccessful: null, preview: null,
        filters: freshFilters(), action: freshAction(), offset: 0, total: 0, error: '', busy: false })
      await this.handle(async epoch => {
        await this.$store.dispatch('accountingAudit/select', company)
        if (epoch !== this.epoch) return
        this.periodId = this.configuration.periods.find(p => !p.closed)?.id || this.configuration.periods[0]?.id || null
        await this.choosePeriod()
      })
    },
    choosePeriod() {
      const today = new Intl.DateTimeFormat('en-CA', {timeZone: 'America/Bogota', year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
      this.cutoff = this.period ? (today < this.period.end && today >= this.period.start ? today : this.period.end) : ''
      return this.refresh()
    },
    async refresh() {
      clearTimeout(this.timer)
      this.preview = null
      if (!this.periodId || !this.cutoff) return
      const key = this.periodId + ':' + this.cutoff
      await this.handle(async epoch => {
        const result = await this.request('/runs', { params: { period_id: this.periodId } })
        if (!result || epoch !== this.epoch || key !== this.periodId + ':' + this.cutoff) return
        this.run = result.find(r => r.cutoff === this.cutoff) || null
        this.lastSuccessful = result.find(r => r.cutoff === this.cutoff && r.state === 'complete') || null
        this.offset = 0
        await this.loadFindings()
        if (epoch === this.epoch && this.pending) this.timer = setTimeout(this.refresh, 3000)
      })
    },
    async submit() {
      this.error = ''
      this.busy = true
      await this.handle(async epoch => {
        await this.request('/runs', { method:'post', data:{ period_id:this.periodId, cutoff:this.cutoff, request_key:Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('') } })
        if (epoch === this.epoch) await this.refresh()
      })
      this.busy = false
    },
    query() { return { period_id:this.periodId, cutoff:this.cutoff, ...Object.fromEntries(Object.entries(this.filters).filter(([,v]) => v !== '')) } },
    loadFindings() {
      const query = this.query()
      const offset = this.offset
      return this.handle(async epoch => {
        const data = await this.request('/findings', { params:{ ...query, limit:this.limit, offset } })
        if (data && epoch === this.epoch && this.offset === offset && JSON.stringify(query) === JSON.stringify(this.query())) {
          this.entries = data.entries
          this.total = data.total
        }
      })
    },
    page(direction) { this.offset += direction * this.limit; return this.loadFindings() },
    filterControl(value) { this.filters.control = value; this.offset = 0; return this.loadFindings() },
    open(id) {
      return this.handle(async epoch => {
        const value = await this.request('/findings/' + id)
        if (value && epoch === this.epoch) { this.selected = value; this.action = freshAction() }
      })
    },
    act() {
      return this.handle(async epoch => {
        const id = this.selected.id
        const result = await this.request('/findings/' + id + '/actions', {
          method:'post', data:{ ...this.action, version:this.selected.version }
        })
        if (result && epoch === this.epoch) { await this.open(id); await this.loadFindings() }
      })
    },
    download() {
      return this.handle(async epoch => {
        const blob = await this.request('/findings/export', { params:this.query(), blob:true })
        if (!blob || epoch !== this.epoch) return
        const link = document.createElement('a')
        link.href = URL.createObjectURL(blob)
        link.download = 'hallazgos-contables.csv'
        link.click()
        setTimeout(() => URL.revokeObjectURL(link.href), 1000)
      })
    },
    checkClose(close) {
      return this.handle(async epoch => {
        if (close && !confirm('¿Confirmar el cierre del período fiscal?')) return
        const result = await this.request('/periods/' + this.periodId + (close ? '/close' : '/simulate'), {
          method:'post', data:{ run_id:this.run.id }
        })
        if (result && epoch === this.epoch) {
          this.preview = result
          if (close) await this.changeCompany(this.company)
        }
      })
    }
  }
}
</script>

<style scoped>
.audit { padding: 1.5rem; color: #1f2937; }
.filters, .summary { display: flex; flex-wrap: wrap; align-items: end; gap: .75rem; margin: 1rem 0; }
.filters label { display: grid; gap: .25rem; }
button, input, select { padding: .4rem .55rem; font: inherit; }
.controls { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); list-style: none; padding: 0; gap: .6rem; }
.controls button { display: grid; gap: .25rem; text-align: left; width: 100%; min-height: 5rem; border: 1px solid #cbd5e1; background: #f8fafc; }
.table-wrap { overflow: auto; }
table { border-collapse: collapse; width: 100%; }
td, th { text-align: left; padding: .6rem; border-bottom: 1px solid #e2e8f0; }
.detail { margin-top: 1rem; padding: 1rem; border: 1px solid #cbd5e1; background: #f8fafc; }
[role=alert] { color: #991b1b; }
</style>
