<template>
  <section class="reporte-retenciones-container">
    <h2>Auxiliar de retenciones</h2>
    <div class="filters-bar">
      <label>Desde <input type="date" v-model="desde" /></label>
      <label>Hasta <input type="date" v-model="hasta" /></label>
      <button class="btn btn-primary" :disabled="loading" @click="load">Consultar</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="data">
      <p role="status">{{ data.status === 'INCOMPLETO' ? 'Información incompleta' : 'Borrador para revisión contable' }}</p>
      <p v-if="data.incomplete_documents.length">Revisar {{ data.incomplete_documents.join(', ') }}</p>
      <table v-if="data.entries.length" class="retenciones-table">
        <thead><tr><th>Fecha</th><th>Documento</th><th>Tercero</th><th>Concepto</th><th>Tipo</th><th>Base</th><th>Importe</th></tr></thead>
        <tbody><tr v-for="(entry,i) in data.entries" :key="i">
          <td>{{ entry.date }}</td><td>{{ entry.document }}</td><td>{{ entry.partner }}</td>
          <td>{{ entry.concept }}</td><td>{{ entry.direction }}</td><td>{{ entry.base }}</td><td>{{ entry.amount }}</td>
        </tr></tbody>
      </table>
      <p v-else>Sin retenciones registradas en el período</p>
    </template>
  </section>
</template>

<script>
import api from '@/services/api'
export default {
  name: 'ReporteRetencionesView',
  data: () => ({data:null, desde:'', hasta:'', loading:false, error:null}),
  mounted() { this.load() },
  methods: {
    async load() {
      this.loading = true
      this.error = null
      this.data = null
      try {
        const {data} = await api.get('/api/v1/accounting/reporte-retenciones/', {
          params: { company_id: this.$store.getters['company/selectedCompanyId'],
            date_from: this.desde || undefined, date_to: this.hasta || undefined }
        })
        this.data = data
      } catch (error) {
        this.error = error.response?.data?.detail || 'Error al consultar el auxiliar'
      } finally {
        this.loading = false
      }
    }
  }
}
</script>
<style scoped>
.reporte-retenciones-container { max-width: 1400px; margin: 0 auto; padding: 20px; }
.page-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 25px; flex-wrap: wrap; gap: 15px; }
.page-header h2 { color: #2c3e50; margin: 0; }
.page-actions { display: flex; gap: 10px; }
.filters-bar { display: flex; gap: 20px; margin-bottom: 25px; flex-wrap: wrap; background: #f8f9fa; padding: 15px; border-radius: 8px; }
.filter-group { display: flex; flex-direction: column; gap: 5px; }
.filter-group label { font-size: 0.85rem; font-weight: 600; color: #495057; }
.filter-group input { padding: 8px 12px; border: 2px solid #ddd; border-radius: 6px; }
.loading-state { text-align: center; padding: 40px; }
.loading-state .spinner { border: 4px solid #f3f3f3; border-top: 4px solid #007bff; border-radius: 50%; width: 40px; height: 40px; animation: spin 1s linear infinite; margin: 0 auto 20px; }
@keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
.alert { padding: 15px; border-radius: 6px; margin-bottom: 20px; }
.alert-danger { background-color: #f8d7da; color: #721c24; border: 1px solid #f5c6cb; }
.company-header { background: #e9ecef; padding: 15px 20px; border-radius: 8px; margin-bottom: 20px; }
.company-header h3 { margin: 0 0 5px 0; color: #2c3e50; }
.company-header p { margin: 2px 0; color: #6c757d; font-size: 0.9rem; }
.table-responsive { overflow-x: auto; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.05); }
.retenciones-table { width: 100%; border-collapse: collapse; background: white; min-width: 1100px; }
.retenciones-table th, .retenciones-table td { padding: 12px 10px; text-align: left; border-bottom: 1px solid #eee; white-space: nowrap; }
.retenciones-table th { background-color: #2c3e50; color: white; font-weight: 600; font-size: 0.8rem; text-transform: uppercase; }
.retenciones-table tbody tr:hover { background-color: #f8f9ff; }
.retenciones-table tfoot .totals-row { background-color: #e9ecef; font-weight: 700; }
.retenciones-table tfoot td { border-top: 2px solid #2c3e50; }
.retenciones-table tfoot .subtotals-row { background-color: #f8f9fa; }
.text-right { text-align: right !important; }
.type-badge { padding: 3px 8px; border-radius: 4px; font-size: 0.75rem; font-weight: 600; }
.badge-sale { background: #d4edda; color: #155724; }
.badge-purchase { background: #cce5ff; color: #004085; }
.empty-state { text-align: center; padding: 40px 20px; color: #6c757d; }
.empty-state i { font-size: 3rem; margin-bottom: 15px; }
.btn { padding: 10px 16px; border: none; border-radius: 6px; cursor: pointer; font-size: 0.9rem; display: inline-flex; align-items: center; gap: 6px; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-primary { background: #007bff; color: white; }
.btn-primary:hover:not(:disabled) { background: #0056b3; }
.btn-secondary { background: #6c757d; color: white; }
.btn-secondary:hover:not(:disabled) { background: #545b62; }
</style>
