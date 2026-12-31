<template>
  <main class="atenciones">
    <header class="encabezado">
      <div>
        <router-link :to="{ name: 'repair' }">Volver a Taller</router-link>
        <h1>Atenciones de órdenes 2026</h1>
        <p>Consulta la recepción original y registra la atención en Evocomputo 2027.</p>
      </div>
    </header>

    <section class="panel" aria-label="Buscar órdenes en el archivo">
      <form class="busqueda" @submit.prevent="buscarOrdenes">
        <label>Orden, cliente o serie
          <input v-model="texto" maxlength="100" type="search" />
        </label>
        <label class="filtro"><input v-model="soloPendientes" type="checkbox" @change="buscarOrdenes" />
          Solo equipos pendientes de entrega
        </label>
        <button type="submit" :disabled="cargandoLista">Buscar</button>
      </form>
      <p v-if="errorLista" role="alert">{{ errorLista }}</p>
      <p v-else-if="cargandoLista" role="status">Buscando órdenes…</p>
      <p v-else-if="!ordenes.length">No hay órdenes para esta búsqueda.</p>
      <div v-else class="tabla">
        <table>
          <thead><tr><th>Orden</th><th>Recepción</th><th>Cliente</th><th>Serie</th><th>Pendientes</th></tr></thead>
          <tbody>
            <tr v-for="orden in ordenes" :key="orden.id">
              <td><button type="button" class="enlace" @click="abrir(orden.id)">{{ orden.numero }}</button></td>
              <td>{{ fechaHora(orden.recepcion) }}</td>
              <td>{{ orden.cliente || '—' }}</td>
              <td>{{ orden.series || '—' }}</td>
              <td>{{ orden.pendientes }}</td>
            </tr>
          </tbody>
        </table>
        <nav class="paginacion" aria-label="Paginación">
          <button type="button" :disabled="pagina <= 1" @click="cambiarPagina(-1)">Anterior</button>
          <span>{{ pagina }} de {{ Math.ceil(total / limite) }}</span>
          <button type="button" :disabled="pagina * limite >= total" @click="cambiarPagina(1)">Siguiente</button>
        </nav>
      </div>
    </section>

    <p v-if="errorDetalle" role="alert">{{ errorDetalle }}</p>
    <p v-else-if="cargandoDetalle" role="status">Consultando la orden…</p>
    <section v-else-if="caso" class="panel" aria-labelledby="orden-seleccionada">
      <h2 id="orden-seleccionada">Orden original {{ caso.orden.numero }}</h2>
      <p>{{ caso.orden.cliente || 'Cliente sin registrar' }} · {{ fechaHora(caso.orden.recepcion) }}</p>
      <p v-if="caso.orden.problema"><strong>Motivo de recepción</strong> · {{ caso.orden.problema }}</p>
      <p v-if="caso.orden.diagnostico"><strong>Diagnóstico</strong> · {{ caso.orden.diagnostico }}</p>
      <p v-if="caso.orden.notas"><strong>Notas</strong> · {{ caso.orden.notas }}</p>
      <p v-if="caso.orden.garantia_aplicada">La recepción original tiene una marca de garantía.</p>
      <ul v-if="caso.equipos.length">
        <li v-for="equipo in caso.equipos" :key="equipo.id">
          {{ equipo.descripcion }} · {{ equipo.serie || 'Sin serie' }}
          <span v-if="equipo.marca || equipo.modelo"> · {{ equipo.marca }} {{ equipo.modelo }}</span>
          <span v-if="equipo.falla"> · {{ equipo.falla }}</span>
          <span v-if="caso.pendientes.includes(equipo.id)"> · Pendiente de entrega</span>
        </li>
      </ul>
      <details v-if="caso.garantias.length">
        <summary>Garantías del archivo 2026</summary>
        <ul>
          <li v-for="(garantia, i) in caso.garantias" :key="i">
            {{ garantia.descripcion || garantia.tipo }} · {{ fechaHora(garantia.inicio) }} a {{ fechaHora(garantia.fin) }}
            <span v-if="garantia.reclamacion"> · {{ garantia.reclamacion }}</span>
          </li>
        </ul>
      </details>

      <h3>Registrar atención en 2027</h3>
      <form class="registro" @submit.prevent="guardar">
        <label>Tipo de atención
          <select v-model="form.tipo">
            <option value="entrega" :disabled="!caso.pendientes.length">Entrega</option>
            <option value="garantia">Garantía</option>
            <option value="reclamacion">Reclamación</option>
          </select>
        </label>
        <label v-if="caso.equipos.length">Equipo
          <select v-model="form.equipo_original_id" required>
            <option :value="null" disabled>Selecciona el equipo</option>
            <option v-for="equipo in caso.equipos" :key="equipo.id" :value="equipo.id"
              :disabled="form.tipo === 'entrega' && !caso.pendientes.includes(equipo.id)">
              {{ equipo.descripcion }} · {{ equipo.serie || 'Sin serie' }}
            </option>
          </select>
        </label>
        <label>Fecha de la atención
          <input v-model="form.fecha" type="date" :min="inicio" :max="hoy" required />
        </label>
        <label v-if="form.tipo === 'garantia'">Garantía vigente hasta
          <input v-model="form.garantia_hasta" type="date" :min="form.fecha" required />
        </label>
        <label class="detalle">Comprobante, motivo o constancia
          <textarea v-model.trim="form.detalle" rows="3" maxlength="1500" required />
        </label>
        <p v-if="hoy < inicio">Los registros se habilitan a partir del 1 de enero de 2027.</p>
        <p v-if="errorRegistro" role="alert">{{ errorRegistro }}</p>
        <p v-if="confirmacion" role="status">{{ confirmacion }}</p>
        <button type="submit" :disabled="guardando || hoy < inicio || (form.tipo === 'entrega' && !entregaValida)">
          {{ guardando ? 'Guardando…' : 'Guardar atención' }}
        </button>
      </form>

      <h3>Atenciones registradas desde 2027</h3>
      <p v-if="!caso.atenciones.length">Esta orden todavía no tiene atenciones registradas en 2027.</p>
      <ul v-else class="historial">
        <li v-for="evento in caso.atenciones" :key="evento.id">
          <strong>{{ etiquetas[evento.tipo] }} · {{ evento.fecha }}</strong>
          <span v-if="evento.serie_original"> · {{ evento.serie_original }}</span>
          <span v-if="evento.garantia_hasta"> · Hasta {{ evento.garantia_hasta }}</span>
          <p>{{ evento.detalle }}</p>
        </li>
      </ul>
    </section>
  </main>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useStore } from 'vuex'
