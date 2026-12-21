import { useAuth } from '@/modules/auth/AuthProvider';

/** Whether the signed-in person holds a permission. The API decides; this only hides buttons. */
export function useCan(permission: string): boolean {
  const { user } = useAuth();
  if (!user) return false;
  return user.is_admin || user.permissions.includes(permission);
}
