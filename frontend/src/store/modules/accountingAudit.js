import api from '@/services/api'

const base = '/api/v1/accounting/audit'
const initial = () => ({ company: null, generation: 0, periods: [], permissions: [], assignees: [], user: null })
export default {
  namespaced: true,
  state: initial,
  mutations: {
    select(state, company) {
      const generation = state.generation + 1
      Object.assign(state, initial(), { company, generation })
    },
    configure(state, data) {
      Object.assign(state, data)
    }
  },
  actions: {
    async select({ commit, dispatch }, company) {
      commit('select', company)
      if (company) await dispatch('request', { path: '/periods', configure: true })
    },
    async request({ state, commit }, { path, method = 'get', data, params, blob, configure }) {
      const { company, generation } = state
      if (!company) return null
      try {
        const response = await api.request({
          url: base + path, method, data, params: { ...params, company_id: company },
          responseType: blob ? 'blob' : 'json'
        })
        if (state.generation !== generation) return null
        if (configure) commit('configure', response.data)
        return response.data
      } catch (error) {
        if (state.generation !== generation) return null
        throw error
      }
    }
  }
}
