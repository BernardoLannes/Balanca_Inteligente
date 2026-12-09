<p align="center">
  <img src="app/static/icon.png" alt="Balança Inteligente" width="120" style="border-radius: 24px;" />
</p>

<h1 align="center">Balança Inteligente (OKOK / Chipsea BLE → CasaOS)</h1>

<p align="center">
  Monitoramento 100% local e open-source para balanças Bluetooth Low Energy compatíveis com o app <strong>OKOK International</strong> (<code>com.chipsea.btcontrol.en</code> / chipset Chipsea <code>Yoda1</code>), com dashboard PWA, auto-identificação probabilística, modo Pet por tara automática, normalização de peso e integração opcional com Home Assistant.
</p>

---

## Principais Recursos

- **100% Local & Sem Nuvem:** escuta passivamente os pacotes *BLE Advertising* via BlueZ/D-Bus diretamente no servidor Linux/CasaOS — sem app proprietário e sem pareamento.
- **Auto-ID Probabilístico Adaptativo (Bayesiano / Gaussiano):** cada perfil aprende sua média móvel ponderada ($\mu$) e desvio padrão ($\sigma$) a partir das últimas 25 pesagens, acompanhando naturalmente ganho ou perda de peso sem depender de faixas rígidas.
- **Modo Pet (Tara Automática):** suba na balança sozinho (1º som), pegue seu pet no colo e suba novamente dentro da janela configurada — se o salto de peso for $\ge 2\,\text{kg}$, o servidor calcula automaticamente `peso_pet = peso_bruto - peso_humano`, atribui ao perfil do pet e confirma com um **2º som diferente**.
- **IMC (Humanos) & ECC / BCS 1–9 (Pets):**
  - Para pessoas: cálculo de IMC (OMS), faixa de IMC ideal (`18.5–24.9`) em kg, meta dinâmica (`-` perder / `+` ganhar) e **previsão de data (ETA)** baseada no ritmo semanal normalizado.
  - Para pets: **Escore de Condição Corporal (ECC / BCS 1–9, padrão WSAVA/AAHA)** baseado no desvio percentual do peso ideal veterinário + **alerta automático de saúde** caso o peso varie $\ge \pm 5\%$ em 30 dias.
- **Normalização & Filtros de Horário:**
  - Classificação automática por período do dia (**☀️ Manhã** `05h–12h`, **🌤️ Tarde** `12h–18h`, **🌙 Noite** `18h–05h`).
  - Curva de **Tendência EWMA** (suavização ponderada por dias) + **Normalização por horário (base Manhã)** + gráfico comparativo **Manhã vs Noite**.
  - Faixa de IMC/ECC ideal sombreada e linha tracejada da meta desenhadas diretamente no gráfico.
- **Aviso Sonoro no Servidor (PulseAudio):** emite um acorde suave ao coletar o peso (e um segundo acorde distinto para pesagens de pet), elevando temporariamente o volume e restaurando o volume anterior logo em seguida.
- **Limpeza Automática de "Sem Perfil":** pesagens não atribuídas ficam isoladas na aba *Sem perfil* (sem poluir o dashboard *Todos*) e são apagadas automaticamente após 3 horas (configurável).
- **Backup Automático Diário + Restauração em 1 Clique:** snapshots online seguros via SQLite Backup API (mantém os últimos 7 dias) com download e restauração direto pela interface.
- **PWA Instalável no Celular:** inclui Service Worker (`sw.js`), `manifest.json` e ícones para instalar na tela inicial (Android/iOS).
- **Autenticação Segura Opcional:** tela de login com hash `scrypt`, cookie de sessão `HttpOnly` assinado via HMAC-SHA256 (90 dias) e *rate limiting* contra força bruta — ideal para acesso remoto HTTPS via **Tailscale Funnel**.
- **Integração com Home Assistant:** suporte a Webhook JSON e atualização direta de entidades via API REST (`sensor.balanca_peso` e `sensor.balanca_peso_<perfil>`).

