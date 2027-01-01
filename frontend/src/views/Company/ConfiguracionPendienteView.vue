<template>
  <main class="aviso">
    <h1>Configuración pendiente</h1>
    <p>Solicite al administrador de la empresa que complete la configuración inicial.</p>
    <button type="button" @click="reintentar">Consultar estado</button>
    <button type="button" @click="salir">Cerrar sesión</button>
    <p v-if="error" role="alert">{{ error }}</p>
  </main>
</template>
<script>
export default {
  data() { return { error: '' } },
  methods: {
    async reintentar() {
      try {
        const usuario = await this.$store.dispatch('auth/fetchProfile')
        if (usuario.estado_configuracion !== 'pendiente') this.$router.push('/dashboard')
        else if (['company:read', 'company:update'].every(p => usuario.permissions.includes(p))) this.$router.push('/companies')
        else this.error = 'La configuración sigue pendiente.'
      } catch (e) { this.error = 'No fue posible consultar el estado.' }
    },
    async salir() {
      await this.$store.dispatch('auth/logout')
      this.$router.push('/login')
    }
  }
}
</script>
<style scoped>
.aviso { max-width: 40rem; margin: 3rem auto; padding: 1rem; }
button { margin-right: .75rem; }
</style>
