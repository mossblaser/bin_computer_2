"""
Draw graphics for display on eInk display

See :py:meth:`render_bin_timetable`.
"""

from typing import ClassVar
from collections.abc import Iterator

import os
from pathlib import Path
from enum import Enum
from dataclasses import dataclass
from math import pi
from contextlib import contextmanager
import ctypes
import ctypes.util
import warnings

import cairo


def fontconfig_add_dir(directory: Path) -> None:
    """
    Add a directory to the fontconfig font search path.

    .. warning::

        Only works on platforms where Cairo (or rather Pango) uses fontconfig to lookup
        fonts (i.e. not Windows and MacOS). Will produce an OS error on failure.
    """
    # Ensure cairo is loaded
    import cairo

    # Discover specific fontconfig library loaded by pycairo
    libfontconfig_dlls = [
        path
        for path in ctypes.util.dllist()
        if Path(path).name.startswith("libfontconfig.")
    ]

    if len(libfontconfig_dlls) == 0:
        raise OSError("Cairo does not appear to use fontconfig")
    elif len(libfontconfig_dlls) > 1:
        raise OSError(
            "Multiple fontconfig libraries loaded, couldn't determine which "
            "is used by Cairo."
        )
    (libfontconfig_dll,) = libfontconfig_dlls

    fontconfig = ctypes.CDLL(libfontconfig_dll)

    fontconfig.FcConfigAppFontAddDir.argtypes = [
        ctypes.c_void_p,  # FcConfig *config (NULL = use current configuration)
        ctypes.c_char_p,  # const FcChar8 *dir
    ]
    fontconfig.FcConfigAppFontAddDir.restype = ctypes.c_bool

    success = fontconfig.FcConfigAppFontAddDir(None, os.fsencode(directory))
    if not success:
        raise OSError("Failed to add directory to fontconfig")


# Add local fonts to search path
font_dir = Path(__file__).parent / "fonts"
try:
    fontconfig_add_dir(font_dir)
except OSError as exc:
    warnings.warn(
        f"Couldn't add font directory to search path ({exc})",
        UserWarning,
    )


@contextmanager
def pushed_context(ctx: cairo.Context) -> Iterator[cairo.Context]:
    """
    Python context manager which saves/restores the provided context on
    entry/exit.
    """
    ctx.save()
    try:
        yield ctx
    finally:
        ctx.restore()


@dataclass(frozen=True)
class BitmapFont:
    """
    Defines a bitmap font.
    """

    family: str
    size: float
    slant: cairo.FontSlant = cairo.FontSlant.NORMAL
    weight: cairo.FontWeight = cairo.FontWeight.NORMAL

    @property
    def line_height(self) -> float:
        return self.size

    def set_font(self, ctx: cairo.Context):
        """Set this as the active font."""
        ctx.select_font_face(self.family, self.slant, self.weight)
        ctx.set_font_size(self.size)
        font_options = cairo.FontOptions()
        font_options.set_hint_style(cairo.HintStyle.NONE)
        font_options.set_antialias(cairo.Antialias.NONE)
        ctx.set_font_options(font_options)


font_04b03 = BitmapFont("04b03", 8)
font_determination = BitmapFont("Determination", 12)


class WasteSymbol(Enum):
    bin = "bin"
    recycling = "recycling"
    paper = "paper"
    bottle = "bottle"
    leaf = "leaf"


@dataclass(frozen=True)
class BinIcon:
    """A bin icon."""

    symbol: WasteSymbol | None = None
    """The symbol (if any) to overlay on the bin."""

    open: bool = False
    """Whether to show the bin with an open or closed lid."""

    bin_image_dir: ClassVar[Path] = Path(__file__).parent / "bin_icon"
    """The directory in which the bin images are stored."""

    with cairo.ImageSurface.create_from_png(str(bin_image_dir / "bin.png")) as _bin:
        width: ClassVar[int] = _bin.get_width()
        """The width of the bin icon (in pixels)."""

        height: ClassVar[int] = _bin.get_height()
        """The height of the bin icon (in pixels)."""

    del _bin

    def draw(self, ctx: cairo.Context, x: float = 0, y: float = 0) -> None:
        """
        Draw the bin icon with the top-left corner at the specified coordinate using the
        current source to fill all foreground pixels.
        """
        images = [
            "bin.png",
            "lid_open.png" if self.open else "lid_closed.png",
        ]
        if self.symbol is not None:
            images.append(f"symbol_{self.symbol.name}.png")

        for image in images:
            with cairo.ImageSurface.create_from_png(
                str(self.bin_image_dir / image)
            ) as surface:
                ctx.mask_surface(surface, x, y)


class TooNarrowError(ValueError):
    """
    Thrown by :py:func:`break_lines` if the longest line is wider than the available
    width.
    """


