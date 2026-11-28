import prisma from '../../config/prisma-client';
import SafeCallback from '../../utils/safe-callback';

type CdnApiRecord = { id: string; name: string; url: string };

export function formatCdnResponse(cdns: CdnApiRecord[] | null | undefined) {
  return { data: cdns ?? [] };
}

export default async function GetCdn(user_id: string) {
  const cdn = await SafeCallback(() =>
    prisma.cdn.findMany({
      where: {
        user_id,
        status: 'ACTIVE',
      },
      select: {
        id: true,
        name: true,
        url: true,
      },
    })
  );

  // The APK's ConfigService.getCdns response is a protobuf message with a
  // repeated `data` field. Each entry contains id, name and url; returning a
  // bare string array makes the client decode an empty CDN list, so payload
  // markers such as [cdn], [cdn_rotate] and [cdn_random] cannot be resolved.
  return formatCdnResponse(cdn);
}
