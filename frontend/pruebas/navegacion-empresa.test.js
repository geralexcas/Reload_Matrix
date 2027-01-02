import { describe, expect, it, vi } from 'vitest'
import { destinoSeguro, resolverNavegacion } from '../src/router/guardiaSesion'

function ruta(name, fullPath = '/inventory', meta = {}) {
  return { name, fullPath, matched: [{ meta: { requiresAuth: true, ...meta } }], query: {} }
}

function almacen(usuario) {
  return {
    getters: { 'auth/isLoggedIn': true, 'auth/isPlatformAdmin': false },
    dispatch: vi.fn().mockResolvedValue(usuario)
  }
}

describe('Navegación de empresa', () => {
  it('lleva al perfil inicial a la empresa pendiente con permiso', async () => {
    const store = almacen({ company_id: 2, estado_configuracion: 'pendiente', permissions: ['company:read', 'company:update'] })
    expect(await resolverNavegacion(ruta('inventory'), store)).toEqual({ name: 'companies' })
    expect(await resolverNavegacion(ruta('companies', '/companies'), store)).toBe(true)
  })

  it('permite navegar a empresas completadas y heredadas', async () => {
    for (const estado_configuracion of ['completada', 'heredada']) {
      const store = almacen({ company_id: 2, estado_configuracion })
      expect(await resolverNavegacion(ruta('inventory'), store)).toBe(true)
    }
  })

  it('impide operar a una empresa pendiente sin permiso de edición', async () => {
    const store = almacen({ company_id: 2, estado_configuracion: 'pendiente', permissions: ['company:read'] })
    expect(await resolverNavegacion(ruta('inventory'), store)).toEqual({ name: 'configuracion-pendiente' })
  })

  it('ofrece reintento ante una consulta fallida y recupera el destino', async () => {
    const store = almacen({ company_id: 2, estado_configuracion: 'completada' })
    store.dispatch.mockRejectedValueOnce(new Error('sin conexión'))
    expect(await resolverNavegacion(ruta('inventory', '/inventory?pagina=2'), store)).toEqual({
      name: 'configuracion-pendiente', query: { motivo: 'consulta', siguiente: '/inventory?pagina=2' }
    })
    const aviso = { ...ruta('configuracion-pendiente'), query: { motivo: 'consulta', siguiente: '/inventory?pagina=2' } }
    expect(await resolverNavegacion(aviso, store)).toBe('/inventory?pagina=2')
  })

  it('evita bucles si sigue fallando y rechaza destinos externos', async () => {
    const store = almacen({})
    store.dispatch.mockRejectedValue(new Error('sin conexión'))
    const aviso = { ...ruta('configuracion-pendiente'), query: { motivo: 'consulta' } }
    expect(await resolverNavegacion(aviso, store)).toBe(true)
    expect(destinoSeguro('//externo')).toBe(false)
    expect(destinoSeguro('/\\\\externo')).toBe(false)
    expect(destinoSeguro('/configuracion-pendiente')).toBe(false)
  })

  it('redirige al ingreso cuando la sesión no es válida', async () => {
    const store = almacen({})
    store.dispatch.mockRejectedValue({ response: { status: 401 } })
    expect(await resolverNavegacion(ruta('inventory'), store)).toEqual({
      name: 'login', query: { redirect: '/inventory' }
    })
  })

  it('mantiene el acceso de plataforma separado', async () => {
    const store = almacen({ company_id: 2, estado_configuracion: 'completada' })
    expect(await resolverNavegacion(ruta('platform-tenants', '/platform/tenants', { platformAdmin: true }), store))
      .toEqual({ name: 'dashboard' })
  })
})
