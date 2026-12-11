import { FastifyBaseLogger } from 'fastify';
import prisma from '../config/prisma-client';
import { isFirebaseConfigured, sendFirebaseDataMessage } from '../services/firebase-messaging';

export function buildCdnUpdateMessage(token: string) {
  return { token, data: { action: 'CDN_UPDATE' } };
}

export function buildAppConfigUpdateMessage(token: string) {
  return { token, data: { action: 'APP_CONFIG_UPDATE' } };
}

async function notifyAppUpdate(
  userId: string,
  action: 'CDN_UPDATE' | 'APP_CONFIG_UPDATE',
  logger: FastifyBaseLogger,
  target: string
): Promise<void> {
  try {
    if (!isFirebaseConfigured()) {
      logger.warn(`${target} alterada, mas o Firebase Messaging não está configurado para sincronização imediata.`);
      return;
    }

    const devices = await prisma.deviceFcmToken.findMany({
      where: { user_id: userId },
      select: { token: true },
    });
    if (devices.length === 0) {
      logger.warn(
        { target, deviceCount: 0 },
        `Não há dispositivos registrados para sincronizar ${target}; a alteração foi salva, mas nenhum APK receberá o aviso imediato.`
      );
      return;
    }

    const deliveries = await Promise.all(
      devices.map(async ({ token }) => {
        try {
          const message = action === 'CDN_UPDATE' ? buildCdnUpdateMessage(token) : buildAppConfigUpdateMessage(token);
          await sendFirebaseDataMessage(message);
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
        `Não foi possível sincronizar ${target} com todos os dispositivos registrados.`
      );
    }
  } catch {
    // A falha de push não deve desfazer dados já salvos no painel.
    logger.warn(`Falha ao iniciar a sincronização de ${target} com os dispositivos.`);
  }
}

/** Notifica os APKs registrados para que recarreguem as CDNs do painel. */
export async function notifyCdnUpdate(userId: string, logger: FastifyBaseLogger): Promise<void> {
  await notifyAppUpdate(userId, 'CDN_UPDATE', logger, 'CDN');
}

/** Notifica os APKs registrados para que recarreguem as configurações do painel. */
export async function notifyAppConfigUpdate(userId: string, logger: FastifyBaseLogger): Promise<void> {
  await notifyAppUpdate(userId, 'APP_CONFIG_UPDATE', logger, 'configuração do aplicativo');
}
