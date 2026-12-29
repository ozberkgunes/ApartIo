"""Talep fotoğrafları: küçültülüp WebP olarak saklanır. Konum gibi gizli fotoğraf bilgileri (EXIF) dosyaya yazılmaz."""

import uuid
from io import BytesIO

from PIL import Image, ImageOps

from .. import config

MAX_PHOTOS = 2
MAX_SIDE = 1280  # uzun kenar (piksel)
MAX_PIXELS = 60_000_000  # sıkıştırılmış halde küçük, açılınca belleği dolduran dosyalara karşı
TARGET_SIZE = 100 * 1024  # bu boyutun altına inene kadar kalite düşürülür
QUALITIES = (60, 50, 40, 30)


class PhotoError(ValueError):
    pass


def compress(content: bytes) -> bytes:
    if len(content) > config.MAX_UPLOAD_SIZE:
        raise PhotoError("Fotoğraf 10 MB sınırını aşıyor")
    try:
        with Image.open(BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > MAX_PIXELS:
                raise PhotoError("Fotoğrafın çözünürlüğü çok yüksek")
            source.draft("RGB", (MAX_SIDE, MAX_SIDE))  # büyük JPEG'i baştan küçük açar
            image = ImageOps.exif_transpose(source)
            image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            image = image.convert("RGBA")
    except PhotoError:
        raise
    except Exception as exc:  # bozuk dosyada Pillow çok farklı hatalar verebiliyor
        raise PhotoError("Fotoğraf okunamadı. JPEG, PNG ya da WebP yükleyin") from exc
    clean = Image.new("RGB", image.size, "white")  # yeni resim: eskisinin gizli bilgileri taşınmaz
    clean.paste(image, mask=image.getchannel("A"))
    data = b""
    for quality in QUALITIES:
        buffer = BytesIO()
        clean.save(buffer, "WEBP", quality=quality, method=6)
        data = buffer.getvalue()
        if len(data) <= TARGET_SIZE:
            break
    return data


def store(data: bytes) -> str:
    config.UPLOAD_DIR.mkdir(exist_ok=True)
    name = f"{uuid.uuid4().hex}.webp"
    (config.UPLOAD_DIR / name).write_bytes(data)
    return name