---

## Engenharia Reversa do Protocolo BLE (Chipsea / `Yoda1`)

Balanças baseadas no chipset **Chipsea** vendidas com o app *OKOK International* (`Yoda1`) operam em modo **BLE Broadcast-Only** (`ADV_NONCONN_IND`, sem conexão GATT). Ao subir na balança, ela transmite **15 bytes** em *Manufacturer Specific Data*:

```text
[C0] [SEQ]  [PESO_HI PESO_LO]  [IMP_HI IMP_LO]  [00 00]  [FLAGS]  [00 00 00 00 00 00]
```

| Posição | Tamanho | Campo | Descrição |
|---|---|---|---|
| `0` | 1 byte | Header | `0xC0` (assinatura do protocolo Chipsea/OKOK) |
| `1` | 1 byte | Sequência | Contador circular (`0x01`–`0xFF`); aparece como byte alto do Company ID (`0xXXC0`) no BlueZ |
| `2..3` | 2 bytes | Peso | `uint16` big-endian $\div 100$ (em **kg**, resolução `0.01 kg`) |
| `4..5` | 2 bytes | Impedância | `uint16` big-endian (em modelos sem circuito BIA real, vem fixo em `0x1388` = `5000`) |
| `6..7` | 2 bytes | Reservado | `0x0000` |
| `8` | 1 byte | Flags | `0x24` = medindo/vazia \| `0x25` = **estabilizado** (`bit 0 = 1` estável, `bit 2 = 1` kg) |
| `9..14` | 6 bytes | Reservado | `0x00` (em modelos simples, a temperatura fica apenas no display LCD) |

> **Nota sobre BlueZ no Linux:** como o contador `SEQ` muda dentro dos 2 primeiros bytes do *Manufacturer Data* (`0x01C0`, `0x02C0`, ...), o BlueZ acumula chaves antigas no cache do dispositivo. O módulo [`app/protocol.py`](app/protocol.py) faz o *diff* exato entre snapshots do dicionário para processar somente pacotes novos/modificados.

### Inspecionar sua própria balança (Sniffer incluso)

Se quiser capturar pacotes brutos de uma balança diferente antes de configurar:

```bash
docker compose run --rm balanca-inteligente python3 scanner.py --duration 30
```

---

## Instalação com Docker / CasaOS

### Pré-requisitos
- Host Linux (Ubuntu/Debian/CasaOS) com Bluetooth ativo (`bluetoothctl power on`) e Docker Compose.
- *(Opcional)* PulseAudio no host para avisos sonoros.

### Passo a passo

1. Clone o repositório e crie seu `.env`:
   ```bash
   git clone https://github.com/BernardoLannes/Balanca_Inteligente.git
   cd Balanca_Inteligente
   cp .env.example .env
   ```

2. Edite o `.env` conforme seu servidor (especialmente `PULSE_COOKIE_PATH` se quiser o som no host, e opcionalmente `SCALE_MAC` caso queira travar no MAC da sua balança — deixando vazio, ele escuta qualquer balança Chipsea `0xC0`):
   ```env
   TZ=America/Sao_Paulo
   PORT=8090
   SCALE_MAC=
   PULSE_UID=1000
   PULSE_GID=1000
   PULSE_RUN_DIR=/run/user/1000/pulse
   PULSE_COOKIE_PATH=/home/seu_usuario/.config/pulse/cookie
   ```

3. Suba o container:
   ```bash
   docker compose up -d --build
   ```

4. Acesse no navegador:
   ```text
   http://<IP_DO_SEU_SERVIDOR>:8090
   ```

> **Permissões no Ubuntu/AppArmor:** o `docker-compose.yml` usa `network_mode: host`, `security_opt: [apparmor:unconfined]` e monta `/var/run/dbus:/var/run/dbus` para permitir que o `bleak` acesse o daemon BlueZ do host.

---

## Instalar como App no Celular (PWA)

