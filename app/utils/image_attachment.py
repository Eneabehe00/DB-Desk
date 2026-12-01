from io import BytesIO
from pathlib import Path

IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'tif', 'tiff', 'webp'}
WEBP_MAX_SIDE = 1920
WEBP_QUALITY = 80


def is_image_filename(filename):
    if not filename or '.' not in filename:
        return False
    return filename.rsplit('.', 1)[1].lower() in IMAGE_EXTENSIONS


def webp_display_name(filename):
    base = Path(filename).stem or 'immagine'
    return f"{base}.webp"


def compress_image_to_webp(source, dest_path, max_side=WEBP_MAX_SIDE, quality=WEBP_QUALITY):
    """Comprime un'immagine (path, bytes o file-like) in WebP."""
    from PIL import Image, ImageOps

    if isinstance(source, (bytes, bytearray)):
        source = BytesIO(source)

    with Image.open(source) as img:
        img = ImageOps.exif_transpose(img)
        if getattr(img, 'n_frames', 1) > 1:
            img.seek(0)
            img = img.copy()

        if img.mode == 'P':
            img = img.convert('RGBA' if 'transparency' in img.info else 'RGB')
        elif img.mode == 'LA':
            img = img.convert('RGBA')
        elif img.mode not in ('RGB', 'RGBA'):
            img = img.convert('RGB')

        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        img.save(dest, format='WEBP', quality=quality, method=6)

    return dest
