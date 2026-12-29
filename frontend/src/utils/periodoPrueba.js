const DURACION_PRUEBA_MS = 60 * 24 * 60 * 60 * 1000

export function estadoPrueba(empresa) {
  if (empresa.is_trial === false) return 'Fuera de prueba'
  if (empresa.is_trial !== true) return 'Sin información'

  const creacion = Date.parse(empresa.created_at)
  return Date.now() > creacion + DURACION_PRUEBA_MS ? 'Prueba vencida' : 'En prueba'
}
