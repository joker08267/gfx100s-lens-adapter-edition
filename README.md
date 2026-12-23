# GFX100S 2.13 `V2.0.1.t` — Lens Adapter Edition (转接环专用版)

> **Non-invasive SD-card boot extension for Fujifilm GFX100S (firmware 2.13), tailored for full-frame lens adapter users.**  
> 专为富士 GFX100S（2.13 固件）全画幅转接环用户打造的免刷机 SD 卡软启动扩展包：**80MP 去黑角裁切（1.12×）+ 60/40/24MP 数码裁切 + 0.5 秒同步回放 + CleanAF5 前级防闪烁 + R2 Lite V1.6 解封直通眼搜 + 1 亿像素硬件黑柔 1/2 / 经典柔焦**。

---

## Why `V2.0.1.t` (Lens Adapter Edition)? / 为什么做转接环专用版？

Many full-frame lenses adapted to the 44×33 mm GFX sensor (e.g., Sigma Art 40/50/85/105/135mm, Canon EF 85L/135L, Tamron SP 45/85mm, Nikon F 58/105mm, Leica M/R) cover a ~48–50 mm image circle cleanly, showing hard vignetting only in the outermost corners of the 54.78 mm GFX diagonal. Stock **35mm Format Mode** crops all the way down to ~60MP (43.3 mm), wasting ~32% of usable sensor area.

`V2.0.1.t` adds an **80.6MP (1.123×, 48.76 mm image circle) Anti-Vignette Crop** directly into the unused 4th Framing Guideline slot (`CUSTOM`, `bOsdFrame = 2`), accessible with a **single click** of the DOF Preview Fn button — and works identically with **un-chipped manual mount adapters**!

| Tier / 档位 | Slot (`bOsdFrame`) | Active Crop (`4:3`) | Zoom / Image Circle | Typical Use / 适用场景 |
|---|---|---|---|---|
| **OFF (102MP)** | Guide OFF | `11648 × 8736` (101.8MP) | `1.00×` / `54.78 mm` | Native GF / full-coverage lenses |
| **80MP Anti-Vignette** *(1st click!)* | `CUSTOM (2)` | **`10368 × 7776` (80.6MP)** | **`1.123×` / `48.76 mm`** | **Full-frame adapted lenses: removes hard corner vignetting while keeping +32% more area than 35mm mode** |
| **60MP** | `GRID 9 (0)` | `8960 × 6720` (60.2MP) | `1.300×` / `42.14 mm` | Heavy-vignette FF lenses / mild tele |
| **40MP** | `GRID 24 (3)` | `7296 × 5472` (39.9MP) | `1.596×` / `34.31 mm` | Medium tele digital crop |
| **24MP** | `HD FRAMING (1)` | `5664 × 4248` (24.1MP) | `2.057×` / `26.64 mm` | 2× emergency tele crop |

- **1-Click 5-Step Fn Cycler** (`src/digital_crop/crop_fn.S`, bound to **DOF Preview / 景深预览**, works with manual & electronic lenses):  
  `OFF (102MP) → 80MP Anti-Vignette → 60MP → 40MP → 24MP → OFF`
- **Live EVF & LCD Framing Box** (`src/digital_crop/crop_osd.c`): Exact centered 4-line rectangle matching each tier (`911 / 788 / 641 / 498` in Q10).
- **Hardware 0.5s Postview Crop** (`src/digital_crop/crop_postview.c`): Immediate post-shot preview automatically zoomed to match the framing box.
- **Lossless RAW**: `.RAF` always stays full 102MP untouched; only in-camera JPEG & Postview are cropped.

---

## All Included Modules / 完整模块清单

1. **4-Tier Digital Crop + 0.5s Postview** (`src/digital_crop/`)
   - `crop_rsz.S` (`0x0229F8E8`, `176/192 B`): Still JPEG hardware RSZ center-crop (`80/60/40/24MP`).
   - `crop_osd.c` (`0x03EB8980`, `612/1152 B`): EVF/LCD framing box across all 4 Group-A OSD painters.
   - `crop_fn.S` (`0x020DF2BC` / `0x020B7194` / `0x020E2E60`, `100+36+8 B`): 5-step 1-click Fn cycler.
   - `crop_postview.c` (`0x03EB8E00`, `936/1232 B`): 0.5s Postview hardware RSZ crop.
2. **102MP Hardware Soft Glow** (`src/soft_glow/clarity_softglow.c`, `700/2384 B` @ `0x03EB92E0`)
   - Hooks Clarity DSP LUT (`0x022A161C` → `0x022BA358`):
     - **Clarity `-4`**: **Black Pro-Mist 1/2** (anchors deep shadows `Y=0..24` while blooming highlights & midtone halation).
     - **Clarity `-5`**: **Classic Soft Focus** (dreamy full-frame veil + highlight glow).
     - **Clarity `-3 .. +5`**: 256/256 bytes bit-exact untouched stock.
3. **CleanAF5 Front-End** (`src/af5/`, ported to v34 at `0x0085C000` & `0x04AC0000`)
   - Preserves stock frontal pose (`mask=1`) during full-frame scan to prevent false wakeups on round objects.
   - 7×7 zero-mean luminance template short-carry (`follow()`) for 5–9 frames on transient side-face drops.
   - Time-sliced R2 Lite local heatmap radar (`af5_heat()`) + AI-guided `2×` zoomed `320×240` ROI re-probe with on-demand 5-pose mask (`7`/`31`) + raw DMA weak-peak rescue (`peak()`) + 32×32 dual-scale fallback (`af5_confirm()`).
4. **R2 Lite V1.6 Unblocked Eye-Rescue** (`src/r2_lite/`)
   - `side.inc`: Single-eye side-profile / low-contrast fallback when `mask == 0`.
   - `advisory.c`: High-confidence neural direct-accept (`face >= 120, eye >= 116, face+eye >= 242, contrast >= 20`, tagged `second=3`) when native `verify()` misses in harsh backlight / washed-out / dark-shadow scenes, verified **0/210 false positives** on real negative backgrounds in ARM32 Unicorn.

---

## Verification Summary (ARM32 Unicorn Offline)

- `outside_allowed_regions = 0`, 1-bit damage rejection verified on full 78.8 MB RAM cold-boot decompression.
- All 4 crop tiers (`80MP / 60MP / 40MP / 24MP`) verified through `0x0229F6A8`, real XP4 RSZ scale calculator `0x01290894` (`L/M/S/1:1`), all 4 OSD painters, 5-step Fn cycler, and 0.5s Postview.
- CleanAF5 hooks (`0x00891E18` → `0x00897200`, `0x00892E5C`, `0x00892AB4`), 7×7 template drop-rescue, and cold-start `af5_heat` radar (`probe=31`) verified in Unicorn ARM32.
- R2 Lite V1.6 verified `0/210` background false positives; Timer (1944 cases), KCF2 (7072 bins), and Diagnostic Logger (5 regions) verified.

> **Disclaimer**: This repository contains **source code, build scripts, and tests only** — no proprietary Fujifilm firmware binaries (`FFINIT.BIN` / `FFBOOT.BIN`) are distributed. Use at your own risk.

---

## Acknowledgements / 致谢

- **[xlxsui/gfx100s-firmware](https://github.com/xlxsui/gfx100s-firmware)**: v25/v34 SD boot framework, D34.2-R, AF3, and **AF5 RC1** architecture.
- Fujifilm X-Processor 4 / GFX100S open reverse-engineering community.
