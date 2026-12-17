import { isAccessActive } from './access-expiration';

// Use an exact reserved timestamp in the already-existing access expiration column.
// This avoids introducing a new database column for approval status.
export const PENDING_APPROVAL_TIMESTAMP = '2000-01-01T00:00:00.000Z';
export const PENDING_APPROVAL_EXPIRATION = new Date(PENDING_APPROVAL_TIMESTAMP);

export function isPendingUserApproval(accessExpiresAt: Date | string | null | undefined): boolean {
  if (!accessExpiresAt) return false;
  const timestamp = accessExpiresAt instanceof Date ? accessExpiresAt.getTime() : new Date(accessExpiresAt).getTime();
  return Number.isFinite(timestamp) && timestamp === PENDING_APPROVAL_EXPIRATION.getTime();
}

export function isApprovedUserAccessActive(
  accessExpiresAt: Date | string | null | undefined,
  now = new Date()
): boolean {
  if (isPendingUserApproval(accessExpiresAt)) return false;
  const expiration = accessExpiresAt
    ? accessExpiresAt instanceof Date
      ? accessExpiresAt
      : new Date(accessExpiresAt)
    : null;
  if (expiration && !Number.isFinite(expiration.getTime())) return false;
  return isAccessActive(expiration, now);
}