import api from '@/services/api'

const zona = 'America/Bogota'
const partes = new Intl.DateTimeFormat('en', {
  timeZone: zona, year: 'numeric', month: '2-digit', day: '2-digit'
}).formatToParts(new Date())
const parte = tipo => partes.find(p => p.type === tipo).value
const hoy = `${parte('year')}-${parte('month')}-${parte('day')}`
const inicio = '2027-01-01'
const etiquetas = { entrega: 'Entrega', garantia: 'Garantía', reclamacion: 'Reclamación' }
const fechaHora = valor => new Date(valor).toLocaleDateString('es-CO', { timeZone: zona })
const formInicial = () => ({
  tipo: 'reclamacion', fecha: hoy < inicio ? inicio : hoy,
  equipo_original_id: null, detalle: '', garantia_hasta: ''
})
const store = useStore()
const compania = computed(() => store.getters['company/selectedCompanyId'])
const base = '/api/v1/taller-historico/ordenes'
const texto = ref('')
const filtro = ref('')
const soloPendientes = ref(true)
const limite = 25
const pagina = ref(1)
const total = ref(0)
const ordenes = ref([])
const caso = ref(null)
const form = ref(formInicial())
const cargandoLista = ref(false)
const cargandoDetalle = ref(false)
const guardando = ref(false)
const errorLista = ref('')
const errorDetalle = ref('')
const errorRegistro = ref('')
const confirmacion = ref('')
const entregaValida = computed(() => caso.value?.pendientes.includes(form.value.equipo_original_id))
let consultaLista = 0
let consultaDetalle = 0

function mensaje(error, predeterminado) {
  const detalle = error.response?.data?.detail
  return typeof detalle === 'string' ? detalle : predeterminado
}

