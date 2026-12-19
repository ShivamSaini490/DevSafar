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

const accountServiceMessages = {
  unavailableMessage: 'The account service is temporarily unavailable. Please try again shortly.',
  networkErrorMessage: 'Could not reach the DevSafar account service. Please try again shortly.',
}

export const authApi = {
  signup: (payload: SignupPayload) => apiRequest<User>('/api/v1/auth/signup', {
    method: 'POST',
    body: payload,
    validationMessage: 'Please check your account details and try again.',
    ...accountServiceMessages,
  }),
  login: (payload: LoginPayload) => apiRequest<AuthResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: payload,
    validationMessage: 'Please enter a valid email and password.',
    ...accountServiceMessages,
  }),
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
