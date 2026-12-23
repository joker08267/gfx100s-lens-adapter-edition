"""Build V2.0 (AF5 Dual-Stage Front-End + R2 Lite V1.6 Unblocked Eye-Rescue + Digital Crop + Postview + BlackMist1/2 & SoftFocus):
1) AF5 Front-End (ported cleanly from xlxsui/gfx100s-firmware AF5 RC1 onto v34):
   - 7x7 zero-mean luminance template short-carry (5..9 frames) to eliminate side-face box flicker
   - Time-sliced R2 Lite local heatmap radar around AF point (frames 12/18/24, w=40/56/80)
   - AI-guided XP4 2x zoomed 320x240 ROI re-probe with on-demand 5-pose mask (7/31) + raw DMA weak-peak rescue
   - 32x32 dual-scale WIDER FACE center-regression fallback
   - Placed strictly in verified zero regions: .text @ 0x0085C000..0x00860000, .rodata/.bss @ 0x04AC0000..0x04B30000
2) V1.7 4-Quadrant HDR LUTs + sample_face unblocking + V1.8 Side-Pose Unlock
3) R2 Lite V1.6 Unblocked Eye-Rescue (side.inc single-eye fallback + high-confidence direct-accept bypass, 0/210 BG FP)
4) V1.9.7 3-Step Still JPEG Digital Crop (60/40/24MP) + EVF/LCD Framing Box + 0.5s Postview Crop + DOF Preview Fn Cycler
   + 102MP Hardware Black Pro-Mist 1/2 (-4) & Classic Soft Focus (-5)
"""
from package import *
import subprocess, tempfile
from elftools.elf.elffile import ELFFile

EYE = SRC / 'src/eye_search'
AF5 = D / 'af5'
TOOL = Path(tempfile.gettempdir()) / 'gfx-v34-diag-tooling/android-ndk-r27d/toolchains/llvm/prebuilt/windows-x86_64/bin/clang.exe'

TONES13_ADDR = 0x008946C8
TONES6_ADDR  = 0x00894BD8
GAMMA_ADDR   = 0x00894708
LUT2_ADDR    = GAMMA_ADDR + 512  # tone=3 (gfx_170_gamma[2])
LUT3_ADDR    = GAMMA_ADDR + 768  # tone=4 (gfx_170_gamma[3])

OLD_TONES13 = (1, 5, 8, 2, 6, 9, 3, 7, 10, 4, 0, 11, 12)
NEW_TONES13 = (3, 1, 6, 4, 8, 9, 2, 5, 7, 11, 12, 10, 0)
OLD_TONES6  = (0, 2, 6, 10, 5, 1)
NEW_TONES6  = (0, 3, 1, 6, 4, 8)

SAMPLE_FACE_INSNS = (
    (0x00893FDC, 0xE35100D4, 0xE35100DC),
    (0x00894008, 0xE3530042, 0xE353008C),
    (0x00894020, 0xE2883004, 0xE2883040),
    (0x00894034, 0xE358007B, 0xE3580050),
)

# V2.0.1: Restore stock full-frame pose bits (no global side-pose unlock!) so round objects
# never falsely wake up face detection; AF5 selectively enables 5-pose mask=7/31 ONLY on
# targeted 2x zoomed ROI frames (local==1) confirmed by R2 Lite heatmap + skin + eye check.
SIDE_POSE_INSNS = ()

# AF5 V2.0 Front-End hooks (verified exact on v34 base)
AF5_CODE_ADDR  = 0x0085C000
AF5_CODE_LIMIT = 0x00860000
AF5_DATA_ADDR  = 0x04AC0000
AF5_DATA_LIMIT = 0x04B30000
AF5_HOOKS = (
    (0x00891E18, 0xEB0014F8, 'af5_plan', True),   # bl 0x00897200 (scene_plan) -> bl af5_plan
    (0x00892E5C, 0xE3060408, 'af5_mask', True),   # movw r0, #0x6408 -> bl af5_mask
    (0x00892AB4, 0xE12FFF12, 'af5_pool', False),  # bx r2 -> b af5_pool
)

# Digital Crop exact patch ranges
RSZ_HOOK_ADDR     = 0x0229F8E8
RSZ_HOOK_LIMIT    = 0x0229F9A8  # 192 bytes dead Digital Teleconverter block
RSZ_BRANCH_ADDR   = 0x0229F9C8
RSZ_BRANCH_OLD    = 0x1AFFFF8F  # bne #0x229f80c
RSZ_BRANCH_NEW    = 0x1AFFFFC6  # bne #0x229f8e8

OSD_STUBS = (
    (0x03EB8970, 0x04207DA4),
    (0x03EB92D4, 0x0420823C),
    (0x03EB9C38, 0x042086D4),
    (0x03EBA59C, 0x04208B6C),
)
OSD_BODY_ADDR     = 0x03EB8980
OSD_BODY_LIMIT    = 0x03EB8E00

