import { createBrowserRouter } from 'react-router-dom'
import { ChatPage } from '../pages/ChatPage.tsx'
import { ForgotPasswordPage } from '../pages/ForgotPasswordPage.tsx'
import { LandingPage } from '../pages/LandingPage.tsx'
import { NotFoundPage } from '../pages/NotFoundPage.tsx'
import { PlaceholderPage } from '../pages/PlaceholderPage.tsx'
import { SignInPage } from '../pages/SignInPage.tsx'
import { SignUpPage } from '../pages/SignUpPage.tsx'

export const router = createBrowserRouter([
  { path: '/', element: <LandingPage /> },
  { path: '/chat', element: <ChatPage /> },
  { path: '/chat/:conversationId', element: <ChatPage /> },
  { path: '/login', element: <SignInPage /> },
  { path: '/signup', element: <SignUpPage /> },
  { path: '/forgot-password', element: <ForgotPasswordPage /> },
  { path: '/verify-otp', element: <PlaceholderPage title="Verify code" description="The 6-digit OTP verification screen is planned for the password recovery slice." /> },
  { path: '/reset-password', element: <PlaceholderPage title="Set a new password" description="This one-time reset authorization screen is planned for the password recovery slice." /> },
  { path: '/settings', element: <PlaceholderPage title="Settings" description="Profile and session controls are planned for a later slice." /> },
  { path: '*', element: <NotFoundPage /> },
])
