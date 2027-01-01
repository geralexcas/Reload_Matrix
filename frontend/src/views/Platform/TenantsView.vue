<template>
  <div class="tenants-view">
    <div class="view-header">
      <h2>Gestión de Empresas</h2>
      <button class="btn btn-primary" @click="$router.push('/platform/tenants/create')">
        <i class="fas fa-plus" aria-hidden="true"></i> Crear Empresa
      </button>
    </div>

    <div v-if="loading" class="loading">Cargando empresas...</div>
    <div v-else>
      <table v-if="tenants.length" class="data-table" role="table">
        <thead role="rowgroup">
          <tr role="row">
            <th scope="col" role="columnheader">ID</th>
            <th scope="col" role="columnheader">Nombre</th>
            <th scope="col" role="columnheader">NIT</th>
            <th scope="col" role="columnheader">Régimen</th>
            <th scope="col" role="columnheader">Estado</th>
            <th scope="col" role="columnheader">Configuración</th>
            <th scope="col" role="columnheader">Período de prueba</th>
            <th scope="col" role="columnheader">Acciones</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          <tr v-for="t in tenants" :key="t.id" role="row">
            <td role="cell" data-etiqueta="ID">{{ t.id }}</td>
            <td role="cell" data-etiqueta="Nombre">{{ t.name }}</td>
            <td role="cell" data-etiqueta="NIT">{{ t.nit }}-{{ t.dv }}</td>
            <td role="cell" data-etiqueta="Régimen">{{ t.regimen }}</td>
            <td role="cell" data-etiqueta="Estado">
              <span :class="['badge', t.is_active ? 'badge-success' : 'badge-danger']">
                {{ t.is_active ? 'Activo' : 'Inactivo' }}
              </span>
            </td>
            <td role="cell" data-etiqueta="Configuración">
              {{ t.estado_configuracion || 'heredada' }}
              <span v-if="t.tiene_administrador === false && t.estado_configuracion === 'pendiente'"> · Sin administrador asignado</span>
            </td>
            <td role="cell" data-etiqueta="Período de prueba">
              <span class="badge badge-prueba">{{ estadoPrueba(t) }}</span>
            </td>
            <td class="celda-acciones" role="cell">
              <div class="acciones-empresa">
                <router-link
                  class="btn btn-detalle"
                  :to="`/platform/tenants/${t.id}`"
                  :aria-label="`Ver detalle de ${t.name}`"
                >
                  <i class="fas fa-eye" aria-hidden="true"></i>
                  Ver detalle
                </router-link>
                <button
                  type="button"
                  class="btn"
                  :class="t.is_active ? 'btn-desactivar' : 'btn-activar'"
                  :disabled="cambiandoEstado[t.id]"
                  :aria-label="cambiandoEstado[t.id] ? `Cambiando estado de ${t.name}` : `${t.is_active ? 'Desactivar' : 'Activar'} ${t.name}`"
                  @click="toggleActive(t)"
                >
                  <i :class="['fas', t.is_active ? 'fa-ban' : 'fa-check']" aria-hidden="true"></i>
                  {{ cambiandoEstado[t.id] ? 'Guardando…' : (t.is_active ? 'Desactivar' : 'Activar') }}
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="empty">No hay empresas registradas.</p>
    </div>
    <div v-if="error" class="error-message" role="alert">{{ error }}</div>
  </div>
</template>

<script>
import { estadoPrueba } from '@/utils/periodoPrueba'

export default {
  name: 'TenantsView',
  data() {
    return {
      loading: true,
      error: null,
      cambiandoEstado: {}
    }
  },
  computed: {
    tenants() {
      return this.$store.getters['admin/getTenants'] || []
    }
  },
  methods: {
    estadoPrueba,
    async fetchTenants() {
      this.loading = true
      try {
        await this.$store.dispatch('admin/fetchTenants')
      } catch (err) {
        this.error = err.response?.data?.detail || 'Error al cargar empresas'
      } finally {
        this.loading = false
      }
    },
    async toggleActive(tenant) {
      if (this.cambiandoEstado[tenant.id]) return
      const action = tenant.is_active ? 'desactivar' : 'activar'
      if (!window.confirm(`¿Desea ${action} la empresa «${tenant.name}»?`)) return
      this.error = null
      this.cambiandoEstado[tenant.id] = true
      try {
        const { data } = await this.$store.dispatch('admin/toggleTenantActive', tenant.id)
        this.$store.commit('admin/setTenants', this.tenants.map(empresa =>
          empresa.id === tenant.id ? { ...empresa, is_active: data.is_active } : empresa
        ))
      } catch (err) {
        this.error = err.response?.data?.detail || 'Error al cambiar estado'
      } finally {
        delete this.cambiandoEstado[tenant.id]
      }
    }
  },
  mounted() {
    this.fetchTenants()
  }
}
</script>

<style scoped>
.tenants-view {
  max-width: 1200px;
  margin: 0 auto;
  padding: 20px;
}
.view-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  background: white;
  border-radius: 8px;
  overflow: hidden;
  box-shadow: 0 2px 10px rgba(0,0,0,0.1);
}
.data-table th,
.data-table td {
  padding: 12px 15px;
  text-align: left;
  border-bottom: 1px solid #eee;
}
.data-table th {
  background: #f8f9fa;
  font-weight: 600;
}
.badge {
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 0.8rem;
  font-weight: 500;
}
.badge-success { background: #28a745; color: white; }
.badge-danger { background: #dc3545; color: white; }
.badge-prueba { background: #f1f5f9; color: #334155; }
.acciones-empresa {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  padding: 8px 12px;
  border: 1px solid;
  border-radius: 6px;
  cursor: pointer;
  font: inherit;
  font-weight: 600;
  line-height: 1.25;
  text-decoration: none;
  white-space: nowrap;
}
.btn-primary { background: #1456b8; color: #fff; border-color: #1456b8; }
.btn-primary:hover { background: #104390; }
.btn-detalle { background: #eff6ff; color: #174984; border-color: #829cc3; }
.btn-detalle:hover { background: #dbeafe; }
.btn-desactivar { background: #fff1f2; color: #931b2d; border-color: #cb8190; }
.btn-desactivar:hover:not(:disabled) { background: #ffe4e6; }
.btn-activar { background: #ecfdf3; color: #14603b; border-color: #71a98b; }
.btn-activar:hover:not(:disabled) { background: #d1fae5; }
.btn:focus-visible {
  outline: 3px solid #174984;
  outline-offset: 2px;
}
.btn:disabled {
  cursor: wait;
  opacity: 0.7;
}
@media (max-width: 760px) {
  .view-header {
    align-items: flex-start;
    flex-wrap: wrap;
    gap: 12px;
  }
  .data-table {
    display: block;
    background: transparent;
    box-shadow: none;
    overflow: visible;
  }
  .data-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .data-table tbody {
    display: grid;
    gap: 12px;
  }
  .data-table tr {
    display: block;
    padding: 8px 12px;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    background: #fff;
  }
  .data-table td {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 10px;
    padding: 6px 0;
    overflow-wrap: anywhere;
  }
  .data-table td[data-etiqueta]::before {
    content: attr(data-etiqueta);
    flex-shrink: 0;
    font-weight: 600;
  }
  .data-table td.celda-acciones {
    display: block;
    padding-top: 10px;
    border: none;
  }
}
.loading, .empty {
  text-align: center;
  padding: 40px;
  color: #666;
}
.error-message {
  background: #f8d7da;
  color: #721c24;
  padding: 10px;
  border-radius: 4px;
  margin-top: 10px;
}
</style>