FN_MAIN_ADDR      = 0x020DF2BC
FN_MAIN_LIMIT     = 0x020DF320
FN_TAIL_ADDR      = 0x020B7194
FN_TAIL_LIMIT     = 0x020B71C0
FN_ALLOW_ADDR     = 0x020E2E60
FN_ALLOW_LIMIT    = 0x020E2E68

POSTVIEW_BODY_ADDR  = 0x03EB8E00
POSTVIEW_BODY_LIMIT = 0x03EB92D0
POSTVIEW_HOOK_ADDR  = 0x022D0370
POSTVIEW_HOOK_OLD   = 0xE3066C50

SOFTGLOW_BODY_ADDR  = 0x03EB92E0
SOFTGLOW_BODY_LIMIT = 0x03EB9C30
SOFTGLOW_HOOK_ADDR  = 0x022A161C
SOFTGLOW_HOOK_OLD   = 0xEB00634D

ALLOWED_FACE_RANGES = (
    (TONES13_ADDR, TONES13_ADDR + 52),
    (TONES6_ADDR,  TONES6_ADDR  + 24),
    (LUT2_ADDR,    LUT3_ADDR    + 256),
    *((a, a + 4) for a, _, _ in SAMPLE_FACE_INSNS),
    *((a, a + 4) for a, _, _ in SIDE_POSE_INSNS),
)

ALLOWED_AF5_RANGES = (
    (AF5_CODE_ADDR, AF5_CODE_LIMIT),
    (AF5_DATA_ADDR, AF5_DATA_LIMIT),
    *((a, a + 4) for a, _, _, _ in AF5_HOOKS),
)

ALLOWED_CROP_RANGES = (
    (RSZ_HOOK_ADDR,       RSZ_HOOK_LIMIT),
    (RSZ_BRANCH_ADDR,     RSZ_BRANCH_ADDR + 4),
    (OSD_BODY_ADDR,       OSD_BODY_LIMIT),
    *((a, a + 12) for a, _ in OSD_STUBS),
    (FN_MAIN_ADDR,        FN_MAIN_LIMIT),
    (FN_TAIL_ADDR,        FN_TAIL_LIMIT),
    (FN_ALLOW_ADDR,       FN_ALLOW_LIMIT),
    (POSTVIEW_BODY_ADDR,  POSTVIEW_BODY_LIMIT),
    (POSTVIEW_HOOK_ADDR,  POSTVIEW_HOOK_ADDR + 4),
    (SOFTGLOW_BODY_ADDR,  SOFTGLOW_BODY_LIMIT),
    (SOFTGLOW_HOOK_ADDR,  SOFTGLOW_HOOK_ADDR + 4),
)

def make_lut_strong_hi():
    out = bytes(int(round(210.0 * ((x / 255.0) ** 1.56))) for x in range(256))
    assert len(out) == 256 and out[0] == 0 and out[255] == 210
    assert all(a <= b for a, b in zip(out, out[1:]))
    return out

def make_lut_highkey_dehaze():
    knots = [(0, 0), (80, 10), (130, 22), (160, 52), (185, 92), (205, 134), (225, 180), (242, 222), (255, 248)]
    out = bytearray(256)
    for x in range(256):
        for (x0, y0), (x1, y1) in zip(knots, knots[1:]):
            if x0 <= x <= x1:
                out[x] = int(round(y0 + (x - x0) * (y1 - y0) / (x1 - x0)))
                break
    assert len(out) == 256 and out[0] == 0 and out[255] == 248
    assert all(a <= b for a, b in zip(out, out[1:]))
    return bytes(out)

LUT_TONE3 = make_lut_strong_hi()
LUT_TONE4 = make_lut_highkey_dehaze()

