import { z } from 'zod';
import BCrypt from '../../utils/bcrypt';
import prisma from '../../config/prisma-client';
import SafeCallback from '../../utils/safe-callback';
import AppTextDefault from '../DTunnel/AppText/defaults';
import csrfProtection from '../../middlewares/csrf-protection';
import { FastifyReply, FastifyRequest, RouteOptions } from 'fastify';
import { PENDING_APPROVAL_EXPIRATION } from '../../utils/user-approval';

const registerSchema = z.object({
  username: z.string().min(6).max(20),
  password: z.string().min(6).max(20),
  email: z.string().email(),
});

export default {
  url: '/register',
  method: 'POST',
  onRequest: [csrfProtection],
  handler: async (req: FastifyRequest, reply: FastifyReply) => {
    const { username, email, password } = registerSchema.parse(req.body);
    const normalizedEmail = email.trim().toLowerCase();

    const usernameAlreadyExists = await SafeCallback(() =>
      prisma.user.findFirst({
        where: {
          username: username.toLowerCase(),
        },
      })
    );

    if (usernameAlreadyExists) {
      reply.status(409);
      reply.header('csrf-token', req.csrfProtection.generateCsrf());
      throw new Error('Nome de usuário já está sendo utilizado');
    }

    const emailAlreadyExists = await SafeCallback(() =>
      prisma.user.findFirst({
        where: { email: normalizedEmail },
      })
    );

    if (emailAlreadyExists) {
      reply.status(409);
      reply.header('csrf-token', req.csrfProtection.generateCsrf());
      throw new Error('Ja existe uma conta com esse e-mail');
    }

    const passwordHash = BCrypt.hash(password);

    let user;
    try {
      user = await prisma.user.create({
        data: {
          email: normalizedEmail,
          username,
          password: passwordHash,
          access_expires_at: PENDING_APPROVAL_EXPIRATION,
        },
      });
    } catch (error) {
      req.log.error({ err: error }, 'Failed to create pending registration');
      reply.status(500);
      reply.header('csrf-token', req.csrfProtection.generateCsrf());
      throw new Error('Não foi possível criar usuário. Verifique os dados e tente novamente.');
    }

    if (!user) {
      throw new Error('Não foi possível criar usuário');
    }

    for await (const AppText of AppTextDefault) {
      await SafeCallback(() =>
        prisma.appText.create({
          data: {
            user_id: user.id,
            label: AppText.label,
            text: AppText.text,
          },
        })
      );
    }

    reply.status(201).send({
      message: 'Cadastro realizado. Sua conta aguarda a aprovação do administrador para acessar o painel.',
    });
  },
} as RouteOptions;
