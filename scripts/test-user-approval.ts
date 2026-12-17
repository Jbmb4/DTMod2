import assert from 'node:assert/strict';
import { isApprovedUserAccessActive } from '../src/utils/user-approval';

const now = new Date('2026-12-17T12:00:00.000Z');
const future = new Date('2026-12-18T12:00:00.000Z');
const past = new Date('2026-12-16T12:00:00.000Z');

assert.equal(isApprovedUserAccessActive(false, null, now), false, 'pending lifetime account is denied');
assert.equal(isApprovedUserAccessActive(0, null, now), false, 'SQLite false value is denied');
assert.equal(isApprovedUserAccessActive(true, null, now), true, 'approved lifetime account is allowed');
assert.equal(isApprovedUserAccessActive(1, future, now), true, 'approved account with active expiry is allowed');
assert.equal(isApprovedUserAccessActive(true, past, now), false, 'approved account with expired access is denied');
assert.equal(isApprovedUserAccessActive(false, future, now), false, 'expiry does not bypass pending status');

console.log('user-approval tests passed');
