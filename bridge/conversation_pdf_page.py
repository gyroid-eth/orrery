"""Isolated macOS PDF raster: PDF bytes on stdin, one opaque RGB PNG on stdout."""
import ctypes as C
from contextlib import ExitStack
from io import BytesIO
import math
import re
import sys

MAX_INPUT = 16 * 1024 * 1024
MAX_PAGE = 9999
MAX_EDGE = 1600
MAX_PIXELS = 2_000_000
MAX_POINTS = 20_000
MAX_PNG = 8 * 1024 * 1024
# Numeric exits let the caller discard all stderr, including native diagnostics.
BAD_ARGS, BAD_PDF, UNAVAILABLE, BAD_PAGE, PROTECTED, RASTER_FAILED, OUTPUT_FAILED = (
    64, 65, 66, 67, 68, 70, 74
)

D, P, N = C.c_double, C.c_void_p, C.c_size_t


class Point(C.Structure):
    _fields_ = [("x", D), ("y", D)]


class Size(C.Structure):
    _fields_ = [("width", D), ("height", D)]


class Rect(C.Structure):
    _fields_ = [("origin", Point), ("size", Size)]


class Affine(C.Structure):
    _fields_ = [(key, D) for key in ("a", "b", "c", "d", "tx", "ty")]


class Refused(Exception):
    def __init__(self, code):
        self.code = code


def _rect(x, y, w, h):
    return Rect(Point(x, y), Size(w, h))


def _corners(r):
    x, y, w, h = r.origin.x, r.origin.y, r.size.width, r.size.height
    values = (x, y, w, h, x + w, y + h)
    if not all(math.isfinite(v) and abs(v) <= MAX_POINTS for v in values) or w <= 0 or h <= 0:
        raise Refused(BAD_PDF)
    return x, y, x + w, y + h


def _geometry(media, crop, rotation):
    if rotation % 90:
        raise Refused(BAD_PDF)
    m0, m1, m2, m3 = _corners(media)
    c0, c1, c2, c3 = _corners(crop)
    x, y = max(m0, c0), max(m1, c1)
    w, h = min(m2, c2) - x, min(m3, c3) - y
    if min(w, h) < 1:
        raise Refused(BAD_PDF)
    rw, rh = (h, w) if rotation % 180 else (w, h)
    scale = min(2.0, MAX_EDGE / max(rw, rh), math.sqrt(MAX_PIXELS / (rw * rh)))
    width, height = math.floor(rw * scale), math.floor(rh * scale)
    if not (1 <= width <= MAX_EDGE and 1 <= height <= MAX_EDGE and width * height <= MAX_PIXELS):
        raise Refused(BAD_PDF)
    pixel_scale = min(width / rw, height / rh)
    logical_dest = _rect(0, 0, width / pixel_scale, height / pixel_scale)
    return _rect(x, y, w, h), logical_dest, pixel_scale, width, height


def _fn(library, name, result, *arguments):
    f = getattr(library, name)
    f.restype, f.argtypes = result, arguments
    return f


