import { baseRequest } from "@/services/api";
import type { AuthUser, ManagedUser } from "./types";

export const authApi = {
  login: (username: string, password: string) =>
    baseRequest<AuthUser>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  logout: () =>
    baseRequest<void>("/api/auth/logout", { method: "POST" }),
  me: () => baseRequest<AuthUser>("/api/auth/me"),
  users: () => baseRequest<{ users: ManagedUser[] }>("/api/auth/users"),
  createUser: (username: string, password: string) =>
    baseRequest<ManagedUser>("/api/auth/users", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  updateCredentials: (values: { username?: string; password?: string; target_user_id?: number }) =>
    baseRequest<ManagedUser>("/api/auth/credentials", {
      method: "PATCH",
      body: JSON.stringify(values),
    }),
};
