"""Import silent video for MegaPredict. Never publish raw media to GitHub."""
import argparse
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parent
SOURCES = {s["year"]: s for s in json.loads((ROOT / "sources.json").read_text())}


def inspect(path):
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(path)
    ]))
    video = next((s for s in info["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise ValueError("Nenhuma faixa de vídeo encontrada")
    fps = float(Fraction(video["avg_frame_rate"]))
    seconds = float(video.get("duration") or info["format"]["duration"])
    if fps < 23.97 or video["height"] < 720:
        raise ValueError("Resolução ou taxa baixa para rastreamento. Mínimo de triagem: 720p e 23,97 fps")
    if not seconds > 0:
        raise ValueError("Duração inválida")
    return dict(width=video["width"], height=video["height"], fps=fps,
                seconds=seconds, codec=video["codec_name"])


def fetch(row, temp):
    # Public video only. No browser profiles, tokens or session cookies.
    dst = Path(temp) / "source.mp4"
    subprocess.run([
        sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
        "--js-runtimes", "node", "--no-progress", "--retries", "1",
        "--match-filter", "channel_id = " + row["channel_id"],
        "-f", "bv[ext=mp4][height>=720][height<=1080][fps>=23.97]",
        "-o", str(dst), row["source"]
    ], check=True)
    if not dst.is_file():
        raise ValueError("A fonte não corresponde ao canal do catálogo")
    return dst


def prepare(row, source, output, catalog_source=False):
    original = inspect(source)
    if catalog_source and abs(original["seconds"] - row["duration_s"]) > 5:
        raise ValueError("Duração diferente da gravação catalogada")
    destination = output / str(row["year"]) / str(row["contest"])
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination) as tmp:
        movie = Path(tmp) / "video.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(source),
            "-map", "0:V:0", "-an", "-sn", "-dn", "-map_metadata", "-1",
            "-map_chapters", "-1", "-c:v", "copy", "-movflags", "+faststart", str(movie)
        ], check=True)
        meta = inspect(movie)
        if abs(meta["seconds"] - original["seconds"]) > 1:
            raise ValueError("Duração alterada durante a importação")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i",
                        str(movie), "-map", "0:v:0", "-f", "null", "-"], check=True)
        digest = sha(movie)
        folder = destination / digest
        folder.mkdir(exist_ok=True)
        final = folder / "video.mp4"
        movie.replace(final)
        manifest = folder / "metadata.json"
        data = dict(year=row["year"], contest=row["contest"], sha256=digest,
                    origin=row["source"] if catalog_source else "local",
                    approximate_window_s=row["window_s"] if catalog_source else None,
                    status="needs_visual_review", bytes=final.stat().st_size, **meta)
        manifest.write_text(json.dumps(data, indent=2) + "\n")
        return final, manifest


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def storage():
    account = os.environ["R2_ACCOUNT_ID"]
    if len(account) != 32 or any(c not in "abcdef0123456789" for c in account):
        raise ValueError("R2_ACCOUNT_ID inválido")
    client = boto3.client("s3", region_name="auto",
        endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4", request_checksum_calculation="when_required",
                      response_checksum_validation="when_required"))
    return client, os.environ["R2_BUCKET"]


def upload(client, bucket, file, output):
    key = "megapredict/originals/" + file.relative_to(output).as_posix()
    args = dict(Bucket=bucket, Key=key)
    checksum = sha(file)
    size = file.stat().st_size
    if size > 5_000_000_000:
        raise ValueError("Arquivo maior que o limite de envio simples de 5 GB")
    try:
        remote = client.head_object(**args)
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        with file.open("rb") as stream:
            client.put_object(**args, Body=stream, IfNoneMatch="*",
                              ContentType="video/mp4" if file.suffix == ".mp4" else "application/json",
                              Metadata={"sha256": checksum})
        remote = client.head_object(**args)
    if remote["ContentLength"] != size or remote.get("Metadata", {}).get("sha256") != checksum:
        raise ValueError(f"Conflito em {key}. Objeto remoto preservado")
    print("R2 confirmado", key)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--year", type=int, choices=sorted(SOURCES))
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path, help="MP4 local da edição indicada")
    group.add_argument("--fetch", action="store_true", help="Usar fonte do catálogo")
    p.add_argument("--output", type=Path, default=ROOT / "data")
    p.add_argument("--upload", action="store_true", help="Enviar ao R2 após validar")
    args = p.parse_args()
    if args.input and not args.year:
        p.error("--input exige --year")
    r2 = storage() if args.upload else None
    failed = []
    for year in [args.year] if args.year else sorted(SOURCES):
        row = SOURCES[year]
        try:
            with TemporaryDirectory() as tmp:
                source = args.input.resolve() if args.input else fetch(row, tmp)
                files = prepare(row, source, args.output, args.fetch)
                print(year, files[0])
                if r2:
                    for file in files:
                        upload(*r2, file, args.output)
        except Exception as exc:
            print(year, type(exc).__name__, str(exc) if isinstance(exc, ValueError) else
                  "falha na importação ou envio", file=sys.stderr)
            failed.append(year)
    if failed:
        sys.exit(f"Edições pendentes: {failed}")


if __name__ == "__main__":
    main()
