<template>
  <header class="top-header">
    <div class="header-left">
      <button class="menu-toggle" @click="$emit('toggle-sidebar')">☰</button>
      <span class="page-title">{{ title }}</span>
    </div>
    <div class="header-right">
      <span class="company-name" v-if="company">{{ company.name }}</span>
      <span class="user-info" v-if="username">
        <i class="fas fa-user"></i> {{ username }}
      </span>
      <button class="btn-logout" @click="onLogout">Cerrar Sesión</button>
      <button class="btn-logout btn-password" @click="showPasswordModal = true">Cambiar Contraseña</button>
    </div>

    <!-- Modal cambiar contraseña -->
    <div v-if="showPasswordModal" class="modal-overlay" @click.self="showPasswordModal = false">
      <div class="modal">
        <div class="modal-header">
          <h3>Cambiar Contraseña</h3>
          <button class="close-btn" @click="showPasswordModal = false">&times;</button>
        </div>
        <form @submit.prevent="changePassword">
          <div class="form-group">
            <label>Contraseña actual *</label>
            <input type="password" v-model="passwordForm.current_password" required autocomplete="current-password" />
          </div>
          <div class="form-group">
            <label>Nueva contraseña *</label>
            <input type="password" v-model="passwordForm.new_password" required autocomplete="new-password" />
            <small class="hint">Debe incluir: mayúscula, minúscula, número y carácter especial</small>
          </div>
          <div class="form-group">
            <label>Confirmar nueva contraseña *</label>
            <input type="password" v-model="passwordForm.confirm_password" required autocomplete="new-password" />
          </div>
          <div class="form-actions">
            <button type="button" class="btn btn-secondary" @click="showPasswordModal = false">Cancelar</button>
            <button type="submit" class="btn btn-primary" :disabled="passwordLoading">
              {{ passwordLoading ? 'Guardando...' : 'Guardar' }}
            </button>
          </div>
          <div v-if="passwordError" class="error-message">{{ passwordError }}</div>
          <div v-if="passwordSuccess" class="success-message">{{ passwordSuccess }}</div>
        </form>
      </div>
    </div>
  </header>
</template>

<script>
import api from '@/services/api'

export default {
  name: 'TopHeader',
  props: {
    title: {
      type: String,
      default: ''
    }
  },
  data() {
    return {
      showPasswordModal: false,
      passwordLoading: false,
      passwordError: null,
      passwordSuccess: null,
      passwordForm: {
        current_password: '',
        new_password: '',
        confirm_password: ''
      }
    }
  },
  computed: {
    username() {
      return this.$store.getters['auth/user']?.username || null
    },
    company() {
      return this.$store.getters['company/getCompany'] || null
    }
  },
  methods: {
    async fetchCompanies() {
      try {
        await this.$store.dispatch('company/fetchCompanies')
        const companies = this.$store.getters['company/getCompanies'] || []
        // ponytail: platform-admin has no tenant; don't pollute every request
        // with ?company_id=N (the api.js interceptor would inject it globally).
        const isPlatformAdmin = this.$store.getters['auth/isPlatformAdmin']
        if (isPlatformAdmin) {
          sessionStorage.removeItem('selectedCompanyId')
          this.$store.commit('company/setCompany', null)
        } else if (companies.length > 0) {
          this.$store.commit('company/setCompany', companies[0])
          sessionStorage.setItem('selectedCompanyId', companies[0].id)
        }
      } catch (err) {
        console.error('Error fetching companies:', err)
      }
    },
    async changePassword() {
      this.passwordError = null
      this.passwordSuccess = null
      if (this.passwordForm.new_password !== this.passwordForm.confirm_password) {
        this.passwordError = 'Las contraseñas no coinciden'
        return
      }
      this.passwordLoading = true
      try {
        await api.put('/api/v1/users/me/password', {
          current_password: this.passwordForm.current_password,
          new_password: this.passwordForm.new_password
        })
        this.passwordSuccess = 'Contraseña actualizada exitosamente'
        this.passwordForm = { current_password: '', new_password: '', confirm_password: '' }
      } catch (err) {
        this.passwordError = err.response?.data?.detail || 'Error al cambiar la contraseña'
      } finally {
        this.passwordLoading = false
      }
    },
    onLogout() {
      this.$store.dispatch('auth/logout').then(() => {
        sessionStorage.removeItem('selectedCompanyId')
        this.$router.push('/login')
      })
    }
  },
  mounted() {
    this.fetchCompanies()
  }
}
</script>

<style scoped>
.top-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.75rem 1.5rem;
  background-color: #fff;
  border-bottom: 1px solid #e0e0e0;
  position: sticky;
  top: 0;
  z-index: 50;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 1rem;
}

.menu-toggle {
  background: none;
  border: none;
  font-size: 1.5rem;
  cursor: pointer;
  color: #333;
}

.page-title {
  font-size: 1.25rem;
  font-weight: 600;
  color: #2c3e50;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 1rem;
}

.company-name {
  color: #2c3e50;
  font-size: 0.9rem;
  font-weight: 600;
  padding: 4px 12px;
  background: #f0f4f8;
  border-radius: 4px;
}

.user-info {
  color: #666;
  font-size: 0.9rem;
}

.user-info i {
  margin-right: 4px;
}

.btn-logout {
  padding: 0.5rem 1rem;
  background-color: #dc3545;
  color: white;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-size: 0.9rem;
}

.btn-logout:hover {
  background-color: #c82333;
}

.btn-password {
  background-color: #6c757d;
}

.btn-password:hover {
  background-color: #5a6268;
}

.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  justify-content: center;
  align-items: center;
  z-index: 1000;
}

.modal {
  background: white;
  border-radius: 8px;
  padding: 25px;
  width: 90%;
  max-width: 440px;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}

.close-btn {
  background: none;
  border: none;
  font-size: 24px;
  cursor: pointer;
  color: #666;
}

.form-group {
  margin-bottom: 15px;
}

.form-group label {
  display: block;
  margin-bottom: 5px;
  font-weight: 600;
}

.form-group input {
  width: 100%;
  padding: 10px;
  border: 1px solid #ddd;
  border-radius: 4px;
  box-sizing: border-box;
}

.hint {
  color: #666;
  font-size: 0.85rem;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 20px;
}

.btn {
  padding: 8px 16px;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-weight: 500;
}

.btn-primary { background: #007bff; color: white; }
.btn-secondary { background: #6c757d; color: white; }

.error-message {
  background: #f8d7da;
  color: #721c24;
  padding: 10px;
  border-radius: 4px;
  margin-top: 10px;
}

.success-message {
  background: #d4edda;
  color: #155724;
  padding: 10px;
  border-radius: 4px;
  margin-top: 10px;
}
</style>