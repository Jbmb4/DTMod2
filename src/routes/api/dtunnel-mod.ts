import { z } from 'zod';
import GetAppText from './get-app-text';
import AESCrypt from '../../utils/crypto';
import GetAppConfig from './get-app-config';
import GetAppLayout from './get-app-layout';
import { FastifyReply, FastifyRequest, RouteOptions } from 'fastify';
import { hasActiveUserAccess } from '../../utils/user-access';
import { resolveUpdateRequestData } from './update-api';

const requestSchema = z.object({
  password: z.string().optional(),
  token: z.string().min(1),
  update: z.enum(['app_config', 'app_layout', 'app_text']),
});

const handler = {
  app_text: GetAppText,
  app_config: GetAppConfig,
  app_layout: GetAppLayout,
};

export default {
  url: '/api/dtunnelmod',
  method: 'GET',
  handler: async (req: FastifyRequest, reply: FastifyReply) => {
    const password = 'DTunnelModSecret-API-9c69a0b72b442ccac3e6aaaa7630d12f2b351fe395e9fe667efa0907cde90da5';

    const requestData = resolveUpdateRequestData(
      req.headers as Readonly<Record<string, unknown>>,
      req.query as Readonly<Record<string, unknown>>
    );
    const parsed = requestSchema.safeParse(requestData);
    if (!parsed.success) {
      return reply.status(400).send({ success: false, message: 'Cabeçalhos de atualização inválidos.' });
    }

    const { token: user_id, update, password: suppliedPassword } = parsed.data;
    if (!(await hasActiveUserAccess(user_id))) {
      return reply.status(403).send({ success: false, message: 'Acesso do usuário expirado.' });
    }

    const response = await handler[update](user_id);

    if (suppliedPassword == password) {
      if (['app_config', 'app_layout'].includes(update)) {
        return reply.send(response.map((data: any) => JSON.parse(data)));
      }
      return reply.send(response);
    }

    reply.send(AESCrypt.encrypt(password, JSON.stringify(response)));
  },
} as RouteOptions;
