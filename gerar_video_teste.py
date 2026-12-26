import glob
import os
import subprocess

# SKU que vamos testar
SKU = "133172"
PASTA_FOTOS = "fotos"
SAIDA_MP4 = f"video_{SKU}.mp4"

# Busca todas as fotos do SKU em ordem (ex: 133172_0.jpg, 133172_1.jpg...)
fotos = sorted(glob.glob(os.path.join(PASTA_FOTOS, f"{SKU}_*.*")))

if not fotos:
    print(f"Nenhuma foto encontrada para o SKU {SKU} na pasta '{PASTA_FOTOS}/'.")
    raise SystemExit(1)

print(f"Encontradas {len(fotos)} fotos para o SKU {SKU}:")
for f in fotos:
    print(" -", f)

# Configuração de tempo
DURACAO_POR_FOTO = 3.0   # segundos por foto
TRANSICAO = 0.5          # fusão suave entre fotos (segundos)
FPS = 30
LARGURA, ALTURA = 1080, 1920

# Monta o comando FFmpeg (vertical 9:16 + zoom suave + crossfade)
cmd = ["ffmpeg", "-y"]
for f in fotos:
    cmd += ["-loop", "1", "-t", str(DURACAO_POR_FOTO), "-i", f]

filtros = []
# Ajusta cada foto para 1080x1920 com fundo branco e aplica leve zoom
for i in range(len(fotos)):
    filtros.append(
        f"[{i}:v]scale={LARGURA}:{ALTURA}:force_original_aspect_ratio=decrease,"
        f"pad={LARGURA}:{ALTURA}:(ow-iw)/2:(oh-ih)/2:white,"
        f"zoompan=z='min(zoom+0.0012,1.08)':d={int(DURACAO_POR_FOTO * FPS)}:"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={LARGURA}x{ALTURA}:fps={FPS},"
        f"setsar=1,format=yuv420p[v{i}]"
    )

# Se houver mais de 1 foto, encadeia as transições (xfade)
if len(fotos) == 1:
    mapa_final = "[v0]"
else:
    atual = "[v0]"
    for i in range(1, len(fotos)):
        offset = i * (DURACAO_POR_FOTO - TRANSICAO)
        proximo = f"[xf{i}]"
        filtros.append(
            f"{atual}[v{i}]xfade=transition=fade:duration={TRANSICAO}:offset={offset:.2f}{proximo}"
        )
        atual = proximo
    mapa_final = atual

cmd += [
    "-filter_complex", ";".join(filtros),
    "-map", mapa_final,
    "-c:v", "libx264",
    "-pix_fmt", "yuv420p",
    "-movflags", "+faststart",
    SAIDA_MP4
]

print("Gerando vídeo com FFmpeg...")
resultado = subprocess.run(cmd, capture_output=True, text=True)

if resultado.returncode != 0:
    print("Erro ao gerar vídeo:")
    print(resultado.stderr[-1500:])
    raise SystemExit(1)

tamanho_mb = os.path.getsize(SAIDA_MP4) / (1024 * 1024)
print(f"Sucesso! Vídeo salvo em '{SAIDA_MP4}' ({tamanho_mb:.2f} MB).")
