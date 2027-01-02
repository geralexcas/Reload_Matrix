// La configuración pendiente y los fallos de consulta requieren rutas distintas.
export function destinoSeguro(destino) {
  return typeof destino === 'string' && destino.startsWith('/') &&
    !destino.startsWith('//') && !destino.includes('\\') &&
    !destino.startsWith('/configuracion-pendiente')
}

export async function resolverNavegacion(to, store) {
  const conectado = store.getters['auth/isLoggedIn']
  const protegida = to.matched.some(registro => registro.meta.requiresAuth)
  if (!protegida) {
    if (to.matched.some(registro => registro.meta.guest) && conectado) return { name: 'dashboard' }
    return true
  }
  if (!conectado) return { name: 'login', query: { redirect: to.fullPath } }

  let usuario
  try {
    usuario = await store.dispatch('auth/fetchProfile')
  } catch (error) {
    if (error.response?.status === 401) return { name: 'login', query: { redirect: to.fullPath } }
    if (to.name === 'configuracion-pendiente' && to.query?.motivo === 'consulta') return true
    return {
      name: 'configuracion-pendiente',
      query: { motivo: 'consulta', siguiente: to.fullPath }
    }
  }

  if (to.matched.some(registro => registro.meta.platformAdmin) && !store.getters['auth/isPlatformAdmin']) {
    return { name: 'dashboard' }
  }
  if (to.name === 'configuracion-pendiente' && to.query?.motivo === 'consulta') {
    return destinoSeguro(to.query.siguiente) ? to.query.siguiente : { name: 'dashboard' }
  }
  if (usuario.estado_configuracion === 'pendiente' && usuario.company_id) {
    const puedeEditar = ['company:read', 'company:update'].every(p => (usuario.permissions || []).includes(p))
    const destino = puedeEditar ? 'companies' : 'configuracion-pendiente'
    return to.name === destino ? true : { name: destino }
  }
  if (to.name === 'configuracion-pendiente') {
    return { name: store.getters['auth/isPlatformAdmin'] ? 'platform-tenants' : 'dashboard' }
  }
  return true
}