async function cargarLista() {
  const solicitud = ++consultaLista
  errorLista.value = ''
  ordenes.value = []
  total.value = 0
  cargandoLista.value = false
  if (!compania.value) return
  cargandoLista.value = true
  try {
    const { data } = await api.get(base, {
      params: { company_id: compania.value, buscar: filtro.value, pendientes: soloPendientes.value, pagina: pagina.value, limite }
    })
    if (solicitud !== consultaLista) return
    ordenes.value = data.ordenes
    total.value = data.total
    if (!data.ordenes.length && pagina.value > 1) {
      pagina.value = Math.max(1, Math.ceil(data.total / limite))
      await cargarLista()
    }
  } catch (error) {
    if (solicitud === consultaLista) errorLista.value = mensaje(error, 'No se pudo consultar el archivo.')
  } finally {
    if (solicitud === consultaLista) cargandoLista.value = false
  }
}

function buscarOrdenes() {
  pagina.value = 1
  filtro.value = texto.value
  cargarLista()
}

function cambiarPagina(paso) {
  pagina.value += paso
  cargarLista()
}

async function abrir(id) {
  const solicitud = ++consultaDetalle
  caso.value = null
  form.value = formInicial()
  errorDetalle.value = ''
  errorRegistro.value = ''
  confirmacion.value = ''
  cargandoDetalle.value = true
  try {
    const { data } = await api.get(`${base}/${id}`, { params: { company_id: compania.value } })
    if (solicitud !== consultaDetalle) return
    caso.value = data
    if (data.equipos.length === 1) form.value.equipo_original_id = data.equipos[0].id
  } catch (error) {
    if (solicitud === consultaDetalle) errorDetalle.value = mensaje(error, 'No se pudo consultar la orden.')
  } finally {
    if (solicitud === consultaDetalle) cargandoDetalle.value = false
  }
}

async function guardar() {
  if (!caso.value || guardando.value || hoy < inicio || form.value.fecha < inicio || form.value.fecha > hoy) return
  const id = caso.value.orden.id
  const solicitud = consultaDetalle
  errorRegistro.value = ''
  confirmacion.value = ''
  guardando.value = true
  try {
    await api.post(`${base}/${id}/atenciones`, {
      ...form.value, garantia_hasta: form.value.tipo === 'garantia' ? form.value.garantia_hasta : null
    }, { params: { company_id: compania.value } })
    if (solicitud !== consultaDetalle) return
    const siguiente = consultaDetalle + 1
    await abrir(id)
    if (siguiente === consultaDetalle && caso.value?.orden.id === id) {
      confirmacion.value = 'Atención registrada en Evocomputo 2027.'
    }
    await cargarLista()
  } catch (error) {
    if (solicitud === consultaDetalle) errorRegistro.value = mensaje(error, 'No se pudo registrar la atención.')
  } finally {
    guardando.value = false
  }
}

watch(compania, () => {
  consultaDetalle++
  caso.value = null
  errorDetalle.value = ''
  cargandoDetalle.value = false
  pagina.value = 1
  cargarLista()
}, { immediate: true })
</script>

<style scoped>
.atenciones { max-width: 1080px; margin: 0 auto; padding: 1.5rem; }
.encabezado p { margin-bottom: 1.5rem; }
.panel { padding: 1rem; margin-bottom: 1rem; border: 1px solid #cbd6d4; border-radius: 8px; background: white; color: #1e3534; }
.busqueda, .registro, .paginacion { display: flex; flex-wrap: wrap; align-items: end; gap: .8rem; }
label { display: grid; gap: .3rem; }
.filtro { display: flex; align-items: center; padding-bottom: .5rem; }
.detalle { flex: 1 1 100%; }
input, select, textarea, button { padding: .5rem; border: 1px solid #9ab0ad; border-radius: 4px; }
button { background: #0c5d55; color: white; }
button:disabled { background: #d9e3e1; color: #465a57; }
.enlace { color: #0c5d55; background: transparent; border: 0; text-decoration: underline; }
.tabla { overflow: auto; margin-top: .8rem; }
table { width: 100%; border-collapse: collapse; text-align: left; }
th, td { padding: .55rem; border-bottom: 1px solid #dde4e3; }
.paginacion { margin-top: .7rem; align-items: center; }
[role="alert"] { color: #9b2525; }
.historial p { white-space: pre-wrap; }
</style>
