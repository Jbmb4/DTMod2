# SLOW DNS (DNSTT) no DTMod2

## Situação da integração

A base APK usada pelo projeto já contém o cliente DNSTT (`libdnstt.so`) e reconhece o modo `SSH_DNSTT`. O Rag fornece o serviço DNSTT para o VPS; portanto, o componente do servidor não deve ser copiado para o APK Android. O painel salva os campos do perfil e a APK base executa o cliente.

## Configuração do servidor Rag

No VPS que você administra, configure o modo **SLOW DNS (DNSTT)** pelo menu do Rag. A configuração documentada usa UDP `53`, domínio delegado apontando para o VPS e encaminhamento para SSH em `127.0.0.1:22`. Garanta que a delegação DNS esteja correta e que UDP/53 esteja liberado no firewall do VPS e do provedor. O serviço deve estar ativo e a chave pública deve ser obtida do `server.pub` gerado para essa instalação.

## Perfil `SSH_DNSTT` no painel

Preencha os campos assim:

| Campo no painel | Valor esperado |
|---|---|
| `KEY` | Conteúdo completo de `server.pub` |
| `IP do servidor DNS / resolvedor` | IP público da VPS (recomendado para o primeiro teste) ou um resolvedor que alcance o domínio delegado |
| `Domínio delegado DNSTT` | Somente o domínio NS delegado para a VPS, por exemplo `ns.exemplo.com`; não coloque o IP aqui nem inclua `https://` |
| Servidor / porta SSH do perfil (internos no modo DNSTT) | `127.0.0.1:2222` — listener local aberto pelo cliente DNSTT da APK |
| Usuário / senha SSH | Credenciais válidas no SSH encaminhado pelo DNSTT |

Há duas portas distintas: o perfil do cliente AZPRO deve conectar ao listener DNSTT local em `127.0.0.1:2222`; no VPS, o serviço Rag recebe DNSTT em UDP/53 e encaminha para o SSH local do servidor, normalmente `127.0.0.1:22`. Não troque esses destinos. O modo `SSH_DNSTT` do painel grava automaticamente `127.0.0.1:2222` como servidor/porta SSH do perfil; perfis antigos devem ser abertos e salvos novamente após atualizar o painel e depois recarregados no aplicativo. Use o tipo DNSTT `UDP` e concorrência `4`, conforme o mapeamento documentado pelo Rag para a APK AZNET_PRO_Z7. Não confunda o campo de IP do resolvedor com o campo do domínio: o cliente envia o endpoint UDP e o domínio/key como argumentos separados.

## Diagnóstico básico

1. Confirme que o serviço `slowdns.service` está ativo e ouvindo em UDP/53 no VPS.
2. Confirme que o domínio está delegado para esse VPS e que a chave no perfil corresponde ao `server.pub` atual.
3. Teste primeiro com o IP público da VPS no campo **IP do servidor DNS / resolvedor** e o domínio delegado no campo **Domínio delegado DNSTT**.
4. Separe o diagnóstico do cliente e do servidor: o APK deve alcançar `127.0.0.1:2222` localmente; no VPS, Rag deve conseguir conectar ao SSH em `127.0.0.1:22`.
5. Se o túnel ainda falhar, reúna o log de conexão do aplicativo, os valores dos campos sem a chave privada e o estado/log do serviço no VPS. Nunca compartilhe `server.key`; compartilhe somente a chave pública se necessário.

Use o túnel apenas em servidores, redes e domínios que você administra ou para os quais tem autorização.