def break_lines(ctx: cairo.Context, text: str, width: float) -> list[str]:
    """
    Break a long string into lines along word boundaries such that each line would be
    rendered no wider than ``width`` in the current font.

    Raises :py:exc:`TooNarrowError` if the text cannot be split into lines no longer
    than ``width`` pixels.

    .. warning::

        This implements a *very* simplistic greedy algorithm which doesn't attempt to
        produce the nicest possible flowing.
    """
    first_line_words = text.split()
    remaining_words: list[str] = []
    while first_line_words:
        line = " ".join(first_line_words)
        ext = ctx.text_extents(line)
        if ext.width > width:
            remaining_words.insert(0, first_line_words.pop(-1))
            if len(first_line_words) == 0:
                raise TooNarrowError(
                    f"Word {remaining_words[0]!r} too wide to fit in {width} units"
                )
        else:
            break

    lines = [" ".join(first_line_words)]
    if remaining_words:
        lines.extend(break_lines(ctx, " ".join(remaining_words), width))
    return lines


class TooShortError(ValueError):
    """
    Thrown by :py:func:`draw_centered_multiline_text` if the text doesn't fit vertically
    within the provided rectangle.
    """


def draw_centered_multiline_text(
    ctx: cairo.Context,
    text: str,
    width: float,
    height: float,
    font: BitmapFont,
    line_spacing: float = 1,
    x: float = 0,
    y: float = 0,
) -> None:
    """
    Draw the provided text line-wrapped and centred horizontally and vertically within a
    defined width-by-height rectangle.

    Raises :py:exc:`TooNarrowError` if the text cannot be split into lines no longer
    than ``width`` pixels.

    Raises :py:exc:`TooShortError` if the text does not fit in ``height`` vertical
    pixels.

    Coordinates are snapped to whole units for native bitmap font rendering.
    """
    with pushed_context(ctx):
        font.set_font(ctx)

        lines = break_lines(ctx, text, width)

        text_height = (len(lines) * (font.line_height + line_spacing)) - line_spacing
        if text_height > height:
            raise TooNarrowError("Text taller than available space")

        ctx.translate(x, y + round((height - text_height) / 2))

        for i, line in enumerate(lines):
            ext = ctx.text_extents(line)

            with pushed_context(ctx):
                ctx.move_to(
                    round((width - ext.width) / 2),
                    round(font.line_height + (i * (font.line_height + line_spacing))),
                )
                ctx.show_text(line)


def rounded_rectangle_path(
    ctx: cairo.Context,
    x0: float,
    y0: float,
    width: float,
    height: float,
    radius: float,
) -> None:
    """
    Adds a rounded rectangle path to the Cairo context (but does not fill/stroke it).
    """
    x1 = x0 + width
    y1 = y0 + height

    tau = pi * 2.0
    ctx.move_to(x0, y0 + radius)
    ctx.arc(x0 + radius, y0 + radius, radius, 0.5 * tau, 0.75 * tau)
    ctx.arc(x1 - radius, y0 + radius, radius, 0.75 * tau, 1.0 * tau)
    ctx.arc(x1 - radius, y1 - radius, radius, 0.0 * tau, 0.25 * tau)
    ctx.arc(x0 + radius, y1 - radius, radius, 0.25 * tau, 0.5 * tau)
    ctx.close_path()


type RGB = tuple[float, float, float]


def draw_labelled_bin(
    ctx: cairo.Context,
    x: float,
    y: float,
    width: float,
    height: float,
    name: str,
    annotation: str = "",
    bin_icon: BinIcon = BinIcon(),
    name_font: BitmapFont = font_determination,
    annotation_font: BitmapFont = font_04b03,
    foreground_color: RGB = (0, 0, 0),
    background_color: RGB = (1, 1, 1),
    margin: float = 2,
) -> None:
    """Draws a single labelled bin. (See :py:func:`draw_labelled_bins`)."""
    # Draw background
    with pushed_context(ctx):
        ctx.set_source_rgb(*background_color)
        rounded_rectangle_path(ctx, x, y, width, height, 5)
        ctx.fill()

    with pushed_context(ctx):
        # Draw bin icon
        ctx.set_source_rgb(*foreground_color)
        y = margin
        bin_icon.draw(
            ctx,
            x=x + round((width - bin_icon.width) / 2),
            y=y,
        )
        y += bin_icon.height

        # Draw bin name
        draw_centered_multiline_text(
            ctx,
            name,
            font=name_font,
            x=x + margin,
            y=y,
            width=width - (margin * 2),
            height=name_font.line_height + (2 * margin),
        )
        y += name_font.line_height + 4

        # Draw annotation
        draw_centered_multiline_text(
            ctx,
            annotation,
            font=annotation_font,
            x=x + margin,
            y=y,
            width=width - (margin * 2),
            height=height - y - margin,
        )
        y = height


