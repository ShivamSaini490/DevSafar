import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, hasSessionHint } from '../services/apiClient.ts'
import { authApi } from '../services/authApi.ts'
import type {
  ChangePasswordPayload,
  EmailChangeRequestPayload,
  EmailChangeVerifyPayload,
  LoginPayload,
  SignupPayload,
  UpdateProfilePayload,
  User,
  VerifyPasswordPayload,
} from '../types/auth.ts'

const ME_KEY = ['me']

async function fetchMe(): Promise<User | null> {
  try {
    return await authApi.me()
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      return null
    }
    throw error
  }
}

export function useAuth() {
  const queryClient = useQueryClient()
  const sessionHint = hasSessionHint()

  // Guests have no CSRF cookie, so they never trigger a 401 on the landing page.
  const me = useQuery({ queryKey: ME_KEY, queryFn: fetchMe, enabled: sessionHint, staleTime: 60_000 })

  const login = useMutation({
    mutationFn: (payload: LoginPayload) => authApi.login(payload),
    onSuccess: ({ user }) => queryClient.setQueryData(ME_KEY, user),
  })

  // Signup sets no cookie on the backend, so a new account signs in straight after.
  const signup = useMutation({
    mutationFn: async (payload: SignupPayload) => {
      await authApi.signup(payload)
      return authApi.login({ email: payload.email, password: payload.password })
    },
    onSuccess: ({ user }) => queryClient.setQueryData(ME_KEY, user),
  })

  const logout = useMutation({
    mutationFn: () => authApi.logout(),
    onSettled: () => queryClient.setQueryData(ME_KEY, null),
  })

  const updateProfile = useMutation({
    mutationFn: (payload: UpdateProfilePayload) => authApi.updateProfile(payload),
    onSuccess: (user) => queryClient.setQueryData(ME_KEY, user),
  })

  const requestEmailChange = useMutation({
    mutationFn: (payload: EmailChangeRequestPayload) => authApi.requestEmailChange(payload),
  })

  const verifyEmailChange = useMutation({
    mutationFn: (payload: EmailChangeVerifyPayload) => authApi.verifyEmailChange(payload),
    onSuccess: (user) => queryClient.setQueryData(ME_KEY, user),
  })

  const changePassword = useMutation({
    mutationFn: (payload: ChangePasswordPayload) => authApi.changePassword(payload),
    onSuccess: () => queryClient.setQueryData(ME_KEY, null),
  })

  const verifyPassword = useMutation({
    mutationFn: (payload: VerifyPasswordPayload) => authApi.verifyPassword(payload),
  })

  return {
    user: me.data ?? null,
    isCheckingSession: sessionHint && me.isPending,
    login,
    signup,
    logout,
    updateProfile,
    requestEmailChange,
    verifyEmailChange,
    changePassword,
    verifyPassword,
  }
}
