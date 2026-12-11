import { z } from 'zod';
import GetCdn from './get-cdn';
import GetCategory from './get-category';
import GetAppConfig from './get-app-config';
import GetAppLayout from './get-app-layout';
import GetAppText from './get-app-text';
import { FastifyReply, FastifyRequest, RouteOptions } from 'fastify';
import { hasActiveUserAccess } from '../../utils/user-access';

const headerSchema = z.object({
  password: z.string().optional(),
  token: z.string().min(1),
  update: z.enum(['cdn', 'category', 'app_config', 'app_layout', 'app_text']),
  //'user-agent': z.literal('DTunnelMod ()'),
});

const handler = {
  cdn: GetCdn,
  category: GetCategory,
  app_text: GetAppText,
  app_config: GetAppConfig,
  app_layout: GetAppLayout,
};

function headerString(value: unknown): string | undefined {
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return value.find((item): item is string => typeof item === 'string');
  return undefined;
}

export function resolveUpdateRequestData(
  headers: Readonly<Record<string, unknown>>,
  query: Readonly<Record<string, unknown>>,
) {
  const authorization = headerString(headers.authorization);
  const bearerToken = authorization?.match(/^Bearer\s+(.+)$/i)?.[1]?.trim();
  return {
    password: headerString(headers.password),
    token: headerString(headers.token) || headerString(headers['dtunnel-token']) || bearerToken,
    update:
      headerString(headers.update) ||
      headerString(headers['dtunnel-update']) ||
      headerString(headers.version) ||
      headerString(query.update),
  };
}

export default {
  url: '/api/dtunnelmod/update',
  method: 'GET',
  handler: async (req: FastifyRequest, reply: FastifyReply) => {
    const query = req.query as Record<string, unknown>;
    const requestData = resolveUpdateRequestData(req.headers, query);
    const { success, data } = headerSchema.safeParse(requestData);
    if (!success) {
      return reply.status(400).send({ success: false, message: 'Cabeçalhos de atualização inválidos.' });
    }

    const user_id = data.token;
    if (!(await hasActiveUserAccess(user_id))) {
      return reply.status(403).send({ success: false, message: 'Acesso do usuário expirado.' });
    }

    const response = await handler[data.update](user_id);

    reply.send(response);
  },
} as RouteOptions;