- **iOS (Safari):** abra `http://<IP_DO_SERVIDOR>:8090` → **Compartilhar** → **Adicionar à Tela de Início**.
- **Android (Chrome):** abra no Chrome → menu **`⋮`** → **Adicionar à tela inicial**. Para instalação WebAPK em tela cheia sem barra de endereço, exponha o serviço via HTTPS (por exemplo, `tailscale serve --bg 8090`) e clique no botão **📱 Instalar App** que aparece no topo do painel.

---

## API REST

| Método | Endpoint | Descrição |
|---|---|---|
| `GET` | `/api/status` | Status do scanner BLE, último pacote, pacotes recentes e alertas de pets |
| `GET` | `/api/stream` | Server-Sent Events (SSE) em tempo real (`packet`, `saved`, `purged`) |
| `GET` | `/api/analytics` | Pesagens enriquecidas com tendência EWMA, normalização de horário, ETA da meta, comparativo Manhã/Noite e alertas |
| `GET` / `POST` | `/api/measurements` | Lista ou cria pesagem manual |
| `PATCH` / `DELETE` | `/api/measurements/{id}` | Reatribui perfil, edita nota ou exclui pesagem |
| `POST` | `/api/measurements/{id}/undo-tare` | Desfaz tara de pet e restaura peso bruto |
| `GET` | `/api/measurements/export.csv` / `.json` | Exportação completa (respeita filtros de perfil e período) |
| `GET` / `POST` / `PUT` / `DELETE` | `/api/profiles` | CRUD de perfis (`human` e `pet`) |
| `GET` / `PUT` | `/api/settings` | Configurações de BLE, tara pet, limpeza automática, som e Home Assistant |
| `POST` | `/api/settings/test-sound` | Testa o chime sonoro (`?kind=human` ou `?kind=pet`) |
| `POST` | `/api/settings/test-ha` | Testa integração com Home Assistant |
| `GET` / `POST` / `DELETE` | `/api/backups` | Lista, cria, baixa ou apaga backups SQLite |
| `POST` | `/api/backups/{filename}/restore` | Restaura backup (cria snapshot `pre_restore_*` antes) |

---

## Testes Automatizados

```bash
docker run --rm -v "$PWD/tests:/app/tests" balanca-inteligente:latest \
  python3 -m unittest discover -s tests -v
```

Os testes cobrem:
- Decodificação de pacotes reais `0xC0` da `Yoda1`
- *Diff* de chaves acumuladas no cache do BlueZ
- Deduplicador com liberação imediata para salto de tara pet
- Auto-ID probabilístico adaptativo com *drift* gradual de peso e rejeição de outliers
- Detecção e desfazer tara de pet + cálculo de ECC / BCS 1–9 + alerta de saúde `±5%`
- Filtros de período do dia, tendência EWMA, offset Manhã/Noite e ETA da meta
- Expiração automática de pesagens sem perfil após 3h + filtro `assigned_only`
- Síntese de áudio WAV e backup/restauração online SQLite

---

## Estrutura do Projeto

```text
.
├── app/
│   ├── database.py       # SQLite, auto-ID Bayesiano, tara pet, normalização, backups
│   ├── main.py           # API FastAPI, listener BLE contínuo, SSE, HA, rotinas em background
│   ├── protocol.py       # Decodificador Chipsea 0xC0, tracker BlueZ e deduplicador
│   ├── sound.py          # Sintetizador WAV harmônico e reprodução via PulseAudio
│   └── static/
│       ├── index.html    # Dashboard web responsivo (Chart.js + SSE)
│       ├── manifest.json # Manifesto PWA
│       ├── sw.js         # Service Worker PWA
│       ├── icon.png      # Ícone do app (512×512)
│       └── favicon.png   # Favicon arredondado (64×64)
├── tests/
│   └── test_protocol.py  # Suíte de testes unitários
├── scanner.py            # Sniffer/inspetor BLE CLI para engenharia reversa
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

---

## Licença

MIT
