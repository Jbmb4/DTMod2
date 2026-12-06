import { strict as assert } from 'assert';
import { formatCdnResponse } from '../src/routes/api/get-cdn';
import { resolveUpdateRequestData } from '../src/routes/api/update-api';
import { buildAppConfigUpdateMessage, buildCdnUpdateMessage } from '../src/utils/notify-cdn-update';

const cdns = [
  { id: 'cdn-1', name: 'Front-1', url: 'front-1.example.test' },
  { id: 'cdn-2', name: 'Front-2', url: 'front-2.example.test' },
];

assert.deepEqual(formatCdnResponse(cdns), { data: cdns });
assert.deepEqual(formatCdnResponse(null), { data: [] });
assert.deepEqual(
  resolveUpdateRequestData({ authorization: 'Bearer apk-user-id' }, { update: 'cdn' }),
  { password: undefined, token: 'apk-user-id', update: 'cdn' },
);
assert.deepEqual(
  resolveUpdateRequestData({ token: 'legacy-user-id', update: 'cdn' }, {}),
  { password: undefined, token: 'legacy-user-id', update: 'cdn' },
);
assert.deepEqual(buildCdnUpdateMessage('device-token'), {
  token: 'device-token',
  data: { action: 'CDN_UPDATE' },
});
assert.deepEqual(buildAppConfigUpdateMessage('device-token'), {
  token: 'device-token',
  data: { action: 'APP_CONFIG_UPDATE' },
});

console.log('Contrato CDN/configuração da API e ações FCM validados.');
