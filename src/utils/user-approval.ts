import { isAccessActive } from './access-expiration';

export type ApprovalFlag = boolean | number | null | undefined;

export function isApprovedUserAccessActive(
  isApproved: ApprovalFlag,
  accessExpiresAt: Date | string | null,
  now = new Date()
): boolean {
  const approved = isApproved === true || isApproved === 1;
  const expiration = accessExpiresAt
    ? accessExpiresAt instanceof Date
      ? accessExpiresAt
      : new Date(accessExpiresAt)
    : null;

  return approved && isAccessActive(expiration, now);
}
