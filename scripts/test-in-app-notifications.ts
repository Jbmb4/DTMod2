import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { consumeNextInAppNotification } from '../src/utils/consume-next-in-app-notification';

async function main() {
  const queue = [{ id: 21 }, { id: 22 }, { id: 23 }];
  const consume = (after: number) =>
    consumeNextInAppNotification(
      async () => queue.find((item) => item.id > after) ?? null,
      async (item) => {
        const index = queue.findIndex((queued) => queued.id === item.id);
        if (index < 0) return false;
        queue.splice(index, 1);
        return true;
      }
    );

  const first = await consume(0);
  assert.equal(first?.id, 21);
  assert.deepEqual(queue, [{ id: 22 }, { id: 23 }], 'one poll must consume exactly one message');

  const retryAfterLostCursor = await consume(0);
  assert.equal(retryAfterLostCursor?.id, 22, 'a consumed message must never be returned again');

  const second = await consume(22);
  assert.equal(second?.id, 23);
  assert.equal(await consume(23), null);
  assert.deepEqual(queue, [], 'the delivered queue must be empty');

  const root = process.cwd();
  const route = readFileSync(resolve(root, 'src/routes/Notifications/poll-in-app-notifications.ts'), 'utf8');
  assert.match(route, /prisma\.\$transaction/);
  assert.match(route, /tx\.inAppNotification\.deleteMany/);
  assert.match(route, /id: \{ lte: after \}/);
  assert.match(route, /id: \{ lte: cursor \}/);

  console.log('Fila in-app validada: entrega única, consumo incremental e descarte de mensagens antigas vistas.');
}

void main();
