import { FastifyBaseLogger } from 'fastify';
import prisma from '../config/prisma-client';
import { isFirebaseConfigured, sendFirebaseDataMessage } from '../services/firebase-messaging';

export function buildCdnUpdateMessage(token: string) {
  return { token, data: { action: 'CDN_UPDATE' } };
}

/** Notifica os APKs registrados para que recarreguem as CDNs do painel. */
export async function notifyCdnUpdate(userId: string, logger: FastifyBaseLogger): Promise<void> {
  try {
    if (!isFirebaseConfigured()) {
      logger.warn('CDN alterada, mas o Firebase Messaging não está configurado para sincronização imediata.');
      return;
    }

    const devices = await prisma.deviceFcmToken.findMany({
      where: { user_id: userId },
      select: { token: true },
    });
    if (devices.length === 0) return;

    const deliveries = await Promise.all(
      devices.map(async ({ token }) => {
        try {
          await sendFirebaseDataMessage(buildCdnUpdateMessage(token));
          return true;
        } catch {
          return false;
        }
      })
    );
    const failed = deliveries.filter((delivered) => !delivered).length;
    if (failed > 0) {
      logger.warn(
        { failed, total: devices.length },
        'Não foi possível sincronizar CDN com todos os dispositivos registrados.'
      );
    }
  } catch {
    // A falha de push não deve desfazer uma CDN já salva no painel.
    logger.warn('Falha ao iniciar a sincronização de CDN com os dispositivos.');
  }
}
