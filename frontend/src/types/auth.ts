export interface User {
  id: string
  name: string
  email: string
  created_at: string
  updated_at: string
}

export interface AuthResponse {
  user: User
}

export interface LoginPayload {
  email: string
  password: string
}

export interface SignupPayload extends LoginPayload {
  name: string
  confirm_password: string
}

export interface MessageResponse {
  message: string
}

export interface UpdateProfilePayload {
  name: string
}

export interface EmailChangeRequestPayload {
  new_email: string
  current_password: string
}

export interface EmailChangeVerifyPayload {
  new_email: string
  code: string
}

export interface ChangePasswordPayload {
  current_password: string
  new_password: string
  confirm_password: string
}

export interface VerifyPasswordPayload {
  current_password: string
}
