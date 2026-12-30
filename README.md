# MegaPredict

Acervo para investigar a filmagem da Mega da Virada de 2019 a 2025. Não há modelo treinado nem evidência de vantagem preditiva.

## O que foi coletado

O catálogo [sources.json](sources.json) identifica cada transmissão, o canal e um intervalo aproximado em segundos para localizar a extração. As janelas só valem para o link indicado. As prévias privadas foram montadas com miniaturas reais, sem interpolação, a duas imagens por segundo de reprodução. A amostragem original é de uma imagem a cada 2 a 10 segundos. Servem para localizar cenas. A importação rejeita as prévias para rastreamento.

| Ano | Concurso | Fonte da prévia | Vídeo adicional verificado |
| --- | --- | --- | --- |
| 2019 | 2220 | Jorgeshow | Pendente |
| 2020 | 2330 | Muito Além do JA | Pendente |
| 2021 | 2440 | g1 | Pendente |
| 2022 | 2550 | CAIXA | Pendente |
| 2023 | 2670 | CAIXA | Pendente |
| 2024 | 2810 | CAIXA | [Portal NE10](https://www.dailymotion.com/video/x9bmb5q), 84 s, 1080p, 23,976 fps |
| 2025 | 2955 | CAIXA, transmissão de 01/01/2026 | [Estado de Minas](https://www.dailymotion.com/video/x9wv9bq), 151 s, 1080p, 30 fps |

[clips.json](clips.json) registra os arquivos sem áudio dessas duas reportagens, sua origem, tamanho, taxa média e SHA-256. São trechos editados. Verificar cortes, enquadramento e sobreposições antes de anotar quadros. Separar os conjuntos por concurso para evitar que imagens do mesmo sorteio apareçam em treino e teste. Os vídeos têm seus respectivos titulares e não estão cobertos pela licença do código.

## Importar uma gravação

Use Python 3.11 ou superior e FFmpeg com ffprobe no PATH. Para fontes públicas compatíveis, o yt-dlp também usa Node.js atualizado. No macOS com Homebrew, instale as ferramentas com `brew install ffmpeg node`.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python ingest.py --year 2022 --input /caminho/gravacao.mp4
```

Com permissão para baixar, use `python ingest.py --year 2022 --fetch` para uma fonte do catálogo ou omita o ano para tentar todas. O provedor pode exigir autenticação. Nesse caso, use uma cópia local autorizada. Nenhum cookie ou segredo é necessário para importar arquivos locais.

A triagem exige ao menos 720 linhas e 23,97 fps. A faixa de vídeo é copiada sem recodificação para MP4, decodificada para detectar erros e gravada em `data/ano/concurso/sha256/` com metadados. O usuário deve conferir o concurso e a continuidade da cena em cada arquivo local. O status inicial é `needs_visual_review`.

## Armazenamento privado

O envio é opcional. Para usar o R2, configure `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ACCESS_KEY_ID` e `R2_SECRET_ACCESS_KEY` em ambiente protegido com acesso ao bucket correspondente. Acrescente `--upload` ao comando de importação. O destino é `megapredict/originals/ano/concurso/sha256/`. O programa verifica tamanho e metadados do objeto e recusa sobrescritas divergentes. Limite de 5 GB por arquivo para envio simples. O fluxo de testes usa vídeos sintéticos e simula o R2, sem acesso a credenciais ou vídeos privados.
