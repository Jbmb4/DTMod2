import assert from 'node:assert/strict';
import {
  isApprovedUserAccessActive,
  isPendingUserApproval,
  PENDING_APPROVAL_EXPIRATION,
  PENDING_APPROVAL_TIMESTAMP,
} from '../src/utils/user-approval';

const now = new Date('2026-12-17T12:00:00.000Z');
const future = new Date('2026-12-18T12:00:00.000Z');
const past = new Date('2026-12-16T12:00:00.000Z');

assert.equal(isPendingUserApproval(PENDING_APPROVAL_EXPIRATION), true, 'sentinel date represents pending approval');
assert.equal(isPendingUserApproval(PENDING_APPROVAL_TIMESTAMP), true, 'serialized sentinel date remains recognizable');
assert.equal(isPendingUserApproval(null), false, 'lifetime account is not pending');
assert.equal(isApprovedUserAccessActive(PENDING_APPROVAL_EXPIRATION, now), false, 'pending account is denied');
assert.equal(isApprovedUserAccessActive(null, now), true, 'approved lifetime account is allowed');
assert.equal(isApprovedUserAccessActive(future, now), true, 'approved account with active expiry is allowed');
assert.equal(isApprovedUserAccessActive(past, now), false, 'expired access is denied');
assert.equal(isApprovedUserAccessActive('not-a-date', now), false, 'invalid expiry is denied');

console.log('user-approval tests passed');
