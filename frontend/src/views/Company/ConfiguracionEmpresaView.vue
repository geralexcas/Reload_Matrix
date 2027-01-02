<template>
  <main class="configuracion">
    <h1>Configuración de la empresa</h1>
    <p v-if="estado === 'pendiente'">Complete los datos para habilitar la operación de la empresa.</p>
    <p v-if="revision">Hay una revisión del perfil solicitada.</p>
    <p v-if="cargando" role="status">Cargando configuración…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <ul v-if="erroresCampos.length" aria-label="Campos que requieren atención">
      <li v-for="(item, indice) in erroresCampos" :key="indice">{{ etiquetaCampo(item.campo) }} · {{ item.mensaje }}</li>
    </ul>
    <p v-if="mensaje" role="status">{{ mensaje }}</p>
    <button v-if="!cargando && !version" type="button" @click="cargar">Reintentar carga</button>
    <template v-if="version">
      <p>Capacidades contratadas · {{ capacidades.join(', ') || 'Configuración heredada' }}</p>
      <ul v-if="pendientes.length" aria-label="Datos pendientes">
        <li v-for="item in pendientes" :key="item.campo">{{ etiquetaCampo(item.campo) }} · {{ item.mensaje }}</li>
      </ul>
      <form @submit.prevent="guardar">
        <fieldset :disabled="!puedeEditar || ocupado">
        <div v-for="campo in campos" :key="campo.clave" class="campo">
          <label :for="campo.clave">{{ campo.etiqueta }}</label>
          <input :id="campo.clave" v-model="form[campo.clave]" :type="campo.tipo || 'text'" />
        </div>
        <div class="campo">
          <label for="regimen">Régimen registrado</label>
          <select id="regimen" v-model="form.regimen">
            <option value="">Seleccione</option>
            <option value="COMUN">Común (valor registrado)</option>
            <option value="SIMPLE">Simple</option>
            <option value="ESPECIAL">Especial</option>
            <option value="NO_RESPONSABLE">No responsable (valor heredado)</option>
          </select>
        </div>
        <div class="campo">
          <label for="iva">Responsable de IVA</label>
          <select id="iva" v-model="form.responsable_iva">
            <option :value="null">Sin definir</option>
            <option :value="true">Sí</option>
            <option :value="false">No</option>
          </select>
        </div>
        <div class="campo">
          <label for="motivo">Motivo si cambia la identidad</label>
          <input id="motivo" v-model="motivo" maxlength="500" />
        </div>
        <button type="submit" :disabled="ocupado">Guardar cambios</button>
        <button v-if="estado === 'pendiente' || revision || estado === 'heredada'"
                type="button" :disabled="ocupado" @click="finalizar">Finalizar configuración</button>
        </fieldset>
        <button type="button" :disabled="ocupado" @click="recargar">Recargar datos</button>
      </form>
      <section v-if="puedeEditar">
        <h2>Logo</h2>
        <img v-if="logo" :src="logo" alt="Logo de la empresa" />
        <input type="file" accept="image/png,image/jpeg,image/webp" @change="archivo = $event.target.files[0]" />
        <button type="button" :disabled="!archivo || ocupado" @click="subirLogo">Subir logo</button>
      </section>
      <section v-if="puedeEditar && estado !== 'pendiente' && !revision">
        <label for="motivo-revision">Motivo de revisión</label>
        <input id="motivo-revision" v-model="motivoRevision" maxlength="500" />
        <button type="button" :disabled="ocupado || !motivoRevision.trim()" @click="solicitarRevision">Solicitar revisión</button>
      </section>
    </template>
  </main>
</template>

<script>
import api from '@/services/api'