@dataclass(frozen=True)
class BinInfo:
    """Defines a bin to be drawn."""

    name: str
    """The bin name (shown in larger print)."""

    annotation: str = ""
    """The next collection annotation (shown in smaller print)."""

    icon: BinIcon = BinIcon()
    """The icon to represent the bin."""

    highlight: bool = False
    """Whether the bin should be shown in the highlighted state"""


def draw_labelled_bins(
    ctx: cairo.Context,
    bins: list[BinInfo],
    width: float,
    height: float,
    x: float = 0,
    y: float = 0,
    gap: float = 4.0,
    margin: float = 2.0,
    name_font: BitmapFont = font_determination,
    annotation_font: BitmapFont = font_04b03,
    normal_foreground_color: RGB = (0, 0, 0),
    normal_background_color: RGB = (1, 1, 1),
    highlighted_foreground_color: RGB = (1, 1, 1),
    highlighted_background_color: RGB = (1, 0, 0),
) -> None:
    """
    Draw a collection of bins.

    Parameters
    ==========
    ctx : cairo.Context
    bins : [BinInfo, ...]
        The bins to be shown (from left to right).
    width : float
    height : float
        The size of the rectangular region to draw the bins to.
    x : float
    y : float
        The top-left corner of the rectangular region to draw the bins
    gap : float
        The horizontal gap to insert between each bin.
    margin : float
        The gap between the edge of each bin's rectangle and the images/text within.
    name_font : BitmapFont
        The (larger) font to use for bin names.
    annotation_font : BitmapFont
        The (smaller) font to use for next collection annotations.
    normal_foreground_color : (r, g, b)
    normal_background_color : (r, g, b)
        The foreground and background colours for non-highlighted bins.
    highlighted_foreground_color : (r, g, b)
    highlighted_background_color : (r, g, b)
        The foreground and background colours for highlighted bins.
    """
    bin_width = (width - ((len(bins) - 1) * gap)) // len(bins)

    for i, bin in enumerate(bins):
        draw_labelled_bin(
            ctx=ctx,
            x=x + (i * (bin_width + gap)),
            y=y,
            width=bin_width,
            height=height,
            name=bin.name,
            annotation=bin.annotation,
            bin_icon=bin.icon,
            name_font=name_font,
            annotation_font=annotation_font,
            foreground_color=(
                highlighted_foreground_color
                if bin.highlight
                else normal_foreground_color
            ),
            background_color=(
                highlighted_background_color
                if bin.highlight
                else normal_background_color
            ),
            margin=margin,
        )


def render_bin_timetable(
    png_filename: Path,
    bins: list[BinInfo],
    width: int = 212,
    height: int = 104,
    gap: float = 4.0,
    margin: float = 2.0,
    name_font: BitmapFont = font_determination,
    annotation_font: BitmapFont = font_04b03,
    normal_foreground_color: RGB = (0, 0, 0),
    normal_background_color: RGB = (1, 1, 1),
    highlighted_foreground_color: RGB = (1, 1, 1),
    highlighted_background_color: RGB = (1, 0, 0),
    background_color: RGB = (1, 1, 1),
) -> None:
    """
    Draw a collection of bins.

    Parameters
    ==========
    png_filename : Path
        The filename to write the PNG image to.
    bins : [BinInfo, ...]
        The bins to be shown (from left to right).
    width : float
    height : float
        The size of the image to generate.
    gap : float
        The horizontal gap to insert between each bin.
    margin : float
        The gap between the edge of each bin's rectangle and the images/text within.
    name_font : BitmapFont
        The (larger) font to use for bin names.
    annotation_font : BitmapFont
        The (smaller) font to use for next collection annotations.
    normal_foreground_color : (r, g, b)
    normal_background_color : (r, g, b)
        The foreground and background colours for non-highlighted bins.
    highlighted_foreground_color : (r, g, b)
    highlighted_background_color : (r, g, b)
        The foreground and background colours for highlighted bins.
    background_color : (r, g, b)
        The background colour for the image.
    """
    with cairo.ImageSurface(cairo.Format.RGB24, width, height) as surface:
        ctx = cairo.Context(surface)

        ctx.set_antialias(cairo.Antialias.NONE)

        # Draw background
        ctx.set_source_rgb(*background_color)
        ctx.rectangle(0, 0, width, height)
        ctx.fill()

        # Draw the bins
        draw_labelled_bins(
            ctx=ctx,
            bins=bins,
            width=width,
            height=height,
            x=0,
            y=0,
            gap=gap,
            margin=margin,
            name_font=name_font,
            annotation_font=annotation_font,
            normal_foreground_color=normal_foreground_color,
            normal_background_color=normal_background_color,
            highlighted_foreground_color=highlighted_foreground_color,
            highlighted_background_color=highlighted_background_color,
        )

        surface.flush()
        surface.write_to_png(str(png_filename))
