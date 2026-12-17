import { apiRequest } from './client'
import type { LoginResponse, User } from '../types'

export function login(email: string, password: string): Promise<LoginResponse> {
  return apiRequest<LoginResponse>('/api/auth/login', {
    method: 'POST',
    body: { email, password },
    auth: false,
  })
}

export function me(): Promise<User> {
  return apiRequest<User>('/api/auth/me')
}
