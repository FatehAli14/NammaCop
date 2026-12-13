"""
procedural_assets.py - Startup Procedural Texture & Audio Generator
for "Namma Cop: Junction Duty" (Maxed-Out Split-Compute Edition).

Generates crisp 1080p-ready textures into ./assets/textures/ using Pillow + NumPy
and synthesized PCM16 WAV sound effects into ./assets/sfx/ using NumPy + wave.
Files are only generated if missing.
"""

from __future__ import annotations

import os
import wave
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont, features


DEFAULT_BASE_DIR = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# Font Resolution Helpers
# ---------------------------------------------------------------------------

def _find_font(candidates: list[str], size: int, index: int = 0) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    search_dirs = [win_fonts, Path("/usr/share/fonts/truetype"), Path(__file__).resolve().parent / "assets" / "fonts"]
    for name in candidates:
        p_direct = Path(name)
        if p_direct.is_file():
            try:
                return ImageFont.truetype(str(p_direct), size=size, index=index)
            except Exception:
                pass
        for d in search_dirs:
            candidate = d / name
            if candidate.is_file():
                try:
                    return ImageFont.truetype(str(candidate), size=size, index=index)
                except Exception:
                    pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _supports_kannada_shaping() -> bool:
    """Only use Kannada script when Pillow has HarfBuzz/raqm shaping and Nirmala/Tunga font exists."""
    try:
        if not features.check("raqm"):
            return False
    except Exception:
        return False
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    return any((win_fonts / f).is_file() for f in ("Nirmala.ttc", "NirmalaB.ttf", "tunga.ttf", "tungab.ttf"))


# ---------------------------------------------------------------------------
# Texture Generators (Pillow + NumPy)
# ---------------------------------------------------------------------------

def _generate_wet_asphalt(path: Path) -> None:
    """512x512 seamlessly tileable dark wet asphalt with micro-grain and damp puddles."""
    size = 512
    rng = np.random.default_rng(2026)

    # Periodic coordinates [0, 2*pi) ensure seamless tiling across road UVs
    lin = np.linspace(0.0, 2.0 * np.pi, size, endpoint=False, dtype=np.float32)
    yy, xx = np.meshgrid(lin, lin, indexing="ij")

    # Multi-harmonic periodic puddle mask
    puddle_field = (
        0.42 * np.sin(xx * 1.0 + 0.4) * np.cos(yy * 1.0 - 0.3)
        + 0.28 * np.sin(xx * 2.0 - yy * 1.0 + 1.1)
        + 0.18 * np.cos(xx * 3.0 + yy * 2.0 - 0.7)
        + 0.12 * np.sin(xx * 5.0 - yy * 4.0 + 2.2)
    )
    puddle_norm = np.clip((puddle_field + 0.85) / 1.70, 0.0, 1.0)
    puddle_mask = np.clip((puddle_norm - 0.50) / 0.32, 0.0, 1.0)
    puddle_mask = puddle_mask * puddle_mask * (3.0 - 2.0 * puddle_mask)

    # Fine aggregate grain + subtle medium stone texture (tile-safe via periodic roll)
    fine_grain = rng.normal(0.0, 5.5, size=(size, size)).astype(np.float32)
    coarse_base = rng.normal(0.0, 10.0, size=(size // 4, size // 4)).astype(np.float32)
    coarse_grain = np.repeat(np.repeat(coarse_base, 4, axis=0), 4, axis=1)
    # Soften coarse blocks with 4-neighbor toroidal average
    coarse_smooth = 0.25 * (
        coarse_grain
        + np.roll(coarse_grain, 1, axis=0)
        + np.roll(coarse_grain, 1, axis=1)
        + np.roll(np.roll(coarse_grain, 1, axis=0), 1, axis=1)
    )

    # Tiny mineral glint flecks
    specks = (rng.random((size, size)) > 0.985).astype(np.float32) * 18.0

    # Base dark wet slate asphalt
    r = np.full((size, size), 40.0, dtype=np.float32) + fine_grain + coarse_smooth * 0.55 + specks
    g = np.full((size, size), 44.0, dtype=np.float32) + fine_grain + coarse_smooth * 0.55 + specks
    b = np.full((size, size), 50.0, dtype=np.float32) + fine_grain + coarse_smooth * 0.55 + specks * 1.1

    # Damp puddle darkening with subtle cool rainwater tint
    r = r * (1.0 - 0.44 * puddle_mask)
    g = g * (1.0 - 0.41 * puddle_mask)
    b = b * (1.0 - 0.34 * puddle_mask)

    rgb = np.stack([r, g, b], axis=-1)
    rgb_u8 = np.clip(rgb, 12, 92).astype(np.uint8)

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb_u8, mode="RGB").save(path, format="PNG")


def _generate_kerb_stripes(path: Path) -> None:
    """512x64 Indian yellow-and-black painted kerb blocks with slight weathering."""
    w, h = 512, 64
    rng = np.random.default_rng(77)

    arr = np.zeros((h, w, 3), dtype=np.float32)
    block_w = w // 4  # 4 alternating blocks (Y, B, Y, B) -> seamless tiling
    yellow = np.array([236.0, 188.0, 22.0], dtype=np.float32)
    black = np.array([26.0, 28.0, 32.0], dtype=np.float32)

    for i in range(4):
        col = yellow if (i % 2 == 0) else black
        arr[:, i * block_w:(i + 1) * block_w, :] = col

    # Subtle concrete top bevel highlight & lower road-grime splash
    arr[:7, :, :] += 18.0
    grime_grad = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    lower_mask = np.clip((grime_grad - 0.62) / 0.38, 0.0, 1.0)
    arr = arr * (1.0 - 0.28 * lower_mask)

    # Slight weathered paint scuffs and concrete grain
    grain = rng.normal(0.0, 6.5, size=(h, w, 1)).astype(np.float32)
    scuff = (rng.random((h, w, 1)) > 0.965).astype(np.float32) * -28.0
    arr = np.clip(arr + grain + scuff, 12, 248).astype(np.uint8)

    # Thin dark seam lines at block boundaries
    for i in range(4):
        x = i * block_w
        arr[:, x:min(w, x + 2), :] = np.array([16, 18, 20], dtype=np.uint8)

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, mode="RGB").save(path, format="PNG")


