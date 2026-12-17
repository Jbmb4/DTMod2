import { z } from 'zod';
import BCrypt from '../../utils/bcrypt';
import prisma from '../../config/prisma-client';
import SafeCallback from '../../utils/safe-callback';
import AdminAuthentication from '../../middlewares/admin-auth';
import csrfProtection from '../../middlewares/csrf-protection';
import { FastifyReply, FastifyRequest, RouteOptions } from 'fastify';
import { accessExpirationInputSchema, calculateAccessExpiration } from '../../utils/access-expiration';
import { getUserAccessExpiration, setUserAccessExpiration } from '../../utils/user-access';
import { isPendingUserApproval, PENDING_APPROVAL_EXPIRATION } from '../../utils/user-approval';

const paramsSchema = z.object({
  id: z.string(),
});

const updateUserSchema = z
  .object({
    password: z.string().min(6).max(20).optional(),
    email: z.string().email().optional(),
    is_admin: z.boolean().optional(),
    is_approved: z.boolean().optional(),
    username: z.string().min(6).max(20).optional(),
  })
  .merge(accessExpirationInputSchema);

export default {
  url: '/users/:id',
  method: 'PUT',
  onRequest: [AdminAuthentication.user, csrfProtection],
  handler: async (req: FastifyRequest, reply: FastifyReply) => {
    const { id: userId } = paramsSchema.parse(req.params);
    const data = updateUserSchema.parse(req.body);
    const normalizedEmail = data.email?.trim().toLowerCase();

    const user = await SafeCallback(() => prisma.user.findUnique({ where: { id: userId } }));

    if (!user) {
      reply.status(404);
      reply.header('csrf-token', req.csrfProtection.generateCsrf());
      throw new Error('Usuario nao encontrado');
    }

    if (data.is_approved === false && req.user.id === userId) {
      reply.status(403);
      reply.header('csrf-token', req.csrfProtection.generateCsrf());
      throw new Error('Você não pode remover sua própria permissão de acesso.');
    }

    // Se tentar mudar username, verificar se ja existe
    if (data.username && data.username.toLowerCase() !== user.username) {
      const newUsername = data.username.toLowerCase();
      const exists = await SafeCallback(() =>
        prisma.user.findFirst({
          where: { username: newUsername },
        })
      );
      if (exists) {
        reply.status(409);
        reply.header('csrf-token', req.csrfProtection.generateCsrf());
        throw new Error('Nome de usuario ja esta sendo utilizado');
      }
    }

    // Se tentar mudar email, verificar se ja existe
    if (normalizedEmail && normalizedEmail !== user.email) {
      const exists = await SafeCallback(() =>
        prisma.user.findFirst({
          where: { email: normalizedEmail },
        })
      );
      if (exists) {
        reply.status(409);
        reply.header('csrf-token', req.csrfProtection.generateCsrf());
        throw new Error('Ja existe uma conta com esse e-mail');
      }
    }

    const updateData: any = {};
    if (data.password) updateData.password = BCrypt.hash(data.password);
    if (normalizedEmail) updateData.email = normalizedEmail;
    if (data.username) updateData.username = data.username.toLowerCase();
    if (data.is_admin !== undefined) updateData.is_admin = data.is_admin;
    const pendingApproval = isPendingUserApproval(user.access_expires_at);
    const approvingPendingUser = data.is_approved === true && pendingApproval;
    const denyingAccess = data.is_approved === false;
    const access_expires_at =
      data.access_type !== undefined
        ? calculateAccessExpiration(data)
        : approvingPendingUser
        ? calculateAccessExpiration({ access_type: 'duration', access_duration: 31, access_unit: 'days' })
        : denyingAccess
        ? PENDING_APPROVAL_EXPIRATION
        : await getUserAccessExpiration(userId);

    if (data.access_type !== undefined || approvingPendingUser || denyingAccess) {
      await setUserAccessExpiration(userId, access_expires_at);
    }

    const updated = Object.keys(updateData).length
      ? await SafeCallback(() =>
          prisma.user.update({
            where: { id: userId },
            data: updateData,
            select: {
              id: true,
              username: true,
              email: true,
              is_admin: true,
            },
          })
        )
      : user;

    if (!updated) {
      throw new Error('Nao foi possivel atualizar o usuario');
    }

    reply.send({
      status: 200,
      message: 'Usuario atualizado com sucesso',
      user: {
        ...updated,
        access_expires_at,
        is_approved: !isPendingUserApproval(access_expires_at),
      },
    });
  },
} as RouteOptions;