def patch_v34_face(variant, app):
    old13 = struct.pack('<13I', *OLD_TONES13)
    new13 = struct.pack('<13I', *NEW_TONES13)
    assert sorted(NEW_TONES13) == list(range(13))
    assert bytes(app[TONES13_ADDR:TONES13_ADDR + 52]) == old13
    variant[TONES13_ADDR:TONES13_ADDR + 52] = new13

    old6 = struct.pack('<6I', *OLD_TONES6)
    new6 = struct.pack('<6I', *NEW_TONES6)
    assert bytes(app[TONES6_ADDR:TONES6_ADDR + 24]) == old6
    variant[TONES6_ADDR:TONES6_ADDR + 24] = new6

    assert list(app[LUT2_ADDR:LUT2_ADDR + 8]) == [0, 0, 0, 1, 1, 1, 1, 2] and app[LUT2_ADDR + 128] == 97 and app[LUT2_ADDR + 255] == 255
    assert list(app[LUT3_ADDR:LUT3_ADDR + 8]) == [0, 2, 4, 6, 7, 9, 11, 12] and app[LUT3_ADDR + 128] == 142 and app[LUT3_ADDR + 255] == 255
    variant[LUT2_ADDR:LUT2_ADDR + 256] = LUT_TONE3
    variant[LUT3_ADDR:LUT3_ADDR + 256] = LUT_TONE4
    assert variant[GAMMA_ADDR:GAMMA_ADDR + 512] == app[GAMMA_ADDR:GAMMA_ADDR + 512]

    assert struct.unpack_from('<I', app, 0x00893FD8)[0] == 0xE2411024
    for addr, old_w, new_w in (*SAMPLE_FACE_INSNS, *SIDE_POSE_INSNS):
        cur = struct.unpack_from('<I', app, addr)[0]
        assert cur == old_w, f'Mismatch at {addr:#x}: {cur:#x} != {old_w:#x}'
        struct.pack_into('<I', variant, addr, new_w)

    return dict(
        tones13=dict(addr=hex(TONES13_ADDR), old=list(OLD_TONES13), new=list(NEW_TONES13)),
        tones6=dict(addr=hex(TONES6_ADDR), old=list(OLD_TONES6), new=list(NEW_TONES6)),
        lut0_tone1='untouched_stock_gamma0.5_shadow_lift',
        lut1_tone2='untouched_stock_gamma0.75_backlit_shadow_lift',
        lut2_tone3=dict(addr=hex(LUT2_ADDR), sha256=sha(LUT_TONE3)),
        lut3_tone4=dict(addr=hex(LUT3_ADDR), sha256=sha(LUT_TONE4)),
        sample_face=[dict(addr=hex(a), old=f'0x{o:08X}', new=f'0x{n:08X}') for a, o, n in SAMPLE_FACE_INSNS],
        side_pose=[dict(addr=hex(a), old=f'0x{o:08X}', new=f'0x{n:08X}') for a, o, n in SIDE_POSE_INSNS],
    )

def cc(t, *args):
    subprocess.run([TOOL, '--target=armv7-none-eabi', '-mcpu=cortex-a7', '-mfloat-abi=soft',
                    '-ffreestanding', '-fno-builtin', '-DGFX100S_V25', '-I', EYE, '-I', LITE, '-I', D,
                    *args], cwd=t, check=True)

def encode_movw(rd, imm16):
    imm4 = (imm16 >> 12) & 0xF
    imm12 = imm16 & 0xFFF
    return 0xE3000000 | (imm4 << 16) | (rd << 12) | imm12

def encode_movt(rd, imm16):
    imm4 = (imm16 >> 12) & 0xF
    imm12 = imm16 & 0xFFF
    return 0xE3400000 | (imm4 << 16) | (rd << 12) | imm12

def encode_b(src, dst):
    diff = dst - (src + 8)
    assert diff % 4 == 0 and -(1 << 25) <= diff < (1 << 25)
    return 0xEA000000 | ((diff >> 2) & 0x00FFFFFF)

def encode_bl(src, dst):
    diff = dst - (src + 8)
    assert diff % 4 == 0 and -(1 << 25) <= diff < (1 << 25)
    return 0xEB000000 | ((diff >> 2) & 0x00FFFFFF)

def patch_v20_af5(t, variant, app):
    """Compile and install AF5 Front-End cleanly into verified zero spaces 0x85c000 & 0x4ac0000."""
    af5_elf = t / 'af5.elf'
    subprocess.run([
        str(TOOL), '--target=armv7-none-eabi', '-mcpu=cortex-a7', '-marm', '-mfloat-abi=soft',
        '-Os', '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-fstack-usage',
        '-nostdlib', '-fuse-ld=lld', '-Wl,-T,' + str(AF5 / 'af5_v34.ld'), '-Wl,-e,af5_pool',
        str(AF5 / 'af5.c'), str(AF5 / 'v34_af5.c'), str(AF5 / 'mask.S'), '-o', str(af5_elf)
    ], cwd=t, check=True)

    regions = []
    af5_syms = {}
    with af5_elf.open('rb') as f:
        e = ELFFile(f)
        symtab = list(e.get_section_by_name('.symtab').iter_symbols())
        undefs = [s.name for s in symtab if s.name and s['st_shndx'] == 'SHN_UNDEF']
        assert not undefs, f'Unexpected undefined symbols in AF5: {undefs}'
        af5_syms = {s.name: int(s['st_value']) for s in symtab if s.name}
        raw_elf = af5_elf.read_bytes()
        for seg in e.iter_segments():
            if seg['p_type'] != 'PT_LOAD':
                continue
            va = int(seg['p_vaddr'])
            fsize = int(seg['p_filesz'])
            msize = int(seg['p_memsz'])
            foff = int(seg['p_offset'])
            flags = int(seg['p_flags'])
            assert va + msize <= len(variant), f'AF5 segment exceeds RAM: {va:#x}+{msize:#x}'
            assert not any(app[va:va + msize]), f'AF5 target region {va:#x}..{va+msize:#x} not empty!'
            assert not any(variant[va:va + msize]), f'AF5 overlaps another patch at {va:#x}!'
            variant[va:va + fsize] = raw_elf[foff:foff + fsize]
            regions.append(dict(address=hex(va), file_bytes=fsize, memory_bytes=msize, flags=flags))

    hooks = []
    for site, old_w, name, is_bl in AF5_HOOKS:
        cur = struct.unpack_from('<I', app, site)[0]
        assert cur == old_w, f'AF5 hook {name} mismatch at {site:#x}: got {cur:#x}, expected {old_w:#x}'
        dest = af5_syms[name]
        insn = encode_bl(site, dest) if is_bl else encode_b(site, dest)
        struct.pack_into('<I', variant, site, insn)
        hooks.append(dict(name=name, site=hex(site), target=hex(dest), old=f'0x{old_w:08X}', new=f'0x{insn:08X}'))

    su_lines = []
    for su in sorted(t.glob('*af5*.su')):
        su_lines.extend(su.read_text(encoding='utf8').strip().splitlines())
    print(f'V2.0 AF5 Sizes: regions={regions}, hooks={[(h["name"], h["site"], h["target"]) for h in hooks]}', flush=True)
    return dict(regions=regions, hooks=hooks, symbols={k: hex(af5_syms[k]) for k in ('af5_plan', 'af5_mask', 'af5_pool', 'af5_step', 'af5_heat', 'af5_confirm', 'state', 'local', 'mask') if k in af5_syms}, stack=su_lines), af5_syms

