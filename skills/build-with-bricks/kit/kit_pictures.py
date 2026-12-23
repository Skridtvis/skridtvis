"""kit_pictures.py: pictures side by side in one sheet, and a caption under a picture. Needs Pillow only (the font of the captions is
Pillow's own), so a sheet looks the same on every system."""
from PIL import Image, ImageDraw, ImageFont


def join(files, out, background="#cfdcea", align="center"):
    """The pictures `files` side by side, none scaled, as `out`. Lower ones get `background`: above and below them
    (align="center") or above them only (align="foot", all on one ground line). Returns `out`."""
    ims = [Image.open(f).convert("RGB") for f in files]
    sheet = Image.new("RGB", (sum(i.width for i in ims), max(i.height for i in ims)), background)
    x = 0
    for i in ims:
        sheet.paste(i, (x, (sheet.height - i.height) // (2 if align == "center" else 1)))
        x += i.width
    sheet.save(out)
    return out


def caption(file, text, out, bar=None, size=None, wide=0):
    """The picture `file` with a white bar under it that holds `text`, as `out`. A text wider than the picture is set smaller,
    down to 8 points. wide=1200: a smaller picture gets its own background left and right up to that width, and the text is larger. Returns `out`."""
    im = Image.open(file).convert("RGB")
    if wide > im.width:
        p = Image.new("RGB", (wide, im.height), im.getpixel((0, 0))); p.paste(im, ((wide - im.width) // 2, 0)); im = p
    bar, size = bar or (56 if wide else 26), size or (30 if wide else 16)
    s = Image.new("RGB", (im.width, im.height + bar), "white")
    s.paste(im, (0, 0))
    d = ImageDraw.Draw(s)
    while size > 8 and d.textlength(text, font=ImageFont.load_default(size)) > im.width:
        size -= 1
    d.text((im.width // 2, im.height + bar - 8), text, fill="black", font=ImageFont.load_default(size), anchor="ms")
    s.save(out)
    return out
