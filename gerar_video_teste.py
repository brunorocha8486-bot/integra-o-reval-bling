import glob
import os
import shutil
import subprocess

# Cole aqui os 20 a 30 códigos (SKUs) que você quer gerar
SKUS = ["130656", "130673", "131584", "130497", "115099", "117231", "132849", "132854", "130291", "109031", "114663", "118090",
    "133172",
    # "132855",
]

PASTA_FOTOS = "fotos"
PASTA_SAIDA = "videos_lote"
ARQUIVO_ZIP = "lote_videos_shopee.zip"

DURACAO_ALVO = 12.0  # segundos cravados por vídeo
TRANSICAO = 0.4      # fusão suave entre fotos
FPS = 30
LARGURA, ALTURA = 1080, 1920

os.makedirs(PASTA_SAIDA, exist_ok=True)


def gerar_video_sku(sku: str) -> bool:
    fotos = sorted(glob.glob(os.path.join(PASTA_FOTOS, f"{sku}_*.*")))
    fotos = [
        f for f in fotos
        if os.path.splitext(f)[1].lower() in {".jpg", ".jpeg", ".png", ".webp"}
    ]

    if not fotos:
        print(f"[AVISO] Sem fotos para o SKU {sku} em '{PASTA_FOTOS}/'.")
        return False

    saida_mp4 = os.path.join(PASTA_SAIDA, f"video_{sku}.mp4")
    n = len(fotos)

    # Calcula o tempo de cada foto para o total ficar em ~12s
    if n == 1:
        dur_foto = DURACAO_ALVO
    else:
        dur_foto = max(1.5, (DURACAO_ALVO + TRANSICAO * (n - 1)) / n)

    cmd = ["ffmpeg", "-y"]
    for f in fotos:
        cmd += ["-loop", "1", "-t", f"{dur_foto:.3f}", "-i", f]

    filtros = []
    frames_foto = max(1, int(round(dur_foto * FPS)))

    for i in range(n):
        filtros.append(
            f"[{i}:v]scale={LARGURA}:{ALTURA}:force_original_aspect_ratio=decrease,"
            f"pad={LARGURA}:{ALTURA}:(ow-iw)/2:(oh-ih)/2:white,"
            f"setsar=1,fps={FPS},"
            f"zoompan=z='min(zoom+0.0015,1.08)':d={frames_foto}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={LARGURA}x{ALTURA}:fps={FPS},"
            f"trim=duration={dur_foto:.3f},setpts=PTS-STARTPTS,format=yuv420p[v{i}]"
        )

    if n == 1:
        mapa_final = "[v0]"
        filtro_tempo = f"[v0]trim=duration={DURACAO_ALVO},setpts=PTS-STARTPTS[vout]"
        filtros.append(filtro_tempo)
        mapa_final = "[vout]"
    else:
        atual = "[v0]"
        tempo_acumulado = 0.0
        for i in range(1, n):
            offset = max(0.0, (dur_foto - TRANSICAO) * i)
            proximo = f"[xf{i}]"
            filtros.append(
                f"{atual}[v{i}]xfade=transition=fade:duration={TRANSICAO}:offset={offset:.3f}{proximo}"
            )
            atual = proximo
            tempo_acumulado = offset + dur_foto

        # Garante corte exato em 12s
        filtros.append(
            f"{atual}trim=duration={DURACAO_ALVO},setpts=PTS-STARTPTS[vout]"
        )
        mapa_final = "[vout]"

    cmd += [
        "-filter_complex", ";".join(filtros),
        "-map", mapa_final,
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        saida_mp4,
    ]

    print(f"[GERANDO] SKU {sku} ({n} foto(s)) -> {saida_mp4}")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[ERRO] SKU {sku}: {res.stderr[-800:]}")
        return False

    tamanho_mb = os.path.getsize(saida_mp4) / (1024 * 1024)
    print(f"[OK] SKU {sku} gerado ({tamanho_mb:.2f} MB).")
    return True


def main():
    skus_limpos = [s.strip() for s in SKUS if s and s.strip()]
    if not skus_limpos:
        print("Lista SKUS vazia.")
        raise SystemExit(1)

    ok = 0
    falhas = []
    for sku in skus_limpos:
        if gerar_video_sku(sku):
            ok += 1
        else:
            falhas.append(sku)

    if ok == 0:
        print("Nenhum vídeo foi gerado.")
        raise SystemExit(1)

    base_zip = ARQUIVO_ZIP.replace(".zip", "")
    shutil.make_archive(base_zip, "zip", PASTA_SAIDA)
    print(f"\nConcluído: {ok}/{len(skus_limpos)} vídeos gerados em '{ARQUIVO_ZIP}'.")
    if falhas:
        print("SKUs sem vídeo:", ", ".join(falhas))


if __name__ == "__main__":
    main()