const campos = [
  { clave: 'name', etiqueta: 'Razón social' },
  { clave: 'nit', etiqueta: 'NIT' },
  { clave: 'dv', etiqueta: 'Dígito de verificación' },
  { clave: 'legal_representative', etiqueta: 'Representante legal' },
  { clave: 'fecha_inicio_actividades', etiqueta: 'Fecha de inicio de actividades', tipo: 'date' },
  { clave: 'address', etiqueta: 'Dirección' },
  { clave: 'phone', etiqueta: 'Teléfono', tipo: 'tel' },
  { clave: 'email', etiqueta: 'Correo', tipo: 'email' },
  { clave: 'resolucion_facturacion', etiqueta: 'Resolución de facturación' },
  { clave: 'slogan', etiqueta: 'Eslogan' },
  { clave: 'website', etiqueta: 'Sitio web' },
  { clave: 'invoice_footer_note', etiqueta: 'Texto al pie de factura' },
  { clave: 'repair_footer_note', etiqueta: 'Texto al pie de orden de taller' }
]

function etiquetaCampo(campo) {
  const etiquetas = { regimen: 'Régimen', responsable_iva: 'Responsable de IVA', capacidades: 'Capacidades contratadas' }
  return campos.find(item => item.clave === campo)?.etiqueta || etiquetas[campo] || campo
}

