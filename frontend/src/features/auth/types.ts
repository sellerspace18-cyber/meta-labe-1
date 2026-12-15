export type UserRole = "ADMIN" | "USER";

export interface AuthUser {
  id: number;
  username: string;
  role: UserRole;
  permissions: string[];
}

export interface ManagedUser extends AuthUser {
  is_active: boolean;
  created_by: number | null;
  created_at: string;
  updated_at: string;
}
