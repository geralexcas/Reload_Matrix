import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { reactive } from 'vue'
import auditoria from '@/store/modules/accountingAudit'
import AuditView from '@/views/Accounting/AuditView.vue'
import api from '@/services/api'

vi.mock('@/services/api', () => ({ default: { request: vi.fn() } }))
beforeEach(() => vi.resetAllMocks())

describe('Contexto de auditoría', () => {
  it('descarta respuestas anteriores al cambiar de empresa', async () => {
    const state = auditoria.state()
    const commit = (name, value) => auditoria.mutations[name](state, value)
    commit('select', 1)
    let resolver
    api.request.mockReturnValueOnce(new Promise(resolve => { resolver = resolve }))
    const pendiente = auditoria.actions.request({ state, commit }, { path: '/periods', configure: true })
    commit('select', 2)
    resolver({ data: { periods: [{ id: 10 }], permissions: ['read'] } })
    expect(await pendiente).toBeNull()
    expect(state.company).toBe(2)
    expect(state.periods).toEqual([])
    expect(state.permissions).toEqual([])
  })

  it('envía la empresa seleccionada y conserva los errores vigentes', async () => {
    const state = auditoria.state()
    auditoria.mutations.select(state, 2)
    api.request.mockRejectedValueOnce(new Error('Sin permiso'))
    await expect(auditoria.actions.request({ state, commit: vi.fn() }, {
      path: '/findings', params: { period_id: 7 }
    })).rejects.toThrow('Sin permiso')
    expect(api.request.mock.calls[0][0].params).toEqual({ period_id: 7, company_id: 2 })
  })
})

describe('Centro de auditoría', () => {
  function montar(permissions) {
    const state = reactive({ accountingAudit: { periods: [], permissions, assignees: [] } })
    const getters = reactive({ 'company/selectedCompanyId': 1 })
    const dispatch = vi.fn(async (name, payload) => {
      if (name === 'accountingAudit/select') {
        state.accountingAudit.periods = [{ id: 1, start: '2026-01-01', end: '2026-01-31' }]
        return
      }
      if (payload.path === '/runs') return [{ id: 3, cutoff: '2026-01-31', state: 'complete', results: [] }]
      if (payload.path === '/findings') return { entries: [], total: 0 }
    })
    const wrapper = mount(AuditView, { global: {
      mocks: { $store: { state, getters, dispatch }, $t: key => key, $te: () => false },
      stubs: { RouterLink: true }
    } })
    return { wrapper, dispatch, getters }
  }

  it('muestra los controles de lectura y respeta los permisos', async () => {
    const { wrapper } = montar(['read'])
    await flushPromises()
    expect(wrapper.text()).toContain('Sin hallazgos')
    expect(wrapper.text()).not.toContain('Ejecutar controles')
    expect(wrapper.text()).not.toContain('Exportar CSV')
    wrapper.unmount()
  })

  it('ofrece ejecución y limpia el detalle al cambiar de empresa', async () => {
    const { wrapper, getters } = montar(['read', 'run', 'export'])
    await flushPromises()
    expect(wrapper.text()).toContain('Ejecutar controles')
    expect(wrapper.text()).toContain('Exportar CSV')
    wrapper.vm.selected = { id: 9, detail: 'Diferencia' }
    getters['company/selectedCompanyId'] = 2
    await flushPromises()
    expect(wrapper.vm.selected).toBeNull()
    wrapper.unmount()
  })
})