def _raster(pdf, number):
    if sys.platform != "darwin" or C.sizeof(P) != 8:
        raise Refused(UNAVAILABLE)
    try:
        from PIL import Image
        cg = C.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cf = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        data_release = _fn(cf, "CFRelease", None, P)
        provider_release = _fn(cg, "CGDataProviderRelease", None, P)
        pdf_release = _fn(cg, "CGPDFDocumentRelease", None, P)
        colors_release = _fn(cg, "CGColorSpaceRelease", None, P)
        context_release = _fn(cg, "CGContextRelease", None, P)
        data_create = _fn(cf, "CFDataCreate", P, P, C.c_char_p, C.c_ssize_t)
        provider_create = _fn(cg, "CGDataProviderCreateWithCFData", P, P)
        pdf_create = _fn(cg, "CGPDFDocumentCreateWithProvider", P, P)
        encrypted = _fn(cg, "CGPDFDocumentIsEncrypted", C.c_bool, P)
        unlocked = _fn(cg, "CGPDFDocumentIsUnlocked", C.c_bool, P)
        can_copy = _fn(cg, "CGPDFDocumentAllowsCopying", C.c_bool, P)
        page_count = _fn(cg, "CGPDFDocumentGetNumberOfPages", N, P)
        get_page = _fn(cg, "CGPDFDocumentGetPage", P, P, N)
        get_box = _fn(cg, "CGPDFPageGetBoxRect", Rect, P, C.c_int)
        rotation_angle = _fn(cg, "CGPDFPageGetRotationAngle", C.c_int, P)
        transform = _fn(cg, "CGPDFPageGetDrawingTransform", Affine, P, C.c_int, Rect, C.c_int, C.c_bool)
        rgb = _fn(cg, "CGColorSpaceCreateDeviceRGB", P)
        bitmap = _fn(cg, "CGBitmapContextCreate", P, P, N, N, N, N, P, C.c_uint32)
        fill_color = _fn(cg, "CGContextSetRGBFillColor", None, P, D, D, D, D)
        fill = _fn(cg, "CGContextFillRect", None, P, Rect)
        concat = _fn(cg, "CGContextConcatCTM", None, P, Affine)
        clip = _fn(cg, "CGContextClipToRect", None, P, Rect)
        draw = _fn(cg, "CGContextDrawPDFPage", None, P, P)
    except (AttributeError, ImportError, OSError):
        raise Refused(UNAVAILABLE) from None

    with ExitStack() as cleanup:
        def own(pointer, release, code):
            if not pointer:
                raise Refused(code)
            cleanup.callback(release, pointer)
            return pointer

        data = own(data_create(None, pdf, len(pdf)), data_release, RASTER_FAILED)
        provider = own(provider_create(data), provider_release, RASTER_FAILED)
        document = own(pdf_create(provider), pdf_release, BAD_PDF)
        if encrypted(document) or not unlocked(document) or not can_copy(document):
            raise Refused(PROTECTED)
        count = page_count(document)
        if not count:
            raise Refused(BAD_PDF)
        if number > count:
            raise Refused(BAD_PAGE)
        page = get_page(document, number)
        if not page:
            raise Refused(BAD_PAGE)
        # kCGPDFMediaBox=0, kCGPDFCropBox=1. Quartz applies /Rotate itself.
        box, logical, pixel_scale, width, height = _geometry(
            get_box(page, 0), get_box(page, 1), rotation_angle(page))
        dest = _rect(0, 0, width, height)
        # Quartz may center without enlarging. Obtain the page transform in
        # logical points, then scale the entire transform into the raster.
        logical_matrix = transform(page, 1, logical, 0, True)
        matrix = Affine(*(getattr(logical_matrix, name) * pixel_scale for name, _ in Affine._fields_))
        if not all(math.isfinite(getattr(matrix, name)) for name, _ in Affine._fields_):
            raise Refused(BAD_PDF)
        determinant = matrix.a * matrix.d - matrix.b * matrix.c
        if not math.isfinite(determinant) or determinant == 0:
            raise Refused(BAD_PDF)

        # kCGImageAlphaNoneSkipLast | kCGBitmapByteOrder32Big gives R,G,B,unused.
        # Keep the caller-owned buffer alive until Quartz releases the context.
        stride = (4 * width + 63) & ~63
        pixels = C.create_string_buffer(stride * height)
        colors = own(rgb(), colors_release, RASTER_FAILED)
        context = own(bitmap(pixels, width, height, 8, stride, colors, 5 | (4 << 12)),
                      context_release, RASTER_FAILED)
        fill_color(context, 1, 1, 1, 1)
        fill(context, dest)
        concat(context, matrix)
        clip(context, box)
        draw(context, page)
        output = BytesIO()
        with Image.frombytes("RGB", (width, height), pixels.raw, "raw", "RGBX", stride, 1) as image:
            image.save(output, format="PNG", compress_level=3)
        png = output.getvalue()
        if len(png) > MAX_PNG:
            raise Refused(RASTER_FAILED)
        return png


def main(argv, source, output):
    if len(argv) != 1 or not re.fullmatch(r"[1-9][0-9]{0,3}", argv[0]):
        return BAD_ARGS
    number = int(argv[0])
    if number > MAX_PAGE:
        return BAD_ARGS
    try:
        pdf = source.read(MAX_INPUT + 1)
        if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_INPUT:
            return BAD_PDF
        png = _raster(pdf, number)
    except Refused as failure:
        return failure.code
    except Exception:
        return RASTER_FAILED
    try:
        output.write(png)
        output.flush()
    except OSError:
        return OUTPUT_FAILED
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:], sys.stdin.buffer, sys.stdout.buffer))
