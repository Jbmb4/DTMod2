import { strict as assert } from 'assert';
import { formatCdnResponse } from '../src/routes/api/get-cdn';
import { buildCdnUpdateMessage } from '../src/utils/notify-cdn-update';

const cdns = [
  { id: 'cdn-1', name: 'Front-1', url: 'front-1.example.test' },
  { id: 'cdn-2', name: 'Front-2', url: 'front-2.example.test' },
];

assert.deepEqual(formatCdnResponse(cdns), { data: cdns });
assert.deepEqual(formatCdnResponse(null), { data: [] });
assert.deepEqual(buildCdnUpdateMessage('device-token'), {
  token: 'device-token',
  data: { action: 'CDN_UPDATE' },
});

console.log('Contrato CDN da API e evento FCM validados.');
