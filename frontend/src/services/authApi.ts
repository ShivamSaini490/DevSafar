import type {
  AuthResponse,
  ChangePasswordPayload,
  EmailChangeRequestPayload,
  EmailChangeVerifyPayload,
  LoginPayload,
  MessageResponse,
  SignupPayload,
  UpdateProfilePayload,
  User,
  VerifyPasswordPayload,
} from '../types/auth.ts'
import { apiRequest } from './apiClient.ts'

export const authApi = {
  signup: (payload: SignupPayload) => apiRequest<User>('/api/v1/auth/signup', { method: 'POST', body: payload }),
  login: (payload: LoginPayload) => apiRequest<AuthResponse>('/api/v1/auth/login', { method: 'POST', body: payload }),
  logout: () => apiRequest<MessageResponse>('/api/v1/auth/logout', { method: 'POST' }),
  me: () => apiRequest<User>('/api/v1/users/me'),
  updateProfile: (payload: UpdateProfilePayload) =>
    apiRequest<User>('/api/v1/users/me', { method: 'PATCH', body: payload }),
  requestEmailChange: (payload: EmailChangeRequestPayload) =>
    apiRequest<MessageResponse>('/api/v1/users/me/email-change/request', { method: 'POST', body: payload }),
  verifyEmailChange: (payload: EmailChangeVerifyPayload) =>
    apiRequest<User>('/api/v1/users/me/email-change/verify', { method: 'POST', body: payload }),
  changePassword: (payload: ChangePasswordPayload) =>
    apiRequest<MessageResponse>('/api/v1/users/me/change-password', { method: 'POST', body: payload }),
  verifyPassword: (payload: VerifyPasswordPayload) =>
    apiRequest<MessageResponse>('/api/v1/users/me/verify-password', {
      method: 'POST',
      body: payload,
      notFoundMessage: 'Password verification is unavailable. Restart the DevSafar backend and try again.',
    }),
}
