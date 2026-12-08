# Configuração de SSH_XHTTP

O modo **SSH_XHTTP** usa o runtime XHTTP integrado à APK base. Diferentemente de `SSH_PROXY`, ele abre um fluxo HTTP persistente para o tráfego do servidor e envia o tráfego do cliente em requisições sequenciais. Por isso, o perfil precisa fornecer os valores de endpoint, roteamento HTTP e caminho explicitamente.

| Campo no painel | Valor enviado ao runtime | Finalidade |
|---|---|---|
| **Servidor** | Endpoint XHTTP | Endereço IP ou host que recebe a conexão TCP. |
| **Porta** | Porta do listener XHTTP | Normalmente `443` quando TLS está ativo. |
| **SNI** | SNI TLS | Nome usado no handshake TLS; pode ficar vazio em conexões sem TLS. |
| **XHTTP Host** | Cabeçalho HTTP `Host` | Roteamento em CDN ou proxy reverso. |
| **XHTTP Path** | Caminho base de sessão | Caminho como `/ssh`, `/path` ou `/`, conforme configurado no servidor XHTTP. |
| **Versão TLS** | TLS do runtime | `TLSv1.3`, `TLSv1.2`, `TLSv1.1` ativam TLS; `NONE` usa HTTP sem TLS apenas para servidores que o suportam. |
| **Usuário / Senha** | Autenticação SSH | Credenciais para o SSH transportado dentro da sessão XHTTP. |
| **DNS 1 / DNS 2** | Resolução dentro da VPN | Resolvedores usados pelo serviço VPN do runtime. |

O painel mantém compatibilidade com a resposta de configuração existente: o **XHTTP Host** é transportado no campo `proxy.host`, enquanto o **XHTTP Path** é transportado em `config_payload.payload`. Essa escolha evita quebrar perfis e clientes existentes, mas a interface agora os apresenta com nomes específicos do XHTTP.

> O servidor deve aceitar uma requisição `GET` de longa duração no caminho da sessão e requisições `POST` sequenciais para o uplink. Um proxy HTTP comum não implementa esse protocolo sozinho.

## Composição dos paths XHTTP

O runtime aceita um caminho base `/ssh`, `/path` ou `/`. Ele acrescenta o ID da sessão ao caminho do `GET` e acrescenta também o número sequencial aos `POST` do uplink. Por exemplo, com `/ssh`, as rotas ficam `/ssh/{sessionId}` e `/ssh/{sessionId}/{sequence}`; com `/`, ficam `/{sessionId}` e `/{sessionId}/{sequence}`.

O ID da sessão é transportado na própria URL. A implementação não depende de um cabeçalho `X-Session-ID` adicional.

## Regenerar a base XHTTP

A base já integrada é `scripts/base_xhttp.apk`. Para repetir a integração a partir de uma APK de referência decompilada, use os scripts de forma estática:

```bash
python3 scripts/integrate_xhttp_base.py \
  --reference /caminho/para/referencia_decodificada \
  --base /caminho/para/base_decodificada
```

Em seguida, reconstrua a base com Apktool `v3.0.3`, assine o artefato e substitua `scripts/base_xhttp.apk`. A rotina de integração normaliza automaticamente os campos numéricos do `apktool.yml` gerado por versões antigas do Apktool, permitindo que a reconstrução seja repetida sem edição manual. O instalador `ssh-plus` instala a mesma versão compatível do Apktool antes de o painel gerar novas APKs.

## Estabilidade e isolamento do runtime

Os componentes `XHttpSshService`, `TunnelVpnService` e `MainReceiver` executam no processo dedicado `:xhttp`. Assim, uma falha do runtime, de TLS ou de um binário auxiliar não encerra o processo principal da interface do aplicativo. O launcher confirma a escrita das preferências antes de iniciar esse processo e captura falhas de início do serviço para registrá-las no log do túnel, em vez de propagar uma exceção não tratada à aplicação.

Os recursos do runtime são copiados com o prefixo `xhttp_`; portanto, as mensagens de estado, o canal de notificação e os ícones não reutilizam IDs genéricos da APK anfitriã. A integração também mantém apenas `libconscrypt_jni.so`, que é a biblioteca nativa efetivamente consumida pelo runtime incorporado, e remove a cópia anterior de `libsystem.so`, sem referência no grafo de classes XHTTP.

Após atualizar `scripts/base_xhttp.apk`, execute a validação estática abaixo. Ela verifica o formulário, o despachante `SSH_XHTTP`, os recursos, o processo isolado e a composição da APK.

```bash
python3 scripts/verify_xhttp_integration.py
```

## SSH_XHTTP e Xray XHTTP (SplitHTTP) são modos distintos

O modo `SSH_XHTTP` do Azpro transporta uma sessão SSH por HTTP. O runtime integrado usa um `GET` persistente para o downlink e requisições `POST` sequenciais para o uplink. O ID na URL correlaciona as duas direções.

O modo `V2RAY` usa o núcleo Xray incorporado. Ele aceita `network: "xhttp"` em `streamSettings` para perfis VLESS ou VMess. A base `scripts/base_xhttp.apk` já contém o núcleo Go com `xray-core/transport/internet/splithttp` e o modelo Android `XhttpSettingsBean`; por isso, não é necessário substituir a biblioteca nativa pela cópia do APK Ragnarok.

No formulário `V2RAY`, informe a configuração JSON do Xray. No outbound, defina `streamSettings.network` como `xhttp` e configure `xhttpSettings` conforme o servidor:

```json
{
  "protocol": "vless",
  "settings": {
    "vnext": [{
      "address": "servidor.example",
      "port": 443,
      "users": [{ "id": "UUID-DO-USUARIO", "encryption": "none" }]
    }]
  },
  "streamSettings": {
    "network": "xhttp",
    "security": "tls",
    "tlsSettings": { "serverName": "cdn.example.com" },
    "xhttpSettings": {
      "host": "cdn.example.com",
      "path": "/xhttp",
      "mode": "auto"
    }
  }
}
```

O Ragnarok também contém uma implementação SSH_XHTTP própria, com enquadramento do downlink e retomada de sessão sobre HTTP/2. Essa camada não é a mesma implementação do runtime SSH_XHTTP do Azpro. O APK fornecido não inclui o código-fonte nem a especificação do servidor dessa variante; portanto, a cópia direta do bytecode não garante compatibilidade com o backend Ragnarok.
