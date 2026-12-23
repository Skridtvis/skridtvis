# Where the renderer comes from

The renderer is the kit's own: `kit/render/` (`render.py`, `rast_name.py`, `rast.c`), read from there. There is no second copy here.
Studs are drawn plain there, without lettering.

`draw.py` is ours: it reads a model the way the check reads it, so nothing the caller wrote reaches the renderer but
known part ids, numbers and colours; it keeps the picture's size in hand; and it hands back PNG or JPEG.
The renderer needs the LDraw parts library (`LDRAW_DIR`) and a C compiler the first time.
