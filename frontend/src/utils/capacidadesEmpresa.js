export const capacidadesPorPlan = {
  basico: ['inventario', 'pos', 'facturacion_basica'],
  pro: ['inventario', 'pos', 'facturacion_basica', 'contabilidad'],
  basico_taller: ['inventario', 'pos', 'facturacion_basica', 'taller'],
  pro_taller: ['inventario', 'pos', 'facturacion_basica', 'contabilidad', 'taller']
}

export const etiquetasPlan = {
  basico: 'Básico',
  pro: 'Pro',
  basico_taller: 'Básico + Taller',
  pro_taller: 'Pro + Taller'
}

export function planDeCapacidades(capacidades) {
  return Object.keys(capacidadesPorPlan).find(plan =>
    capacidades?.length === capacidadesPorPlan[plan].length &&
    capacidadesPorPlan[plan].every(capacidad => capacidades.includes(capacidad))
  ) || ''
}
