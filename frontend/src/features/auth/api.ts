import { api } from "@/lib/api";
import type { TokenResponse, User } from "@/lib/types";
import {retryStartup} from '@/lib/startup';

export interface SignupInput {
  email: string;
  password: string;
  full_name: string;
}

export interface LoginInput {
  email: string;
  password: string;
}

/**
 * Both endpoints take JSON and return the token *plus* the user, so a successful
 * signup logs straight in without a second request.
 */
export async function signup(input: SignupInput, onWait?: () => void): Promise<TokenResponse> {
  // Warm/validate the API with a read, then submit account creation exactly once.
  await retryStartup(remaining => api.get('/ready', {timeout: Math.min(15000, remaining)}), {onWait});
  const { data } = await api.post<TokenResponse>("/auth/signup", input);
  return data;
}

export async function login(input: LoginInput, onWait?: () => void): Promise<TokenResponse> {
  // Credential verification is safe to repeat; transaction writes are never retried.
  const { data } = await retryStartup(remaining => api.post<TokenResponse>("/auth/login", input, {timeout: Math.min(15000, remaining)}), {onWait});
  return data;
}

export async function fetchCurrentUser(signal?: AbortSignal): Promise<User> {
  const { data } = await retryStartup(remaining => api.get<User>("/auth/me", {timeout: Math.min(15000, remaining), signal}));
  return data;
}
