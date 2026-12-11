import os from 'os';
import fs from 'fs';
import path from 'path';
import { execFile } from 'child_process';
import crypto from 'crypto';
import Authentication from '../../middlewares/authentication';
import { FastifyReply, FastifyRequest, RouteOptions } from 'fastify';
import prisma from '../../config/prisma-client';
import isPrismaMissingTable from '../../utils/is-prisma-missing-table';

const GENERATOR = path.resolve(process.cwd(), 'scripts', 'generate_apk.py');

type JobStatus = {
  status: 'queued' | 'running' | 'completed' | 'failed';
  download_url?: string;
  download_name?: string;
  error?: string;
  createdAt: number;
};

const jobs = new Map<string, JobStatus>();
const JOB_TTL = 60 * 60 * 1000;
const JOBS_DIR = path.resolve(os.tmpdir(), 'mb4core-apk-jobs');
const DEFAULT_APK_VERSION_NAME = '3.0.9';
const DEFAULT_APK_VERSION_CODE = '22';

function persistJob(jobId: string, job: JobStatus) {
  fs.mkdirSync(JOBS_DIR, { recursive: true });
  const target = path.join(JOBS_DIR, `${jobId}.json`);
  const temporary = `${target}.tmp`;
  fs.writeFileSync(temporary, JSON.stringify(job), 'utf8');
  fs.renameSync(temporary, target);
}

function loadPersistedJob(jobId: string): JobStatus | undefined {
  if (!/^[0-9a-f-]{36}$/i.test(jobId)) return undefined;
  try {
    return JSON.parse(fs.readFileSync(path.join(JOBS_DIR, `${jobId}.json`), 'utf8')) as JobStatus;
  } catch {
    return undefined;
  }
}

export function getJob(jobId: string): JobStatus | undefined {
  return jobs.get(jobId) || loadPersistedJob(jobId);
}

function safeFilenamePart(value: string | undefined, fallback: string): string {
  const normalized = (value || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-zA-Z0-9._-]+/g, '_')
    .replace(/^\.+|\.+$/g, '')
    .replace(/^[-_]+|[-_]+$/g, '')
    .slice(0, 80);
  return normalized || fallback;
}

function getPanelDomain(req: FastifyRequest): string {
  const configured = process.env.PANEL_DOMAIN?.trim();
  if (configured) return configured;
  return req.headers.host || '';
}

function cleanupJobs() {
  const cutoff = Date.now() - JOB_TTL;
  for (const [id, job] of jobs) {
    if (job.createdAt < cutoff) jobs.delete(id);
  }
}

export default {
  url: '/apk/generate',
  method: 'POST',
  onRequest: [Authentication.user],
  handler: async (req: FastifyRequest, reply: FastifyReply) => {
    cleanupJobs();
    const body = req.body as {
      name?: string;
      icon_url?: string;
      format?: string;
      package_name?: string;
      version_name?: string;
      version_code?: string;
    };
    const userId = req.user.id;
    const domain = getPanelDomain(req);
    if (!domain) return reply.status(500).send({ message: 'Domínio do painel não configurado' });

    const format = body.format === 'aab' ? 'aab' : 'apk';
    const versionName =
      (typeof body.version_name === 'string' ? body.version_name.trim() : '') || DEFAULT_APK_VERSION_NAME;
    const versionCode =
      (typeof body.version_code === 'string' ? body.version_code.trim() : '') || DEFAULT_APK_VERSION_CODE;
    const jobId = crypto.randomUUID();
    const registrationKey = crypto.randomBytes(32).toString('base64url');
    const registrationKeyHash = crypto.createHash('sha256').update(registrationKey, 'utf8').digest('hex');
    const outputName = `custom-${userId}-${jobId}.${format}`;
    const outputPath = path.join(os.tmpdir(), outputName);
    try {
      await prisma.deviceRegistrationKey.create({ data: { key_hash: registrationKeyHash, user_id: userId } });
    } catch (error) {
      if (isPrismaMissingTable(error)) {
        req.log.error(
          { err: error },
          'A tabela device_registration_keys ainda não está disponível após a inicialização do painel.'
        );
        return reply.status(503).send({
          success: false,
          code: 'DATABASE_SCHEMA_UNAVAILABLE',
          message:
            'O banco do painel ainda não disponibilizou uma tabela necessária. Reinicie o painel com a atualização aplicada e confira “pm2 logs DTunnel” se o problema continuar.',
        });
      }
      throw error;
    }
    const args = [GENERATOR, domain, userId, outputPath];
    if (body.name) args.push('--name', body.name);
    if (body.icon_url) args.push('--icon', body.icon_url);
    if (body.package_name) args.push('--package', body.package_name);
    args.push('--version-name', versionName);
    args.push('--version-code', versionCode);
    if (format === 'aab') args.push('--aab');

    jobs.set(jobId, { status: 'queued', createdAt: Date.now() });
    persistJob(jobId, jobs.get(jobId)!);
    const publicPath = path.resolve(process.cwd(), 'frontend', 'public', 'downloads');
    fs.mkdirSync(publicPath, { recursive: true });

    const job = jobs.get(jobId)!;
    job.status = 'running';
    persistJob(jobId, job);
    execFile(
      'python3',
      args,
      {
        cwd: process.cwd(),
        timeout: 15 * 60 * 1000,
        maxBuffer: 10 * 1024 * 1024,
        env: {
          ...process.env,
          PATH: `${process.env.PATH ?? ''}:/usr/local/bin`,
          DTUNNEL_FCM_REGISTRATION_KEY: registrationKey,
        },
      },
      (error, _stdout, stderr) => {
        try {
          if (error || !fs.existsSync(outputPath)) {
            void prisma.deviceRegistrationKey
              .deleteMany({ where: { key_hash: registrationKeyHash } })
              .catch((cleanupError) => {
                req.log.error({ err: cleanupError }, 'Unable to remove failed APK registration key');
              });
            job.status = 'failed';
            job.error = stderr?.trim() || error?.message || 'O gerador não produziu o APK.';
            persistJob(jobId, job);
            if (fs.existsSync(outputPath)) fs.rmSync(outputPath, { force: true });
            return;
          }
          const appName = safeFilenamePart(body.name, 'app');
          const safeVersionName = safeFilenamePart(versionName, DEFAULT_APK_VERSION_NAME);
          const friendlyName = `${appName}-${safeVersionName}.${format}`;
          const finalName = `${appName}-${safeVersionName}-${jobId}.${format}`;
          const finalPath = path.join(publicPath, finalName);
          fs.renameSync(outputPath, finalPath);
          job.status = 'completed';
          job.download_name = friendlyName;
          job.download_url = `/apk/generated/${finalName}`;
          persistJob(jobId, job);
          const cleanupTimer = setTimeout(() => fs.rmSync(finalPath, { force: true }), JOB_TTL);
          cleanupTimer.unref();
        } catch (finalizeError) {
          void prisma.deviceRegistrationKey
            .deleteMany({ where: { key_hash: registrationKeyHash } })
            .catch((cleanupError) => {
              req.log.error({ err: cleanupError }, 'Unable to remove failed APK registration key');
            });
          job.status = 'failed';
          job.error = finalizeError instanceof Error ? finalizeError.message : 'Falha ao finalizar o APK.';
          persistJob(jobId, job);
        }
      }
    );

    return reply.send({ success: true, status: 'queued', job_id: jobId, status_url: `/apk/generate/status/${jobId}` });
  },
} as RouteOptions;

export { jobs };