def patch_v19_crop(t, variant, app):
    # 1. Compile and link crop_rsz.S at 0x0229F8E8
    cc(t, '-marm', '-c', D / 'crop_rsz.S', '-o', 'crop_rsz.o')
    (t / 'crop_rsz.ld').write_text(f'''
rsz_resume_0229f80c = 0x0229F80C;
SECTIONS {{
 .text {RSZ_HOOK_ADDR:#x} : {{ *(.text*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {RSZ_HOOK_LIMIT:#x}, "crop_rsz over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_rsz.ld', '-Wl,-e,crop_rsz_hook', 'crop_rsz.o', '-o', 'crop_rsz.elf')
    with (t / 'crop_rsz.elf').open('rb') as f:
        e = ELFFile(f)
        rsz_code = e.get_section_by_name('.text').data()
    assert len(rsz_code) <= RSZ_HOOK_LIMIT - RSZ_HOOK_ADDR
    assert struct.unpack_from('<I', app, RSZ_BRANCH_ADDR)[0] == RSZ_BRANCH_OLD
    assert struct.unpack_from('<I', app, RSZ_HOOK_ADDR)[0] == 0xE3530001
    variant[RSZ_HOOK_ADDR:RSZ_HOOK_ADDR + len(rsz_code)] = rsz_code
    struct.pack_into('<I', variant, RSZ_BRANCH_ADDR, RSZ_BRANCH_NEW)

    # 2. Compile and link crop_osd.c at 0x03EB8980
    cc(t, '-O2', '-marm', '-fno-stack-protector', '-fstack-usage', '-c', D / 'crop_osd.c', '-o', 'crop_osd.o')
    (t / 'crop_osd.ld').write_text(f'''
osd_is_hidden      = 0x03C4FF8C;
osd_disp_custom_on = 0x03C50B9C;
osd_get_param      = 0x03C2C734;
osd_get_raw_param  = 0x01F395E8;
osd_rect_x         = 0x03C3D194;
osd_rect_y         = 0x03C3D2B4;
osd_rect_w         = 0x03C3D474;
osd_rect_h         = 0x03C3D594;
osd_scale_x        = 0x03C478B8;
osd_scale_y        = 0x03C47914;
osd_prep_line      = 0x03C31A80;
osd_commit         = 0x03BF6160;
SECTIONS {{
 .text {OSD_BODY_ADDR:#x} : {{ *(.text.draw_crop_box) *(.text*) *(.rodata*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {OSD_BODY_LIMIT:#x}, "crop_osd over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_osd.ld', '-Wl,-e,draw_crop_box', 'crop_osd.o', '-o', 'crop_osd.elf')
    with (t / 'crop_osd.elf').open('rb') as f:
        e = ELFFile(f)
        syms = {s.name: int(s['st_value']) for s in e.get_section_by_name('.symtab').iter_symbols() if s.name}
        assert syms['draw_crop_box'] == OSD_BODY_ADDR
        osd_code = e.get_section_by_name('.text').data()
    assert len(osd_code) <= OSD_BODY_LIMIT - OSD_BODY_ADDR
    variant[OSD_BODY_ADDR:OSD_BODY_ADDR + len(osd_code)] = osd_code

    # 3. Install 12-byte entry stubs at all 4 Group-A OSD painters
    for entry_va, wbase in OSD_STUBS:
        assert struct.unpack_from('<I', app, entry_va)[0] == 0xE92D4FF0
        w0 = encode_movw(2, wbase & 0xFFFF)
        w1 = encode_movt(2, (wbase >> 16) & 0xFFFF)
        w2 = encode_b(entry_va + 8, OSD_BODY_ADDR)
        struct.pack_into('<3I', variant, entry_va, w0, w1, w2)

    # 4. Compile and link crop_fn.S (1-Click DOF Preview Fn Cycler)
    cc(t, '-marm', '-c', D / 'crop_fn.S', '-o', 'crop_fn.o')
    (t / 'crop_fn.ld').write_text(f'''
backup_get_01021470   = 0x01021470;
backup_set_01021450   = 0x01021450;
fn_redraw_020df320    = 0x020DF320;
fn_noop_020df328      = 0x020DF328;
can_exec_ret_020e2718 = 0x020E2718;
SECTIONS {{
 .fn_tail  {FN_TAIL_ADDR:#x}  : {{ *(.text.crop_fn_tail) }}
 .fn_main  {FN_MAIN_ADDR:#x}  : {{ *(.text.crop_fn_main) }}
 .fn_allow {FN_ALLOW_ADDR:#x} : {{ *(.text.crop_fn_allow) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(ADDR(.fn_tail)  + SIZEOF(.fn_tail)  <= {FN_TAIL_LIMIT:#x},  "crop_fn_tail over budget")
 ASSERT(ADDR(.fn_main)  + SIZEOF(.fn_main)  <= {FN_MAIN_LIMIT:#x},  "crop_fn_main over budget")
 ASSERT(ADDR(.fn_allow) + SIZEOF(.fn_allow) <= {FN_ALLOW_LIMIT:#x}, "crop_fn_allow over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_fn.ld', '-Wl,-e,crop_fn_cycle', 'crop_fn.o', '-o', 'crop_fn.elf')
    with (t / 'crop_fn.elf').open('rb') as f:
        e = ELFFile(f)
        fn_tail  = e.get_section_by_name('.fn_tail').data()
        fn_main  = e.get_section_by_name('.fn_main').data()
        fn_allow = e.get_section_by_name('.fn_allow').data()
    assert struct.unpack_from('<I', app, FN_TAIL_ADDR)[0] == 0xE92D4800
    assert struct.unpack_from('<I', app, FN_MAIN_ADDR)[0] == 0xEBFF4DE4
    assert struct.unpack_from('<I', app, FN_ALLOW_ADDR)[0] == 0xE3073EB8
    variant[FN_TAIL_ADDR:FN_TAIL_ADDR + len(fn_tail)] = fn_tail
    variant[FN_MAIN_ADDR:FN_MAIN_ADDR + len(fn_main)] = fn_main
    variant[FN_ALLOW_ADDR:FN_ALLOW_ADDR + len(fn_allow)] = fn_allow

    # 5. Compile and link crop_postview.c
    cc(t, '-O2', '-marm', '-fno-stack-protector', '-fstack-usage', '-c', D / 'crop_postview.c', '-o', 'crop_postview.o')
    (t / 'crop_postview.ld').write_text(f'''
sem_lock_02311fa8   = 0x02311FA8;
sem_unlock_02311fb8 = 0x02311FB8;
res_alloc_022937a0  = 0x022937A0;
res_free_022927c0   = 0x022927C0;
rsz_disp_022a0b1c   = 0x022A0B1C;
SECTIONS {{
 .text {POSTVIEW_BODY_ADDR:#x} : {{ *(.text.crop_postview_tramp) *(.text.crop_postview_body) *(.text*) *(.rodata*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {POSTVIEW_BODY_LIMIT:#x}, "crop_postview over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_postview.ld', '-Wl,-e,crop_postview_tramp', 'crop_postview.o', '-o', 'crop_postview.elf')
    with (t / 'crop_postview.elf').open('rb') as f:
        e = ELFFile(f)
        pv_symtab = list(e.get_section_by_name('.symtab').iter_symbols())
        assert not [s.name for s in pv_symtab if s.name and s['st_shndx'] == 'SHN_UNDEF']
        pv_syms = {s.name: int(s['st_value']) for s in pv_symtab if s.name}
        assert pv_syms['crop_postview_tramp'] == POSTVIEW_BODY_ADDR
        pv_code = e.get_section_by_name('.text').data()
    assert len(pv_code) <= POSTVIEW_BODY_LIMIT - POSTVIEW_BODY_ADDR
    assert struct.unpack_from('<I', app, POSTVIEW_HOOK_ADDR)[0] == POSTVIEW_HOOK_OLD
    variant[POSTVIEW_BODY_ADDR:POSTVIEW_BODY_ADDR + len(pv_code)] = pv_code
    struct.pack_into('<I', variant, POSTVIEW_HOOK_ADDR, encode_bl(POSTVIEW_HOOK_ADDR, POSTVIEW_BODY_ADDR))

    # 6. Compile and link clarity_softglow.c
    cc(t, '-O2', '-marm', '-fno-stack-protector', '-fstack-usage', '-c', D / 'clarity_softglow.c', '-o', 'clarity_softglow.o')
    (t / 'clarity_softglow.ld').write_text(f'''
clarity_synth_022ba358 = 0x022BA358;
SECTIONS {{
 .text {SOFTGLOW_BODY_ADDR:#x} : {{ *(.text.clarity_softglow_tramp) *(.text.clarity_softglow_body) *(.text*) *(.rodata*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {SOFTGLOW_BODY_LIMIT:#x}, "clarity_softglow over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,clarity_softglow.ld', '-Wl,-e,clarity_softglow_tramp', 'clarity_softglow.o', '-o', 'clarity_softglow.elf')
    with (t / 'clarity_softglow.elf').open('rb') as f:
        e = ELFFile(f)
        sg_symtab = list(e.get_section_by_name('.symtab').iter_symbols())
        assert not [s.name for s in sg_symtab if s.name and s['st_shndx'] == 'SHN_UNDEF']
        sg_syms = {s.name: int(s['st_value']) for s in sg_symtab if s.name}
        assert sg_syms['clarity_softglow_tramp'] == SOFTGLOW_BODY_ADDR
        sg_code = e.get_section_by_name('.text').data()
    assert len(sg_code) <= SOFTGLOW_BODY_LIMIT - SOFTGLOW_BODY_ADDR
    assert struct.unpack_from('<I', app, SOFTGLOW_HOOK_ADDR)[0] == SOFTGLOW_HOOK_OLD
    variant[SOFTGLOW_BODY_ADDR:SOFTGLOW_BODY_ADDR + len(sg_code)] = sg_code
    struct.pack_into('<I', variant, SOFTGLOW_HOOK_ADDR, encode_bl(SOFTGLOW_HOOK_ADDR, SOFTGLOW_BODY_ADDR))

    osd_su = (t / 'crop_osd.su').read_text().strip()
    pv_su  = (t / 'crop_postview.su').read_text().strip().replace('\n', '; ')
    sg_su  = (t / 'clarity_softglow.su').read_text().strip().replace('\n', '; ')
    print(f'V2.0 Crop+SoftGlow Sizes: rsz={len(rsz_code)}/{RSZ_HOOK_LIMIT-RSZ_HOOK_ADDR} B, osd={len(osd_code)}/{OSD_BODY_LIMIT-OSD_BODY_ADDR} B, fn={len(fn_main)}+{len(fn_tail)}+{len(fn_allow)} B, pv={len(pv_code)}/{POSTVIEW_BODY_LIMIT-POSTVIEW_BODY_ADDR} B, sg={len(sg_code)}/{SOFTGLOW_BODY_LIMIT-SOFTGLOW_BODY_ADDR} B', flush=True)
    return dict(
        rsz_hook=dict(addr=hex(RSZ_HOOK_ADDR), size=len(rsz_code), budget=RSZ_HOOK_LIMIT - RSZ_HOOK_ADDR,
                      branch=hex(RSZ_BRANCH_ADDR), sha256=sha(rsz_code)),
        osd_box=dict(addr=hex(OSD_BODY_ADDR), size=len(osd_code), budget=OSD_BODY_LIMIT - OSD_BODY_ADDR,
                     stubs=[dict(entry=hex(a), widget_base=hex(w)) for a, w in OSD_STUBS],
                     sha256=sha(osd_code), stack=osd_su),
        fn_cycler=dict(fn_item='UI_FUNC_SET_DOF (景深预览, id=5)',
                       main=dict(addr=hex(FN_MAIN_ADDR), size=len(fn_main)),
                       tail=dict(addr=hex(FN_TAIL_ADDR), size=len(fn_tail)),
                       allow=dict(addr=hex(FN_ALLOW_ADDR), size=len(fn_allow))),
        postview_crop=dict(addr=hex(POSTVIEW_BODY_ADDR), size=len(pv_code), budget=POSTVIEW_BODY_LIMIT - POSTVIEW_BODY_ADDR,
                           hook=hex(POSTVIEW_HOOK_ADDR), sha256=sha(pv_code), stack=pv_su),
        clarity_softglow=dict(addr=hex(SOFTGLOW_BODY_ADDR), size=len(sg_code), budget=SOFTGLOW_BODY_LIMIT - SOFTGLOW_BODY_ADDR,
                              hook=hex(SOFTGLOW_HOOK_ADDR), sha256=sha(sg_code), stack=sg_su,
                              modes={'clarity_-4': 'Black Pro-Mist 1/2', 'clarity_-5': 'Classic Soft Focus'}),
    )

def module(t, name, files, addr, end, entry, layout, extra=''):
    (t / 'unit.ld').write_text(f'''
PHDRS {{ code PT_LOAD FLAGS(5); data PT_LOAD FLAGS(6); }}
SECTIONS {{
 {extra}
 .text {addr:#x} : {{ {layout} }} :code
 .bss (NOLOAD) : ALIGN({4096 if extra else 16}) {{ *(.bss*) *(COMMON) }} :data
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(ADDR(.bss)+SIZEOF(.bss)<={end:#x},"module over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,unit.ld', '-Wl,-e,' + entry, *files, '-o', name + '.elf')
    with (t / (name + '.elf')).open('rb') as f:
        e = ELFFile(f)
        symbols = {s.name: int(s['st_value']) for s in e.get_section_by_name('.symtab').iter_symbols() if s.name}
        assert not any(s.name and s['st_shndx'] == 'SHN_UNDEF' for s in e.get_section_by_name('.symtab').iter_symbols())
        assert all(not a['sh_size'] or not (a['sh_flags'] & 2) or a.name in ('.text', '.bss', '.retry') for a in e.iter_sections())
        assert symbols[entry] == addr
        data = e.get_section_by_name('.text').data()
        bss = e.get_section_by_name('.bss')
        assert addr + len(data) <= end and (not bss or bss['sh_addr'] + bss['sh_size'] <= end)
        if extra:
            return bytearray(data), symbols, int(bss['sh_size']), e.get_section_by_name('.retry').data()
        return bytearray(data), symbols, int(bss['sh_size']) if bss else 0

def compact_net(t):
    w = (D / 'weights_v14.h').read_text(encoding='ascii')
    bias = next(l for l in w.splitlines() if ' bias[' in l)
    orig = [int(q) for q in re.findall(r'-?\d+', bias.partition('{')[2])]
    values = [((v + 32768) % 65536) - 32768 for v in orig]
    deltas = [(i, orig[i] - values[i]) for i in range(len(orig)) if orig[i] != values[i]]
    assert len(values) == 134 and all(d % 65536 == 0 for _, d in deltas)
    layers = next(l for l in w.splitlines() if ' layers[' in l)
    fields = list(map(int, re.findall(r'\d+', layers.partition('{')[2])))
    assert len(fields) == 66 and all(v <= (65535 if j % 6 == 0 else 255) for j, v in enumerate(fields))
    w = w.replace(bias, '__attribute__((section(".shift_table"))) static const short bias[] = {' + ','.join(map(str, values)) + '};')
    w = w.replace('static const Layer layers[]', '__attribute__((section(".shift_table"))) static const Layer layers[]')
    fixes = ''.join(f'if(i=={i}u)v+={d};' for i, d in deltas)
    w += f'\nstatic inline int bias_at(unsigned i){{int v=bias[i];{fixes}return v;}}\n'
    tiny = (A / 'af42-lite-r2/tiny.inc').read_text()
    assert tiny.count('bias[offset+o]') == 3
    tiny = tiny.replace('u32 start,offset;u8 co', 'u16 start;u8 offset,co').replace('bias[offset+o]', 'bias_at(offset+o)')
    model = (D / 'single_v15.c').read_text(encoding='utf8').replace('#include "../af42-lite-r2/tiny.inc"', tiny.replace('#include "weights.h"', w))
    (t / 'joined.c').write_text(model + '\n#include "advisory.c"\n', encoding='utf8')

def build(app):
    assert '18.0.4' in subprocess.check_output([TOOL, '--version']).decode()
    spec = (SRC / 'scripts/eye_v25.py').read_text(encoding='utf8')
    regions = {n: (int(a, 0), int(b, 0), fn) for n, a, b, fn in re.findall(r"\('(native_eye_\w+)', (0x[\dA-Fa-f]+), (0x[\dA-Fa-f]+), '(\w+)'\)", spec)}
    start, end, entry = regions['native_eye_flow']
    retry, limit, main = regions['native_eye_window36']
    assert start == abi.SAMPLE and retry == abi.RESCUE and end - start == 16384 and limit - retry == 1024
    snapshot = read(SRC / 'assets/v25/baseline.json')
    active = [(m['name'], r) for m in snapshot['modules'] for r in m.get('regions', []) if r['address'] < end and r['address'] + r['memory_bytes'] > start]
    assert len(active) == 1 and active[0][0] == 'native-eye-resample'
    assert active[0][1]['address'] == start and active[0][1]['memory_bytes'] == end - start
    src = (EYE / 'native_eye_window36.c').read_text(encoding='utf8')
    old = '    d342_report(entry,1,before,d342_slots(output));'
    assert src.count(old) == 1
    call = '    r2_note(descriptor,image,width,height,output,seeds,entry,original_status,roll,(EyeCheck)EYE_SEARCH);'
    prototype = 'typedef int (*EyeCheck)(void *,const void *,u32,u32,u32,const void *,u32,u32);\nextern void r2_note(const u8 *,const u8 *,u32,u32,u16 *,const u16 *,u32,u32,u32,EyeCheck);'
    updated = src.replace(old, old + '\n' + call).replace('#include "d342_retry.h"', '#include "d342_retry.h"\n' + prototype)
    cancel = re.search(r'#define EYE_CANCEL (0x[0-9a-fA-F]+)', (EYE / 'native_eye_flow.c').read_text(encoding='utf8'))[1]
    with tempfile.TemporaryDirectory(prefix='r2-v20-') as path:
        t = Path(path)
        (t / 'trial.c').write_text(updated, encoding='utf8')
        for file, obj in [(EYE / 'native_eye_flow.c', 'flow.o'), (EYE / 'native_eye_window36.c', 'retry.o')]:
            cc(t, '-O2', '-marm', '-fstack-usage', '-c', file, '-o', obj)
        cc(t, '-Oz', '-marm', '-fstack-usage', '-c', t / 'trial.c', '-o', 'trial.o')
        compact_net(t)
        for file, obj in [(t / 'joined.c', 'net.o')]:
            cc(t, '-Oz', '-mthumb', '-fno-vectorize', '-fno-slp-vectorize', '-DEYE_CANCEL=' + cancel,
               '-I', D, '-fno-stack-protector', '-fstack-usage', '-c', file, '-o', obj)
        baseline = '*(.text*) *(.rodata*) *(.data*) *(.bss*)'
        before, _, _ = module(t, 'before', ['retry.o'], retry, limit, main, baseline)
        assert len(before) == read(ORIG / 'D34.2-R-verified.json')['bytes'] and before == app[retry:retry + len(before)]
        layout = 'flow.o(.text*) flow.o(.rodata*) flow.o(.data*) flow.o(.bss*)'
        native, fn, _ = module(t, 'flow', ['flow.o'], start, end, entry, layout)
        weight = bytes.fromhex(read(SRC / 'configs/eye-ranker.json')['binary_hex'])
        offset = fn['gfx_eye_rank_model'] - start
        assert offset + len(weight) <= len(native)
        native[offset:offset + len(weight)] = weight
        assert native == app[start:start + len(native)] and not any(app[start + len(native):end])
        flow, sy, bss, after = module(t, 'combined', ['trial.o', 'flow.o', 'net.o'], start, end, entry, layout +
                ' FILL(0x00000000); . = ALIGN(4096); *(.text*) *(.rodata*) *(.data*)',
                f'.retry {retry:#x} : {{ trial.o(.text*) trial.o(.rodata*) trial.o(.data*) net.o(.shift_table) }} :code')
        print(f'V2.0 R2-V1.6 Sizes: flow={len(flow)}/12288 (spare={12288-len(flow)}), retry={len(after)}/1024 (spare={1024-len(after)}), bss={bss}/4096', flush=True)
        assert len(flow) <= 12288 and bss <= 4096
        assert all(sy[k] == v for k, v in fn.items() if k.startswith('gfx_'))
        flow[offset:offset + len(weight)] = weight
        assert flow[:len(native)] == native
        assert sy['work'] >= start + len(flow) and sy['work'] + bss <= end
        assert sy['r2_note'] & 1 and sy['single'] & 1
        assert sy[main] == retry and len(after) <= limit - retry and sy['work'] == start + 12288
        assert flow[len(native):4096] == bytes(4096 - len(native))
        assert not any(app[retry + len(before):limit])
        stacks = {}
        for s in t.glob('*.su'):
            for line in s.read_text().splitlines():
                name, n, kind = line.split('\t')
                stacks[s.stem + '.' + name.split(':')[-1]] = [int(n), kind]
        variant = bytearray(app)
        variant[retry:limit] = after.ljust(limit - retry, b'\0')
        variant[start:start + len(flow)] = flow
        assert variant[start:start + 4096] == app[start:start + 4096]
        assert variant[limit:start] == app[limit:start]
        face_patches = patch_v34_face(variant, app)
        af5_patches, af5_syms = patch_v20_af5(t, variant, app)
        crop_patches = patch_v19_crop(t, variant, app)
        sy.update({f'af5_{k}' if not k.startswith('af5_') else k: v for k, v in af5_syms.items()})
        info = dict(
            compiler='clang 18.0.4', app=sha(app), candidate=sha(variant),
            original_retry=len(before), retry_size=len(after), retry_capacity=limit - retry,
            original_flow=len(native), flow_budget=end - start,
            code_including_original=len(flow), work_bytes=bss, aligned_spare=end - sy['work'] - bss,
            original_sampling_and_ranking_identical=True,
            face_patches=face_patches,
            af5_patches=af5_patches,
            crop_patches=crop_patches,
            stack=stacks,
        )
        save('composition.json', info)
        return variant, sy

if __name__ == '__main__':
    app = decoded(True)
    test, sy = build(app)
    print({k: v for k, v in read(D / 'composition.json').items() if k != 'stack'})
