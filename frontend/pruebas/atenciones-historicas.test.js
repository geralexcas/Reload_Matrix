import { afterEach, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createStore } from 'vuex'
import Vista from '@/views/Repair/AtencionesHistoricasView.vue'
import api from '@/services/api'

vi.mock('@/services/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

afterEach(() => {
  vi.useRealTimers()
  vi.resetAllMocks()
})

it('vincula una entrega al equipo original y actualiza el expediente', async () => {
  vi.setSystemTime(new Date('2027-01-10T16:00:00Z'))
  const orden = { id: 41, numero: 'REP-0041', recepcion: '2026-12-15T16:00:00Z', pendientes: 1 }
  const expediente = { orden, equipos: [{ id: 2, descripcion: 'Computador', serie: 'S02' }],
    garantias: [], atenciones: [], pendientes: [2] }
  api.get.mockImplementation(url => Promise.resolve({ data:
    url.endsWith('/41') ? expediente : { ordenes: [orden], total: 1 }
  }))
  api.post.mockImplementation(async () => {
    expediente.pendientes = []
    expediente.atenciones = [{ id: 1, tipo: 'entrega', fecha: '2027-01-10', detalle: 'Firmó el destinatario' }]
    return { data: expediente.atenciones[0] }
  })
  const store = createStore({ getters: { 'company/selectedCompanyId': () => 3 } })
  const wrapper = mount(Vista, { global: { plugins: [store], stubs: { RouterLink: true } } })
  await flushPromises()
  expect(api.get.mock.calls[0][1].params.pendientes).toBe(true)
  await wrapper.get('button.enlace').trigger('click')
  await flushPromises()
  await wrapper.get('.registro select').setValue('entrega')
  await wrapper.get('textarea').setValue('Firmó el destinatario')
  await wrapper.get('form.registro').trigger('submit')
  await flushPromises()
  expect(api.post).toHaveBeenCalledWith('/api/v1/taller-historico/ordenes/41/atenciones', {
    tipo: 'entrega', fecha: '2027-01-10', equipo_original_id: 2,
    detalle: 'Firmó el destinatario', garantia_hasta: null
  }, { params: { company_id: 3 } })
  expect(wrapper.text()).toContain('Atención registrada en Evocomputo 2027')
  expect(wrapper.text()).toContain('Firmó el destinatario')
  wrapper.unmount()
})