def _draw_highway_arrow(draw: ImageDraw.ImageDraw, direction: str, cx: int, cy: int, size: int, fill: Tuple[int, int, int]) -> None:
    """Draw a crisp highway directional arrow icon ('left', 'right', 'up', 'junction')."""
    s = size
    if direction == "right":
        pts = [
            (cx - s, cy - s // 4),
            (cx + s // 8, cy - s // 4),
            (cx + s // 8, cy - s // 2 - 4),
            (cx + s, cy),
            (cx + s // 8, cy + s // 2 + 4),
            (cx + s // 8, cy + s // 4),
            (cx - s, cy + s // 4),
        ]
        draw.polygon(pts, fill=fill)
    elif direction == "left":
        pts = [
            (cx + s, cy - s // 4),
            (cx - s // 8, cy - s // 4),
            (cx - s // 8, cy - s // 2 - 4),
            (cx - s, cy),
            (cx - s // 8, cy + s // 2 + 4),
            (cx - s // 8, cy + s // 4),
            (cx + s, cy + s // 4),
        ]
        draw.polygon(pts, fill=fill)
    elif direction == "up":
        pts = [
            (cx - s // 4, cy + s),
            (cx - s // 4, cy - s // 8),
            (cx - s // 2 - 4, cy - s // 8),
            (cx, cy - s),
            (cx + s // 2 + 4, cy - s // 8),
            (cx + s // 4, cy - s // 8),
            (cx + s // 4, cy + s),
        ]
        draw.polygon(pts, fill=fill)
    else:
        # NH-44 Junction Diamond Shield
        pts = [(cx, cy - s), (cx + s, cy), (cx, cy + s), (cx - s, cy)]
        draw.polygon(pts, outline=fill, width=6)
        inner = [(cx, cy - s // 2), (cx + s // 2, cy), (cx, cy + s // 2), (cx - s // 2, cy)]
        draw.polygon(inner, fill=fill)


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: Tuple[int, int, int],
) -> None:
    """Draw centered text safely across both TrueType and fallback bitmap fonts."""
    try:
        draw.text(xy, text, font=font, fill=fill, anchor="mm")
    except Exception:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        draw.text((xy[0] - tw // 2, xy[1] - th // 2), text, font=font, fill=fill)


def _generate_highway_sign(
    path: Path,
    title: str,
    subtitle: str,
    arrow_dir: str,
    kannada_label: str = "",
) -> None:
    """1024x256 deep highway green (#0E6E38) Bengaluru signboard with crisp white rounded border."""
    w, h = 1024, 256
    # Subtle vertical brushed metallic gradient around #0E6E38 (14, 110, 56)
    y_grad = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    r = (16.0 - 5.0 * y_grad) * np.ones((1, w), dtype=np.float32)
    g = (118.0 - 18.0 * y_grad) * np.ones((1, w), dtype=np.float32)
    b = (60.0 - 10.0 * y_grad) * np.ones((1, w), dtype=np.float32)

    # Very subtle retroreflective diamond micro-grain
    rng = np.random.default_rng(abs(hash(title)) % 10000)
    grain = rng.normal(0.0, 2.2, size=(h, w)).astype(np.float32)
    bg = np.stack([r + grain, g + grain, b + grain], axis=-1)
    img = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img)

    # Outer crisp white rounded border
    border_col = (242, 246, 250)
    draw.rounded_rectangle([(12, 12), (w - 13, h - 13)], radius=26, outline=border_col, width=9)

    title_font = _find_font(["arialbd.ttf", "segoeuib.ttf", "bahnschrift.ttf", "calibrib.ttf"], size=66)
    sub_font = _find_font(["arialbd.ttf", "segoeuib.ttf", "bahnschrift.ttf"], size=30)

    use_kannada = bool(kannada_label) and _supports_kannada_shaping()
    display_sub = f"{kannada_label}   |   {subtitle}" if use_kannada else subtitle
    if use_kannada:
        sub_font = _find_font(["Nirmala.ttc", "arialbd.ttf"], size=28, index=1)

    # Position arrow icon cleanly without colliding with text
    arrow_x = 96 if arrow_dir == "left" else (w - 96 if arrow_dir == "right" else 98)
    arrow_y = 104
    _draw_highway_arrow(draw, arrow_dir, arrow_x, arrow_y, size=38, fill=(255, 255, 255))

    # Title centered horizontally in remaining sign area
    text_cx = w // 2 + (24 if arrow_dir == "left" else (-24 if arrow_dir == "right" else 22))
    text_cy = 96
    _draw_centered_text(draw, (text_cx + 3, text_cy + 3), title, font=title_font, fill=(7, 56, 28))
    _draw_centered_text(draw, (text_cx, text_cy), title, font=title_font, fill=(255, 255, 255))

    # Subtle separator bar & Bengaluru NH-44 / ORR subtitle
    draw.line([(68, 162), (w - 68, 162)], fill=(182, 232, 198), width=3)
    _draw_centered_text(draw, (w // 2, 200), display_sub, font=sub_font, fill=(216, 244, 224))

    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")


def _generate_glassmorphic_panel(
    path: Path,
    width: int,
    height: int,
    radius: int,
    fill_rgba: Tuple[int, int, int, int] = (11, 18, 30, 216),
    border_rgba: Tuple[int, int, int, int] = (64, 186, 255, 195),
) -> None:
    """Generate supersampled anti-aliased dark-slate glassmorphic rounded UI frame."""
    scale = 2
    sw, sh = width * scale, height * scale
    sr = radius * scale

    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Outer rounded dark-slate base
    pad = 2
    draw.rounded_rectangle([(pad, pad), (sw - 1 - pad, sh - 1 - pad)], radius=sr, fill=fill_rgba)

    # Subtle top-to-bottom glass depth overlay clipped inside rounded mask
    mask = Image.new("L", (sw, sh), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle([(pad, pad), (sw - 1 - pad, sh - 1 - pad)], radius=sr, fill=255)

    grad = np.zeros((sh, sw, 4), dtype=np.uint8)
    y_norm = np.linspace(1.0, 0.0, sh, dtype=np.float32)[:, None]
    top_shine = np.power(y_norm, 3.4) * 32.0
    grad[:, :, 0] = 165
    grad[:, :, 1] = 218
    grad[:, :, 2] = 255
    grad[:, :, 3] = np.clip(top_shine, 0, 42).astype(np.uint8)

    shine_layer = Image.fromarray(grad, mode="RGBA")
    shine_layer.putalpha(
        Image.fromarray(
            (np.array(shine_layer.getchannel("A"), dtype=np.float32) * (np.array(mask, dtype=np.float32) / 255.0)).astype(np.uint8),
            mode="L",
        )
    )
    img = Image.alpha_composite(img, shine_layer)

    # Crisp 1px (2px at 2x) cyan-blue rim + faint inner top highlight
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([(pad, pad), (sw - 1 - pad, sh - 1 - pad)], radius=sr, outline=border_rgba, width=2)
    draw.rounded_rectangle(
        [(pad + 2, pad + 2), (sw - 3 - pad, sh - 3 - pad)],
        radius=max(4, sr - 2),
        outline=(140, 220, 255, 58),
        width=2,
    )

    final_img = img.resize((width, height), resample=Image.Resampling.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(path, format="PNG")


def _generate_rain_streak(path: Path) -> None:
    """32x128 soft alpha-faded vertical raindrop streak texture."""
    w, h = 32, 128
    x = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]

    # Narrow bright rain core fading smoothly to zero at edges
    horiz = np.exp(-((x / 0.24) ** 2))
    # Teardrop vertical envelope: soft top entry, brightest near lower third, soft bottom fade
    vert = (np.maximum(0.0, np.sin(np.pi * y)) ** 1.15) * (0.45 + 0.55 * y)
    # Zero out outer border pixels cleanly
    horiz[:, 0] = 0.0
    horiz[:, -1] = 0.0
    vert[0, :] = 0.0
    vert[-1, :] = 0.0

    alpha = np.clip(horiz * vert * 225.0, 0, 255).astype(np.uint8)
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[:, :, 0] = 208
    rgba[:, :, 1] = 230
    rgba[:, :, 2] = 255
    rgba[:, :, 3] = alpha

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(path, format="PNG")


# ---------------------------------------------------------------------------
# Procedural WAV Audio Generators (NumPy + wave)
# ---------------------------------------------------------------------------

def _write_pcm16_wav(path: Path, samples: np.ndarray, sample_rate: int = 22050) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(samples, -1.0, 1.0)
    pcm_i16 = (pcm * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_i16.tobytes())


def _generate_whistle_wav(path: Path, sr: int = 22050) -> None:
    """Twin-tone metallic pea-whistle blast with 38 Hz trill."""
    dur = 0.56
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float64)
    env = np.minimum(1.0, t / 0.025) * np.exp(-np.maximum(0.0, t - 0.14) * 4.5)
    pea_mod = 0.68 + 0.32 * np.sin(2.0 * np.pi * 38.0 * t)
    freq_wobble = 45.0 * np.sin(2.0 * np.pi * 38.0 * t)

    phase1 = 2.0 * np.pi * np.cumsum(2840.0 + freq_wobble) / sr
    phase2 = 2.0 * np.pi * np.cumsum(3130.0 - freq_wobble * 0.7) / sr
    sig = 0.55 * np.sin(phase1) + 0.45 * np.sin(phase2)
    _write_pcm16_wav(path, sig * env * pea_mod * 0.48, sr)


def _generate_horn_wav(path: Path, sr: int = 22050) -> None:
    """Blaring dual-tone Bengaluru traffic horn."""
    dur = 0.76
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float64)

    env = np.zeros_like(t)
    m1 = (t >= 0.0) & (t <= 0.28)
    m2 = (t >= 0.36) & (t <= 0.74)
    env[m1] = 1.0
    env[m2] = 1.0

    # Smooth edges to avoid clicks
    ramp = 0.018
    env *= np.where(t < ramp, t / ramp, 1.0)
    env = np.where((t > 0.26) & (t <= 0.28), (0.28 - t) / 0.02, env)
    env = np.where((t >= 0.36) & (t < 0.375), (t - 0.36) / 0.015, env)
    env = np.where(t > 0.70, np.maximum(0.0, (0.74 - t) / 0.04), env)

    sig = (
        0.50 * np.sin(2.0 * np.pi * 392.0 * t)
        + 0.42 * np.sin(2.0 * np.pi * 494.0 * t)
        + 0.18 * np.sin(2.0 * np.pi * 784.0 * t)
    )
    _write_pcm16_wav(path, np.tanh(sig * 1.4) * env * 0.45, sr)


def _generate_rain_ambient_wav(path: Path, sr: int = 22050) -> None:
    """Seamless low-pass monsoon drizzle loop."""
    dur = 2.4
    n = int(sr * dur)
    rng = np.random.default_rng(2026)
    white = rng.uniform(-1.0, 1.0, size=n).astype(np.float64)

    # Simple 12-tap Hann moving-average low-pass filter for warm monsoon rain hiss
    kernel = np.hanning(14)
    kernel /= kernel.sum()
    lp = np.convolve(white, kernel, mode="same")

    # Subtle distant droplet pings
    t = np.arange(n, dtype=np.float64) / sr
    droplets = np.zeros(n, dtype=np.float64)
    for idx in range(900, n - 400, 2150):
        seg_t = np.arange(320, dtype=np.float64) / sr
        droplets[idx:idx + 320] += 0.06 * np.sin(2.0 * np.pi * 890.0 * seg_t) * np.exp(-seg_t * 28.0)

    samples = (lp * 0.42 + droplets) * 0.36

    # Crossfade start and end for seamless looping
    fade = int(sr * 0.10)
    w = np.linspace(0.0, 1.0, fade, dtype=np.float64)
    samples[:fade] = samples[:fade] * w + samples[-fade:] * (1.0 - w)
    samples = samples[:-fade]
    _write_pcm16_wav(path, samples, sr)


def _generate_challan_stamp_wav(path: Path, sr: int = 22050) -> None:
    """Crisp rubber stamp thud + electronic e-challan confirmation chime."""
    dur = 0.48
    n = int(sr * dur)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
    rng = np.random.default_rng(3050)

    # 1. Crisp rubber stamp thud (0.00s - 0.11s)
    thud_env = np.exp(-t * 42.0) * (t < 0.12)
    thud_freq = 115.0 * np.exp(-t * 22.0) + 46.0
    thud_phase = 2.0 * np.pi * np.cumsum(thud_freq) / sr
    paper_tap = rng.normal(0.0, 0.35, size=n) * np.exp(-t * 95.0)
    thud = (0.72 * np.sin(thud_phase) + paper_tap) * thud_env

    # 2. Digital e-challan confirmation two-note chime (0.11s -> 0.48s)
    t1 = np.maximum(0.0, t - 0.11)
    m1 = t >= 0.11
    c1 = np.where(m1, np.sin(2.0 * np.pi * 880.0 * t1) * np.exp(-t1 * 14.0) * np.minimum(1.0, t1 / 0.008), 0.0)

    t2 = np.maximum(0.0, t - 0.19)
    m2 = t >= 0.19
    c2 = np.where(m2, np.sin(2.0 * np.pi * 1318.5 * t2) * np.exp(-t2 * 11.0) * np.minimum(1.0, t2 / 0.008), 0.0)

    mix = thud * 0.55 + (c1 * 0.32 + c2 * 0.38)
    _write_pcm16_wav(path, mix * 0.72, sr)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def ensure_all_assets(base_dir: Optional[Path] = None) -> Dict[str, Dict[str, Path]]:
    """
    Generate all procedural PNG textures and WAV audio assets if missing.
    Returns {"textures": {name: Path, ...}, "sfx": {name: Path, ...}}.
    """
    root = Path(base_dir) if base_dir is not None else DEFAULT_BASE_DIR
    tex_dir = root / "assets" / "textures"
    sfx_dir = root / "assets" / "sfx"

    textures: Dict[str, Path] = {
        "wet_asphalt": tex_dir / "wet_asphalt.png",
        "kerb_stripes": tex_dir / "kerb_stripes.png",
        "sign_silk_board": tex_dir / "sign_silk_board.png",
        "sign_hsr": tex_dir / "sign_hsr.png",
        "sign_ecity": tex_dir / "sign_ecity.png",
        "sign_koramangala": tex_dir / "sign_koramangala.png",
        "glass_panel": tex_dir / "glass_panel.png",
        "glass_pill": tex_dir / "glass_pill.png",
        "rain_streak": tex_dir / "rain_streak.png",
    }

    sfx: Dict[str, Path] = {
        "whistle": sfx_dir / "whistle.wav",
        "horn": sfx_dir / "horn.wav",
        "rain_ambient": sfx_dir / "rain_ambient.wav",
        "challan_stamp": sfx_dir / "challan_stamp.wav",
    }

    texture_jobs = [
        ("wet_asphalt", lambda p: _generate_wet_asphalt(p)),
        ("kerb_stripes", lambda p: _generate_kerb_stripes(p)),
        (
            "sign_silk_board",
            lambda p: _generate_highway_sign(
                p,
                title="SILK BOARD JN",
                subtitle="NH-44 / ORR BENGALURU",
                arrow_dir="junction",
                kannada_label="ಸಿಲ್ಕ್ ಬೋರ್ಡ್ ಜಂಕ್ಷನ್",
            ),
        ),
        (
            "sign_hsr",
            lambda p: _generate_highway_sign(
                p,
                title="HSR LAYOUT",
                subtitle="OUTER RING ROAD  •  BENGALURU",
                arrow_dir="right",
                kannada_label="ಎಚ್.ಎಸ್.ಆರ್ ಲೇಔಟ್",
            ),
        ),
        (
            "sign_ecity",
            lambda p: _generate_highway_sign(
                p,
                title="ELECTRONIC CITY",
                subtitle="HOSUR ROAD NH-44  •  ELEVATED EXPY",
                arrow_dir="up",
                kannada_label="ಎಲೆಕ್ಟ್ರಾನಿಕ್ ಸಿಟಿ",
            ),
        ),
        (
            "sign_koramangala",
            lambda p: _generate_highway_sign(
                p,
                title="KORAMANGALA",
                subtitle="INNER RING ROAD  •  BENGALURU",
                arrow_dir="left",
                kannada_label="ಕೋರಮಂಗಲ",
            ),
        ),
        (
            "glass_panel",
            lambda p: _generate_glassmorphic_panel(
                p,
                width=512,
                height=256,
                radius=20,
                fill_rgba=(11, 18, 30, 216),
                border_rgba=(64, 186, 255, 195),
            ),
        ),
        (
            "glass_pill",
            lambda p: _generate_glassmorphic_panel(
                p,
                width=512,
                height=128,
                radius=60,
                fill_rgba=(11, 18, 30, 222),
                border_rgba=(72, 192, 255, 205),
            ),
        ),
        ("rain_streak", lambda p: _generate_rain_streak(p)),
    ]

    for key, gen_fn in texture_jobs:
        if not textures[key].is_file():
            try:
                gen_fn(textures[key])
            except Exception:
                pass

    sfx_jobs = [
        ("whistle", _generate_whistle_wav),
        ("horn", _generate_horn_wav),
        ("rain_ambient", _generate_rain_ambient_wav),
        ("challan_stamp", _generate_challan_stamp_wav),
    ]

    for key, gen_fn in sfx_jobs:
        if not sfx[key].is_file():
            try:
                gen_fn(sfx[key])
            except Exception:
                pass

    return {"textures": textures, "sfx": sfx}


def load_ursina_texture(path: Path | str | None, base_dir: Optional[Path] = None) -> Any:
    """
    Load an Ursina Texture cleanly from a Path or string, returning a Texture
    object (or relative POSIX path string fallback) if available, else None.
    """
    if path is None:
        return None
    p = Path(path)
    if not p.is_file():
        return None

    root = Path(base_dir) if base_dir is not None else DEFAULT_BASE_DIR
    try:
        rel_str = os.path.relpath(str(p.resolve()), str(root.resolve())).replace("\\", "/")
    except ValueError:
        rel_str = str(p).replace("\\", "/")

    try:
        from ursina import load_texture

        tex = load_texture(rel_str)
        if tex is not None:
            return tex
    except Exception:
        pass

    return rel_str
