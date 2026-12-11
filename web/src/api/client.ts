import axios, { type AxiosInstance } from 'axios'
import { ElMessage } from 'element-plus'

/**
 * The shared http client of the web frontend.
 */
const client: AxiosInstance = axios.create({
  baseURL: '/api',
  timeout: 30000
})

client.interceptors.request.use(config => {
  const token: string = localStorage.getItem('vnpy_token') || ''
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

client.interceptors.response.use(
  response => response,
  error => {
    const detail: string = error?.response?.data?.detail || error.message || '请求失败'
    ElMessage.error(detail)
    return Promise.reject(error)
  }
)

export default client
