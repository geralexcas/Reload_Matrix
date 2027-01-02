import { afterEach, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createStore } from 'vuex'
import Vista from '@/views/Company/ConfiguracionEmpresaView.vue'
import api from '@/services/api'
import { planDeCapacidades } from '@/utils/capacidadesEmpresa'

vi.mock('@/services/api', () => ({ default: { get: vi.fn(), patch: vi.fn(), post: vi.fn() } }))
afterEach(() => vi.resetAllMocks())

function montar(permisos = ['company:read', 'company:update']) {
  const store = createStore({
    modules: {
      auth: { namespaced: true, getters: { user: () => ({ company_id: 8, permissions: permisos }) },
        actions: { fetchProfile: vi.fn() } }
    }
  })
  const push = vi.fn()
  return { wrapper: mount(Vista, { global: { plugins: [store], mocks: { $router: { push } } } }), push }
}

const datos = {
  id: 8, name: 'Empresa', nit: '900333333', dv: '6', estado: 'pendiente', version: 1,
  capacidades: ['inventario', 'pos', 'facturacion_basica'], pendientes: { responsable_iva: 'Seleccione IVA' },
  responsable_iva: null, revision_solicitada: false
}

it('guarda los cambios parciales con la versión y finaliza', async () => {
  api.get.mockResolvedValue({ data: datos })
  api.patch.mockResolvedValue({ data: { ...datos, version: 2, responsable_iva: false } })
  api.post.mockResolvedValue({ data: { ...datos, version: 3, estado: 'completada' } })
  const { wrapper, push } = montar()
  await flushPromises()
  await wrapper.get('#iva').setValue(false)
  const finalizar = wrapper.findAll('button').find(b => b.text() === 'Finalizar configuración')
  await finalizar.trigger('click')
  await flushPromises()
  expect(api.patch).toHaveBeenCalledWith('/api/v1/companies/8/configuracion-inicial',
    { datos: { responsable_iva: false }, motivo: null }, { headers: { 'If-Match': '"1"' } })
  expect(api.post).toHaveBeenCalledWith('/api/v1/companies/8/configuracion-inicial/finalizar', null,
    { headers: { 'If-Match': '"2"' } })
  expect(push).toHaveBeenCalledWith('/dashboard')
  wrapper.unmount()
})

it('conserva el borrador al recibir conflicto', async () => {
  api.get.mockResolvedValue({ data: datos })
  api.patch.mockRejectedValue({ response: { status: 409 } })
  const { wrapper } = montar()
  await flushPromises()
  await wrapper.get('#name').setValue('Cambio local')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(wrapper.get('#name').element.value).toBe('Cambio local')
  expect(wrapper.get('[role="alert"]').text()).toContain('cambió')
  wrapper.unmount()
})

it('identifica los campos pendientes al finalizar y permite corregirlos', async () => {
  api.get.mockResolvedValue({ data: datos })
  api.post.mockRejectedValueOnce({
    response: { status: 422, data: { detail: { responsable_iva: 'Indique si la empresa es responsable de IVA' } } }
  })
  const { wrapper } = montar()
  await flushPromises()
  await wrapper.findAll('button').find(b => b.text() === 'Finalizar configuración').trigger('click')
  await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('Revise los datos')
  expect(wrapper.get('[aria-label="Campos que requieren atención"]').text()).toContain('Responsable de IVA')
  await wrapper.get('#iva').setValue(false)
  api.patch.mockResolvedValue({ data: { ...datos, version: 2, responsable_iva: false, pendientes: {} } })
  api.post.mockResolvedValue({ data: { estado: 'completada', version: 3 } })
  await wrapper.findAll('button').find(b => b.text() === 'Finalizar configuración').trigger('click')
  await flushPromises()
  expect(api.post).toHaveBeenLastCalledWith('/api/v1/companies/8/configuracion-inicial/finalizar', null,
    { headers: { 'If-Match': '"2"' } })
  expect(wrapper.find('[aria-label="Campos que requieren atención"]').exists()).toBe(false)
  wrapper.unmount()
})

it('muestra errores de validación con nombre de campo', async () => {
  api.get.mockResolvedValue({ data: datos })
  api.patch.mockRejectedValue({
    response: { status: 422, data: { detail: [{ loc: ['body', 'datos', 'dv'], msg: 'Valor inválido' }] } }
  })
  const { wrapper } = montar()
  await flushPromises()
  await wrapper.get('#dv').setValue('2')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(wrapper.get('[aria-label="Campos que requieren atención"]').text()).toContain('Dígito de verificación')
  wrapper.unmount()
})

it('reconoce combinaciones de capacidades', () => {
  expect(planDeCapacidades(['taller', 'pos', 'inventario', 'facturacion_basica'])).toBe('basico_taller')
  expect(planDeCapacidades(null)).toBe('')
})
