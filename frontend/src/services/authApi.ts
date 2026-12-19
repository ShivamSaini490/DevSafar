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

const recoveryMessages = {
  ...accountServiceMessages,
  notFoundMessage: 'Password recovery is unavailable. Please try again later.',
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
  forgotPassword: (email: string, signal?: AbortSignal) => apiRequest<MessageResponse>('/api/v1/auth/forgot-password', {
    ...recoveryMessages,
    method: 'POST',
    body: { email },
    signal,
    validationMessage: 'Please enter a valid email address.',
  }),
  resendPasswordCode: (email: string, signal?: AbortSignal) => apiRequest<MessageResponse>('/api/v1/auth/resend-otp', {
    ...recoveryMessages,
    method: 'POST',
    body: { email },
    signal,
    validationMessage: 'Please enter a valid email address.',
  }),
  verifyPasswordCode: (email: string, code: string, signal?: AbortSignal) => apiRequest<{ reset_grant: string }>('/api/v1/auth/verify-otp', {
    ...recoveryMessages,
    method: 'POST',
    body: { email, code },
    signal,
    validationMessage: 'Please enter the six-digit code from your email.',
  }),
  resetPassword: (grant: string, password: string, confirmation: string, signal?: AbortSignal) =>
    apiRequest<MessageResponse>('/api/v1/auth/reset-password', {
      ...recoveryMessages,
      method: 'POST',
      body: { reset_grant: grant, new_password: password, confirm_password: confirmation },
      signal,
      validationMessage: 'Choose a stronger password and make sure both passwords match.',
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
