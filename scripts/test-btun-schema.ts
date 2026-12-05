import assert from 'node:assert/strict';
import { AppConfigSchema } from '../src/routes/DTunnel/AppConfig/zod-schema';

const syntheticBtunConfig = {
  name: 'BTUN synthetic profile',
  description: 'Synthetic schema test only',
  mode: 'SSH_BTUN',
  sorter: 1,
  status: 'ACTIVE',
  auth: { username: 'test-user', password: 'synthetic-only' },
  category: { name: 'BTUN test', color: '#000000', sorter: 1 },
  config_payload: { payload: '', sni: '' },
  dns_server: { dns1: '192.0.2.1', dns2: '192.0.2.2' },
  udp_ports: [7300],
  icon: '',
  server: { host: 'btun.example.invalid', port: 8080 },
  tls_version: 'NONE',
  url_check_user: '',
};

const parsed = AppConfigSchema.safeParse(syntheticBtunConfig);
assert.equal(parsed.success, true, 'SSH_BTUN should be accepted by AppConfigSchema');
if (parsed.success) {
  assert.equal(parsed.data.mode, 'SSH_BTUN');
  assert.equal(parsed.data.server?.port, 8080);
  assert.equal(parsed.data.tls_version, 'NONE');
  assert.deepEqual(parsed.data.udp_ports, [7300]);
}

const unsupportedMode = AppConfigSchema.safeParse({
  ...syntheticBtunConfig,
  mode: 'SSH_NOT_A_REAL_MODE',
});
assert.equal(unsupportedMode.success, false, 'unknown modes must remain rejected');

console.log('SSH_BTUN schema tests passed (synthetic data only).');