export default {
  name: 'ConfiguracionEmpresaView',
  data() {
    return {
      campos, form: {}, original: {}, estado: '', revision: false, capacidades: [],
      pendientes: [], version: null, logo: '', archivo: null, motivo: '', motivoRevision: '',
      cargando: false, ocupado: false, error: '', erroresCampos: [], mensaje: '', solicitud: 0
    }
  },
  computed: {
    empresaId() { return this.$store.getters['auth/user']?.company_id },
    puedeEditar() {
      const permisos = this.$store.getters['auth/user']?.permissions || []
      return ['company:read', 'company:update'].every(p => permisos.includes(p))
    }
  },
  watch: {
    empresaId() { this.limpiar(); this.cargar() }
  },
  mounted() { this.cargar() },
  beforeUnmount() { this.limpiar() },
  methods: {
    ruta() { return `/api/v1/companies/${this.empresaId}/configuracion-inicial` },
    limpiar() {
      this.solicitud++
      this.form = {}; this.original = {}; this.version = null
      this.logo = ''; this.archivo = null; this.error = ''; this.mensaje = ''
      this.erroresCampos = []; this.pendientes = []
      this.motivo = ''; this.motivoRevision = ''; this.estado = ''
    },
    aplicar(datos) {
      this.version = datos.version
      this.estado = datos.estado
      this.revision = datos.revision_solicitada
      this.capacidades = datos.capacidades || []
      this.pendientes = Object.entries(datos.pendientes || {}).map(([campo, mensaje]) => ({ campo, mensaje }))
      this.logo = datos.logo_url ? (api.defaults?.baseURL || '') + datos.logo_url : ''
      const form = {}
      for (const campo of campos) form[campo.clave] = datos[campo.clave] ?? ''
      form.regimen = datos.regimen || ''
      form.responsable_iva = datos.responsable_iva ?? null
      this.form = form
      this.original = { ...form }
      this.motivo = ''
    },
    async cargar() {
      if (!this.empresaId) { this.error = 'No hay empresa asignada.'; return }
      const solicitud = ++this.solicitud
      const id = this.empresaId
      this.cargando = true; this.error = ''
      try {
        const { data } = await api.get(this.ruta())
        if (solicitud === this.solicitud && id === this.empresaId) this.aplicar(data)
      } catch (e) {
        if (solicitud === this.solicitud) this.error = 'No fue posible cargar la configuración.'
      } finally {
        if (solicitud === this.solicitud) this.cargando = false
      }
    },
    cabecera() { return { 'If-Match': `"${this.version}"` } },
    etiquetaCampo,
    mostrarError(e) {
      const detalle = e.response?.data?.detail
      this.erroresCampos = []
      if (e.response?.status === 409) this.error = 'La empresa cambió. Revise su borrador antes de recargar.'
      else if (e.response?.status === 422 && detalle && typeof detalle === 'object') {
        this.error = 'No fue posible guardar o finalizar. Revise los datos indicados.'
        this.erroresCampos = Array.isArray(detalle)
          ? detalle.map(item => ({
            campo: (item.loc || []).filter(parte => parte !== 'body' && parte !== 'datos').join('.'),
            mensaje: item.msg || 'Valor inválido'
          }))
          : Object.entries(detalle).map(([campo, mensaje]) => ({ campo, mensaje: String(mensaje) }))
      }
      else if (typeof detalle === 'object' && detalle) this.error = 'No fue posible completar la solicitud. Revise los datos.'
      else this.error = detalle || 'No fue posible completar la solicitud. Puede reintentar.'
    },
    async persistir() {
      const datos = {}
      for (const clave of Object.keys(this.form)) {
        if (this.form[clave] !== this.original[clave]) datos[clave] = this.form[clave] === '' ? null : this.form[clave]
      }
      if (!Object.keys(datos).length) return
      const { data } = await api.patch(this.ruta(), { datos, motivo: this.motivo || null }, { headers: this.cabecera() })
      this.aplicar(data)
    },
    async guardar() {
      this.ocupado = true; this.error = ''; this.erroresCampos = []; this.mensaje = ''
      try { await this.persistir(); this.mensaje = 'Cambios guardados.' }
      catch (e) { this.mostrarError(e) }
      finally { this.ocupado = false }
    },
    async finalizar() {
      this.ocupado = true; this.error = ''; this.erroresCampos = []; this.mensaje = ''
      try {
        await this.persistir()
        await api.post(this.ruta() + '/finalizar', null, { headers: this.cabecera() })
        await this.$store.dispatch('auth/fetchProfile')
        this.$router.push('/dashboard')
      } catch (e) {
        if (!e.response) {
          // La respuesta pudo perderse después de confirmar la transacción.
          try {
            const { data } = await api.get(this.ruta())
            if (data.estado === 'completada' && !data.revision_solicitada) {
              await this.$store.dispatch('auth/fetchProfile')
              this.$router.push('/dashboard')
              return
            }
          } catch (_) { /* Se informa la falla original. */ }
        }
        this.mostrarError(e)
      } finally { this.ocupado = false }
    },
    recargar() {
      if (JSON.stringify(this.form) !== JSON.stringify(this.original) && !window.confirm('¿Descartar los cambios sin guardar?')) return
      this.mensaje = ''; this.cargar()
    },
    async subirLogo() {
      this.ocupado = true; this.error = ''; this.mensaje = ''
      const archivo = new FormData()
      archivo.append('file', this.archivo)
      try {
        const { data } = await api.post(`/api/v1/companies/${this.empresaId}/logo`, archivo, {
          headers: { ...this.cabecera(), 'Content-Type': 'multipart/form-data' }
        })
        this.logo = (api.defaults?.baseURL || '') + data.logo_url; this.version = data.version
        this.archivo = null; this.mensaje = 'Logo actualizado.'
      } catch (e) { this.mostrarError(e) }
      finally { this.ocupado = false }
    },
    async solicitarRevision() {
      this.ocupado = true; this.error = ''; this.mensaje = ''
      try {
        const { data } = await api.post(this.ruta() + '/solicitar-revision', { motivo: this.motivoRevision }, { headers: this.cabecera() })
        this.version = data.version; this.revision = data.revision_solicitada
        this.mensaje = 'Revisión solicitada.'; this.motivoRevision = ''
      } catch (e) { this.mostrarError(e) }
      finally { this.ocupado = false }
    }
  }
}
</script>
<style scoped>
.configuracion { max-width: 48rem; margin: auto; padding: 1.5rem; }
.campo { display: grid; gap: .3rem; margin: .8rem 0; }
input, select { padding: .45rem; }
button { margin: .4rem .5rem .4rem 0; }
img { max-width: 10rem; display: block; }
section { margin-top: 1.5rem; }
[role="alert"] { color: #a32020; }
</style>
