"""Non-private basic image-readback challenge; not a grounding benchmark."""
import base64
import io
import secrets
from PIL import Image, ImageDraw, ImageFont


def image_challenge():
    code = str(100000 + secrets.randbelow(900000))
    image = Image.new('RGB', (420, 120), 'white')
    try:
        font = ImageFont.truetype('arial.ttf', 72)
    except OSError:
        font = ImageFont.load_default(size=72)
    draw = ImageDraw.Draw(image)
    box = draw.textbbox((0, 0), code, font=font)
    draw.text(((image.width - (box[2] - box[0])) / 2, (image.height - (box[3] - box[1])) / 2 - box[1]),
              code, fill='black', font=font)
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return code, 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')
