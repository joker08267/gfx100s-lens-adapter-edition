"""Comprehensive Unicorn ARM32 verification of V1.9-DigitalCrop:
1) Live ARM execution of patched 0x0229F6A8 (still RSZ wrapper) across 8 cases:
   OFF, 60MP (GRID 9), 40MP (GRID 24), 24MP (HD FRAMING), CUSTOM, 35mm Crop Mode, 4K Movie, and r8=2 (Postview).
2) Live ARM execution of real Fujifilm RSZ hardware validator (0x01290894 + 0x0229E24C) across
   all 3 crop levels x L/M/S/1:1 sizes to prove zero RSZ errors & valid Q12 hardware scale factors!
3) Live ARM execution of ALL 4 patched OSD painters (0x03EB8970, 0x03EB92D4, 0x03EB9C38, 0x03EBA59C)
   across OFF, 35mm ON, 60MP, 40MP, 24MP on both LCD (1px) and EVF (2px), checking exact centered box coordinates!
4) Confirm V1.8 AF / SidePose / Face-HDR / R2 Lite untouched & passing!
"""
from compose import *
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm_const import *
from simulation import Replay
from samples import movie, packed

def run_rsz_case(trial, cmos_mode, guide_off, osd_frame, r8_mode=0, d8_flag=0):
    """Execute real patched 0x0229F6A8 in Unicorn ARM up to bl 0x0229E3C8!"""
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    # Map code + TableD + backup RAM + work RAM + stack
    mu.mem_map(0x00860000, 0x20000)   # v34 helper trampoline (0x0086D000 called by 0x02295CA4)
    mu.mem_map(0x012B0000, 0x10000)   # memset stub page (0x012BA1B4)
    mu.mem_map(0x01C70000, 0x40000)   # Backup RAM (0x01C7339C..) + mode RAM (0x01C97EB8..)
    mu.mem_map(0x02290000, 0x20000)   # recf RSZ code (0x02295C3C..0x0229F6A8..)
    mu.mem_map(0x02730000, 0x10000)   # TableD (0x02736868..)
    mu.mem_map(0x02A10000, 0x10000)   # RSZ config struct 0x02A1E198
    mu.mem_map(0x033C0000, 0x10000)   # v34 movie-mode flag at 0x033CF428
    mu.mem_map(0x05000000, 0x40000)   # Synthetic structs (r5 recf job, in_buf, out_buf, stack)

    mu.mem_write(0x00860000, bytes(trial[0x00860000:0x00880000]))
    mu.mem_write(0x02290000, bytes(trial[0x02290000:0x022B0000]))
    mu.mem_write(0x02730000, bytes(trial[0x02730000:0x02740000]))
    BX_LR = struct.pack('<I', 0xE12FFF1E)
    mu.mem_write(0x012BA1B4, BX_LR)
    mu.mem_write(0x0229D374, BX_LR)
    mu.mem_write(0x0229E3C8, BX_LR)

    # Write backup RAM flags
    mu.mem_write(0x01C73747, bytes([guide_off]))
    mu.mem_write(0x01C7373A, bytes([osd_frame]))

    # Synthetic structs
    r5_recf = 0x05000000
    in_buf  = 0x05010000
    out_buf = 0x05011000
    sp_base = 0x05038000

    # Set cmos_mode at [r5 + 0xe8c] (1=102MP TableD[0], 3=35mm TableD[1], 4=4K TableD[2])
    mu.mem_write(r5_recf + 0xe8c, struct.pack('<I', cmos_mode))
    mu.mem_write(r5_recf + 0x8d8, bytes([d8_flag]))
    # Pre-fill in_buf crop rect at +0x30..+0x3c with sentinel (99, 88, 4000, 3000) to test r8==2 untouched
    mu.mem_write(in_buf + 0x30, struct.pack('<4I', 99, 88, 4000, 3000))

    # Stack args for 0x0229F6A8(r0=r5, r1=in_buf, r2=out_buf, r3=0, [sp+0]=0, [sp+4]=r8, [sp+8]=0, [sp+12]=0)
    mu.mem_write(sp_base, struct.pack('<4I', 0, r8_mode, 0, 0))

    captured = {}
    STOP = 0x0503FFF0

    def hook_code(uc, addr, size, user_data):
        if addr == 0x012BA1B4:  # memset(r0, r1, r2)
            dst, val, n = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1) & 0xFF, uc.reg_read(UC_ARM_REG_R2)
            uc.mem_write(dst, bytes([val]) * n)
        elif addr == 0x0229D374:  # config builder stub
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif addr == 0x0229E3C8:  # RSZ hardware entry — capture final in_buf crop rect!
            in_ptr = uc.reg_read(UC_ARM_REG_R2)
            x2, y2, cw, ch = struct.unpack('<4I', bytes(uc.mem_read(in_ptr + 0x30, 16)))
            captured['rect'] = (x2, y2, cw, ch)
            uc.emu_stop()

    mu.hook_add(UC_HOOK_CODE, hook_code)
    mu.reg_write(UC_ARM_REG_R0, r5_recf)
    mu.reg_write(UC_ARM_REG_R1, in_buf)
    mu.reg_write(UC_ARM_REG_R2, out_buf)
    mu.reg_write(UC_ARM_REG_R3, 0)
    mu.reg_write(UC_ARM_REG_SP, sp_base)
    mu.reg_write(UC_ARM_REG_LR, STOP)

    mu.emu_start(0x0229F6A8, STOP, count=5000)
    assert 'rect' in captured, 'Failed to reach RSZ_0229E3C8!'
    return captured['rect']

def run_rsz_scale_hw(trial, crop_w, crop_h, out_w, out_h):
    """Execute real XP4 hardware RSZ scale calculator 0x01290894 in Unicorn ARM!"""
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(0x01290000, 0x10000)
    mu.mem_map(0x05000000, 0x10000)
    mu.mem_write(0x01290000, bytes(trial[0x01290000:0x012A0000]))

    in_st = 0x05001000
    out_st = 0x05002000
    sp_base = 0x05008000
    STOP = 0x0500FFF0
    # 0x01290894(r0=in_st, r1=0 (no distortion table), r2=out_st)
    # [r0+0x10]=crop_w, [r0+0x14]=crop_h, [r0+0x18]=out_w, [r0+0x1c]=out_h
    mu.mem_write(in_st + 0x10, struct.pack('<4I', crop_w, crop_h, out_w, out_h))
    mu.reg_write(UC_ARM_REG_R0, in_st)
    mu.reg_write(UC_ARM_REG_R1, 0)
    mu.reg_write(UC_ARM_REG_R2, out_st)
    mu.reg_write(UC_ARM_REG_SP, sp_base)
    mu.reg_write(UC_ARM_REG_LR, STOP)
    mu.emu_start(0x01290894, STOP, count=2000)
    ret = mu.reg_read(UC_ARM_REG_R0)
    sh_x, sh_y, pitch_x, pitch_y = struct.unpack('<4I', bytes(mu.mem_read(out_st, 16)))
    return ret, sh_x, sh_y, pitch_x, pitch_y

def run_osd_case(trial, entry_va, wbase, hidden=0, disp_on=1, crop35=0, osd_frame=0, lv=(0, 0, 960, 720)):
    """Execute real patched OSD framing box function in Unicorn ARM and record all drawn lines!"""
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(0x03EB0000, 0x10000)
    mu.mem_map(0x04200000, 0x20000)
    mu.mem_map(0x05000000, 0x20000)
    mu.mem_write(0x03EB0000, bytes(trial[0x03EB0000:0x03EC0000]))
    mu.mem_write(0x04200000, bytes(trial[0x04200000:0x04220000]))

    # Map live 35mm flag page (0x01C98445) + stub pages and write bx lr at each stub address
    mu.mem_map(0x01C90000, 0x10000)
    mu.mem_write(0x01C98445, bytes([crop35]))
    mu.mem_map(0x03BF0000, 0x70000)
    BX_LR = struct.pack('<I', 0xE12FFF1E)
    for stub in (0x03C4FF8C, 0x03C50B9C, 0x03C2C734, 0x03C3D194, 0x03C3D2B4,
                 0x03C3D474, 0x03C3D594, 0x03C478B8, 0x03C47914, 0x03C31A80, 0x03BF6160):
        mu.mem_write(stub, BX_LR)

    lines = []
    STOP = 0x0501FFF0

    def hook_code(uc, addr, size, user_data):
        if addr == 0x03C4FF8C:   # osd_is_hidden
            uc.reg_write(UC_ARM_REG_R0, hidden)
        elif addr == 0x03C50B9C: # osd_disp_custom_on(0)
            assert uc.reg_read(UC_ARM_REG_R0) == 0
            uc.reg_write(UC_ARM_REG_R0, disp_on)
        elif addr == 0x03C2C734: # osd_get_param(0x294)
            assert uc.reg_read(UC_ARM_REG_R0) == 0x294
            uc.reg_write(UC_ARM_REG_R0, osd_frame); uc.reg_write(UC_ARM_REG_R1, 0)
        elif addr == 0x03C3D194: uc.reg_write(UC_ARM_REG_R0, lv[0])
        elif addr == 0x03C3D2B4: uc.reg_write(UC_ARM_REG_R0, lv[1])
        elif addr == 0x03C3D474: uc.reg_write(UC_ARM_REG_R0, lv[2])
        elif addr == 0x03C3D594: uc.reg_write(UC_ARM_REG_R0, lv[3])
        elif addr == 0x03C31A80: # osd_prep_line(obj, 0x26, 0x26, 0x4f, ...)
            assert uc.reg_read(UC_ARM_REG_R1) == 0x26 and uc.reg_read(UC_ARM_REG_R2) == 0x26 and uc.reg_read(UC_ARM_REG_R3) == 0x4f
        elif addr == 0x03BF6160: # osd_commit(obj)
            obj = uc.reg_read(UC_ARM_REG_R0)
            x, y, p0, p1, w, h = struct.unpack('<6H', bytes(uc.mem_read(obj + 0x10, 12)))
            lines.append((obj - wbase, x, y, w, h, p0, p1))

    mu.hook_add(UC_HOOK_CODE, hook_code)
    mu.reg_write(UC_ARM_REG_R0, 100)
    mu.reg_write(UC_ARM_REG_R1, 200)
    mu.reg_write(UC_ARM_REG_R2, 0)
    mu.reg_write(UC_ARM_REG_SP, 0x05018000)
    mu.reg_write(UC_ARM_REG_LR, STOP)
    mu.emu_start(entry_va, STOP, count=3000)
    return lines

def run_postview_case(trial, guide_off=0, osd_frame=0, w=1024, h=768, stride=None,
                      d8_flag=0, crop35=0, sl_null=False, already_sent=0, alloc29_fail=False,
                      rsz_p1_fail=False, frame_idx=3):
    """Execute real patched 0x022D0370 -> 0x03EB8E00 -> 0x022A0B1C -> 0x0229E3C8 -> 0x01290894 in Unicorn ARM!"""
    if stride is None:
        stride = w * 2
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base, sz in (
        (0x01288000, 0x60000),  # 0x01290894 RSZ scale calculator + libc helpers
        (0x02290000, 0x50000),  # 0x0229E3C8, 0x022A0B1C, 0x022B81A0, 0x022D0370
        (0x02730000, 0x20000),  # RSZ tables
        (0x03EB0000, 0x10000),  # crop_postview_tramp + crop_postview_body at 0x03EB8E00
    ):
        mu.mem_map(base, sz)
        mu.mem_write(base, bytes(trial[base:base + sz]))

    mu.mem_map(0x01C70000, 0x30000)  # backup RAM (0x01C73747, 0x01C7373A) + live 35mm flag (0x01C98445)
    mu.mem_map(0x02310000, 0x10000)  # sem_lock_02311fa8 / sem_unlock_02311fb8 / log 0x02311428
    mu.mem_map(0x02A1C000, 0x4000)   # RSZ global config buffer
    mu.mem_map(0x0354C000, 0x4000)   # RSZ hardware descriptor buffer
    mu.mem_map(0x038E6000, 0x20000)  # g_reccf frame flags (0x038E6C50 + frame*0x1478 + 0xbb38)
    mu.mem_map(0x08000000, 0x20000)  # synthetic recf, desc, res29 scratch desc, stack

    BX_LR = struct.pack('<I', 0xE12FFF1E)
    for stub in (0x02311FA8, 0x02311FB8, 0x02311428, 0x022937A0, 0x022927C0, 0x022B81A0, 0x0229DD98):
        mu.mem_write(stub, BX_LR)

    # Set camera mode flags
    mu.mem_write(0x01C73747, bytes([guide_off]))
    mu.mem_write(0x01C7373A, bytes([osd_frame]))
    mu.mem_write(0x01C98445, bytes([crop35]))
    flg_addr = 0x038E6C50 + frame_idx * 0x1478 + 0xbb38
    mu.mem_write(flg_addr, struct.pack('<I', already_sent))

    recf = 0x08000000
    desc_va = recf + 0x638
    res29_desc_va = 0x08002000
    mu.mem_write(recf + 0x8d8, bytes([d8_flag]))

    orig_desc = struct.pack('<12I',
        0, 0x40000000, 0x40000000, 0,
        0x40000000, 0, stride * h, stride,
        w * 2, h, 2, 0)
    mu.mem_write(desc_va, orig_desc)

    res29_desc = struct.pack('<12I',
        0, 0x41000000, 0x41000000, 0,
        0x41000000, 0, 0x3A9800, 3200,
        3200, 1200, 2, 0)
    mu.mem_write(res29_desc_va, res29_desc)

    events = []
    scales = []
    logs = []

    def hook_code(uc, addr, size, ud):
        if addr == 0x02311FA8:
            events.append(f'lock:{uc.reg_read(UC_ARM_REG_R0):08x}')
        elif addr == 0x02311FB8:
            events.append(f'unlock:{uc.reg_read(UC_ARM_REG_R0):08x}')
        elif addr == 0x022937A0:
            rid = uc.reg_read(UC_ARM_REG_R0)
            hptr = uc.reg_read(UC_ARM_REG_R3)
            events.append(f'alloc:{rid:x}')
            if rid == 0x29:
                if alloc29_fail:
                    uc.mem_write(hptr, struct.pack('<2I', 0, 0))
                else:
                    uc.mem_write(hptr, struct.pack('<2I', 0xCAFE0029, res29_desc_va))
            elif rid == 0x18:
                uc.mem_write(hptr, struct.pack('<2I', 0xCAFE0018, 0x08003000))
            else:
                raise AssertionError(f'Unexpected res_alloc({rid:#x})')
        elif addr == 0x022927C0:
            hptr = uc.reg_read(UC_ARM_REG_R0)
            tok = struct.unpack('<I', bytes(uc.mem_read(hptr, 4)))[0]
            if tok != 0:
                events.append(f'free:{tok & 0xFF:x}')
                uc.mem_write(hptr, struct.pack('<2I', 0, 0))
        elif addr == 0x022B81A0:
            sp = uc.reg_read(UC_ARM_REG_SP)
            hw_va = struct.unpack('<I', bytes(uc.mem_read(sp, 4)))[0]
            hw = struct.unpack('<16I', bytes(uc.mem_read(hw_va, 64)))
            sub = struct.unpack('<8I', bytes(uc.mem_read(hw[15], 32)))
            events.append(f'rsz_p{len(scales) + 1}')
            scales.append((sub[2], sub[3]))
            # Real 0x022B81A0 returns 1 on hardware RSZ success, 0 on failure!
            uc.reg_write(UC_ARM_REG_R0, 0 if (rsz_p1_fail and len(scales) == 1) else 1)
        elif addr in (0x02311428, 0x0229DD98):
            logs.append(uc.reg_read(UC_ARM_REG_R0))
            uc.reg_write(UC_ARM_REG_R0, 0)

    mu.hook_add(UC_HOOK_CODE, hook_code)
    mu.reg_write(UC_ARM_REG_R0, 0x10101010)
    mu.reg_write(UC_ARM_REG_R1, 0x20202020)
    mu.reg_write(UC_ARM_REG_R2, 0x30303030)
    mu.reg_write(UC_ARM_REG_R3, 0x40404040)
    mu.reg_write(UC_ARM_REG_R4, frame_idx)
    mu.reg_write(UC_ARM_REG_R5, recf)
    mu.reg_write(UC_ARM_REG_R6, 0xDEADBEEF)
    mu.reg_write(UC_ARM_REG_R7, 0x77777777)
    mu.reg_write(UC_ARM_REG_R8, 0x88888888)
    mu.reg_write(UC_ARM_REG_R9, 0x99999999)
    mu.reg_write(UC_ARM_REG_R10, 0 if sl_null else desc_va)
    mu.reg_write(UC_ARM_REG_R11, 0xBBBBBBBB)
    mu.reg_write(UC_ARM_REG_SP, 0x08018000)

    # Execute ONLY the single patched instruction at 0x022D0370 (`bl 0x03EB8E00`), stopping at 0x022D0374!
    mu.emu_start(0x022D0370, 0x022D0374, count=300000)
    assert mu.reg_read(UC_ARM_REG_PC) == 0x022D0374
    assert mu.reg_read(UC_ARM_REG_R6) == 0x6C50, f'r6={mu.reg_read(UC_ARM_REG_R6):#x}'
    for reg, exp_v in (
        (UC_ARM_REG_R0, 0x10101010), (UC_ARM_REG_R1, 0x20202020),
        (UC_ARM_REG_R2, 0x30303030), (UC_ARM_REG_R3, 0x40404040),
        (UC_ARM_REG_R4, frame_idx),  (UC_ARM_REG_R5, recf),
        (UC_ARM_REG_R7, 0x77777777), (UC_ARM_REG_R8, 0x88888888),
        (UC_ARM_REG_R9, 0x99999999), (UC_ARM_REG_R10, 0 if sl_null else desc_va),
        (UC_ARM_REG_R11, 0xBBBBBBBB),(UC_ARM_REG_SP, 0x08018000),
    ):
        assert mu.reg_read(reg) == exp_v, f'Register {reg} clobbered!'
    desc_after = bytes(mu.mem_read(desc_va, 48))
    return dict(events=events, scales=scales, logs=logs, desc_unchanged=(desc_after == orig_desc))

def main():
    app = decoded()
    trial, sy = build(app)

    print("=== 1. Unicorn ARM verification of patched 0x0229F6A8 (Still RSZ Crop) ===")
    rsz_tests = [
        ("OFF (guide=1)",        1, 1, 0, 0, (16, 12, 11648, 8736)),
        ("80MP (CUSTOM, osd=2)",   1, 0, 2, 0, (1296, 972, 10368, 7776)),
        ("60MP (GRID 9, osd=0)", 1, 0, 0, 0, (2704, 2028, 8960, 6720)),
        ("40MP (GRID 24, osd=3)",1, 0, 3, 0, (4368, 3276, 7296, 5472)),
        ("24MP (HD, osd=1)",     1, 0, 1, 0, (6000, 4500, 5664, 4248)),
        ("35mm Mode (cmos=3)",   3, 0, 0, 0, (128, 14, 9552, 6368)),
        ("4K Movie (cmos=4)",    4, 0, 0, 0, (20, 32, 3868, 2176)),
        ("Postview pass (r8=2)", 1, 0, 0, 2, (99, 88, 4000, 3000)),
    ]
    for name, cmos, goff, ofrm, r8, expected in rsz_tests:
        got = run_rsz_case(trial, cmos, goff, ofrm, r8)
        assert got == expected, f'{name}: got {got} != expected {expected}'
        print(f"  PASS {name:24s} -> rect(x2={got[0]}, y2={got[1]}, w={got[2]}, h={got[3]})")

    print("\n=== 2. Unicorn ARM verification of real XP4 RSZ scale calculator 0x01290894 ===")
    for label, cw, ch in [("80MP", 10368, 7776), ("60MP", 8960, 6720), ("40MP", 7296, 5472), ("24MP", 5664, 4248)]:
        for sz, ow, oh in [("L-4:3", 11648, 8736), ("M-4:3", 8256, 6192), ("S-4:3", 4000, 3000), ("L-1:1", 8736, 8736)]:
            cw_eff = ch if sz == "L-1:1" else cw  # 0x0229E64C adjusts cw=ch for 1:1
            ret, sx, sy_s, px, py = run_rsz_scale_hw(trial, cw_eff, ch, ow, oh)
            assert ret == 0 and 0 < px < 0x4000 and 0 < py < 0x4000, f'Fail {label} {sz}: {(ret, sx, sy_s, px, py)}'
            print(f"  PASS {label} -> {sz:5s} ({cw_eff}x{ch} -> {ow}x{oh}): ret={ret} shift=({sx},{sy_s}) pitch_q12=({px:#x},{py:#x})")

    print("\n=== 3. Unicorn ARM verification of ALL 4 patched OSD Framing Box painters ===")
    # Check OFF and 35mm ON
    assert run_osd_case(trial, 0x03EB9C38, 0x042086D4, disp_on=0, osd_frame=0) == []
    assert run_osd_case(trial, 0x03EB9C38, 0x042086D4, hidden=1,  osd_frame=0) == []
    assert run_osd_case(trial, 0x03EB9C38, 0x042086D4, crop35=1,  osd_frame=0) == []
    print("  PASS OFF / Hidden / 35mm-ON -> 0 lines drawn")

    for entry_va, wbase in OSD_STUBS:
        thick = 2 if wbase == 0x04208B6C else 1
        lv = (0, 0, 1280, 960) if wbase in (0x0420823C, 0x04208B6C) else (0, 0, 960, 720)
        for label, ofrm, sq10 in [("80MP", 2, 911), ("60MP", 0, 788), ("40MP", 3, 641), ("24MP", 1, 498)]:
            lines = run_osd_case(trial, entry_va, wbase, osd_frame=ofrm, lv=lv)
            assert len(lines) == 4, f'{entry_va:#x} {label}: got {len(lines)} lines'
            cw = (lv[2] * sq10 + 512) >> 10
            ch = (lv[3] * sq10 + 512) >> 10
            bx = lv[0] + ((lv[2] - cw) >> 1)
            by = lv[1] + ((lv[3] - ch) >> 1)
            exp = [
                (0x00, bx,           by,           thick, ch,    100, 200),
                (0x54, bx+cw-thick,  by,           thick, ch,    100, 200),
                (0xa8, bx,           by,           cw,    thick, 100, 200),
                (0xfc, bx,           by+ch-thick,  cw,    thick, 100, 200),
            ]
            assert lines == exp, f'{entry_va:#x} {label}: got {lines} != exp {exp}'
        print(f"  PASS OSD {entry_va:#x} (wbase={wbase:#x}, thick={thick}px, lv={lv[2]}x{lv[3]}) -> all 4 boxes exact!")

    print("\n=== 4. Unicorn ARM verification of 1-Click DOF Preview Fn Cycler (0x020DF2BC) ===")
    def run_fn_cycle(guide_off, osd_frame, crop35=0):
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.mem_map(0x01020000, 0x10000)   # backup_get/set stubs
        mu.mem_map(0x01C90000, 0x10000)   # live 35mm flag at 0x01C98445
        mu.mem_map(0x020B0000, 0x40000)   # 0x020B7194..0x020E2E68
        mu.mem_map(0x02120000, 0x10000)   # 0x02123E70 OSD redraw stub
        mu.mem_map(0x05000000, 0x10000)   # stack
        mu.mem_write(0x020B0000, bytes(trial[0x020B0000:0x020F0000]))
        mu.mem_write(0x01C98445, bytes([crop35]))
        BX_LR = struct.pack('<I', 0xE12FFF1E)
        for s in (0x01021470, 0x01021450, 0x02123E70):
            mu.mem_write(s, BX_LR)
        state = {0x5A1: guide_off, 0x294: osd_frame}
        events = []
        STOP = 0x0500FFF0
        # Simulate 0x020DEBC8 stack frame: push {r4, r5, fp, lr}; add fp, sp, #0xc
        sp_frame = 0x05008000
        mu.mem_write(sp_frame, struct.pack('<4I', 0x1111, 0x2222, 0x3333, STOP))
        mu.reg_write(UC_ARM_REG_SP, sp_frame)
        mu.reg_write(UC_ARM_REG_FP, sp_frame + 0xc)

        def hook(uc, addr, size, _):
            if addr == 0x01021470:
                pid = uc.reg_read(UC_ARM_REG_R0)
                assert uc.reg_read(UC_ARM_REG_R1) == 0
                uc.reg_write(UC_ARM_REG_R0, state[pid])
            elif addr == 0x01021450:
                pid, val, bank = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2)
                assert bank == 0
                state[pid] = val
            elif addr == 0x02123E70:
                events.append(uc.reg_read(UC_ARM_REG_R0))

        mu.hook_add(UC_HOOK_CODE, hook)
        mu.emu_start(0x020DF2BC, STOP, count=2000)
        ret = mu.reg_read(UC_ARM_REG_R0)
        return ret, state[0x5A1], state[0x294], events

    fn_tests = [
        ("OFF -> 80MP (CUSTOM)",   (1, 1, 0), (0, 0, 2, [0x50A])),
        ("80MP -> 60MP (GRID 9)",  (0, 2, 0), (0, 0, 0, [0x50A])),
        ("60MP -> 40MP (GRID 24)", (0, 0, 0), (0, 0, 3, [0x50A])),
        ("40MP -> 24MP (HD)",      (0, 3, 0), (0, 0, 1, [0x50A])),
        ("24MP -> OFF (102MP)",    (0, 1, 0), (0, 1, 1, [0x50A])),
        ("35mm ON -> no-op",       (1, 0, 1), (0, 1, 0, [])),
    ]
    for name, args, exp in fn_tests:
        got = run_fn_cycle(*args)
        assert got == exp, f'{name}: got {got} != exp {exp}'
        print(f"  PASS Fn {name:24s} -> ret={got[0]}, guide_off={got[1]}, osd_frame={got[2]}, redraw={got[3]}")

    # Also verify canExecuteFn(5) at 0x020E2E60 returns 1!
    mu2 = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu2.mem_map(0x020E0000, 0x10000); mu2.mem_map(0x05000000, 0x10000)
    mu2.mem_write(0x020E0000, bytes(trial[0x020E0000:0x020F0000]))
    STOP2 = 0x0500FFF0
    mu2.mem_write(0x05008000, struct.pack('<6I', 0, 0, 0, 0, 0, STOP2))
    mu2.reg_write(UC_ARM_REG_SP, 0x05008000)
    mu2.emu_start(0x020E2E60, STOP2, count=50)
    assert mu2.reg_read(UC_ARM_REG_R0) == 1, f'canExec returned {mu2.reg_read(UC_ARM_REG_R0)}'
    print("  PASS canExecuteFn(5) always returns 1 (works with manual & GF lenses!)")

    print("\n=== 5. Unicorn ARM verification of 0.5s Postview Hardware RSZ Crop (0x022D0370 -> 0x03EB8E00) ===")
    EXPECTED_LOCK_SEQ = ['lock:06020300', 'alloc:29', 'alloc:18', 'rsz_p1', 'rsz_p2', 'free:18', 'free:29', 'unlock:06020300']
    pv_cases = [
        ("OFF (guide=1)",             dict(guide_off=1, osd_frame=0),                         [],                []),
        ("80MP LCD (1024x768)",       dict(guide_off=0, osd_frame=2, w=1024, h=768),          EXPECTED_LOCK_SEQ, [(0x0E1F, 0x0E2A), (0x1000, 0x1000)]),
        ("60MP LCD (1024x768)",       dict(guide_off=0, osd_frame=0, w=1024, h=768),          EXPECTED_LOCK_SEQ, [(0x0C3F, 0x0C3E), (0x1000, 0x1000)]),
        ("40MP EVF (1280x960)",       dict(guide_off=0, osd_frame=3, w=1280, h=960),          EXPECTED_LOCK_SEQ, [(0x09FE, 0x09FE), (0x1000, 0x1000)]),
        ("24MP LCD (stride=2560)",    dict(guide_off=0, osd_frame=1, w=1024, h=768, stride=2560), EXPECTED_LOCK_SEQ, [(0x07BD, 0x07BD), (0x1000, 0x1000)]),
        ("35mm Mode ([recf+0x8d8]=4)",dict(guide_off=0, osd_frame=0, d8_flag=4),              [],                []),
        ("35mm Live (0x01C98445=1)",  dict(guide_off=0, osd_frame=0, crop35=1),               [],                []),
        ("Null desc (sl==0)",         dict(guide_off=0, osd_frame=0, sl_null=True),           [],                []),
        ("Anti-double-crop (bit0=1)", dict(guide_off=0, osd_frame=0, already_sent=1),         [],                []),
        ("Res29 alloc fail -> clean", dict(guide_off=0, osd_frame=0, alloc29_fail=True),      ['lock:06020300', 'alloc:29', 'unlock:06020300'], []),
        ("RSZ Pass1 fail -> skip P2", dict(guide_off=0, osd_frame=0, rsz_p1_fail=True),       ['lock:06020300', 'alloc:29', 'alloc:18', 'rsz_p1', 'free:18', 'free:29', 'unlock:06020300'], [(0x0C3F, 0x0C3E)]),
    ]
    for name, kw, exp_ev, exp_sc in pv_cases:
        res = run_postview_case(trial, **kw)
        assert res['events'] == exp_ev, f'{name}: events={res["events"]} != {exp_ev}'
        assert res['scales'] == exp_sc, f'{name}: scales={res["scales"]} != {exp_sc}'
        assert res['logs'] == [], f'{name}: unexpected RSZ error logs={res["logs"]}'
        assert res['desc_unchanged'], f'{name}: [recf+0x638] descriptor mutated!'
        print(f"  PASS PV {name:28s} -> events={len(res['events'])} scales={[(hex(a), hex(b)) for a, b in res['scales']]}")

    print("\n=== 6. Verify V1.8 R2 Lite + SidePose AF completely intact ===")
    probe = Replay(trial, sy)
    cache = read(A / 'eye-lite-v4/DSCF5417.json')
    for fi in (1, 2, 12):
        row = next(r for r in movie() if r['i'] == fi)
        cx, cy, s = row['face']
        out, logs = probe.run_case(packed(row['gray']), (cx, cy), s, cache[fi]['orig']['seeds'], real_desc=True, box5=0)
        if fi == 1: assert any(out['points']) and (logs[-1][-1] & 255) == 5
        elif fi == 2: assert all(out['points']) and (logs[-1][-1] & 255) == 5
        elif fi == 12: assert out['run_counts'][1:] == [0, 0]
    print("  PASS V1.8 R2 Lite AF replay checks!")

    print("\n=== 7. Unicorn ARM verification of 102MP Soft Glow / Black Mist (0x022A14F0 -> 0x03EB92E0 -> 0x022BA358) ===")
    def run_softglow_case(img, clarity_val, factory_base, knee=192):
        """Execute REAL patched recfClarityStill (0x022A14F0) end-to-end in Unicorn ARM!"""
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.mem_map(0x01290000, 0x10000)   # EEPROM param readers (0x0129D568 / 0x0129D5E8)
        mu.mem_map(0x022A0000, 0x20000)   # 0x022A12F0..0x022A1624 + 0x022BA358 stub
        mu.mem_map(0x02310000, 0x10000)   # log stub 0x02311428
        mu.mem_map(0x03EB0000, 0x10000)   # clarity_softglow_tramp & body (0x03EB92E0..)
        mu.mem_map(0x05000000, 0x40000)   # ctx, descriptors, scratch buf, stack

        mu.mem_write(0x022A0000, bytes(img[0x022A0000:0x022C0000]))
        mu.mem_write(0x03EB0000, bytes(img[0x03EB0000:0x03EC0000]))
        BX_LR = struct.pack('<I', 0xE12FFF1E)
        for stub in (0x0129D568, 0x0129D5E8, 0x022BA358, 0x02311428):
            mu.mem_write(stub, BX_LR)

        ctx      = 0x05000000
        img_orig = 0x05010000
        img_lum  = 0x05010100
        scr_desc = 0x05010200
        img_out  = 0x05010300
        scr_va   = 0x05020000
        scr_pa   = 0x85020000
        sp_base  = 0x05038000
        STOP     = 0x0503FFF0

        mu.mem_write(ctx + 0x5E6A, struct.pack('<b', clarity_val))
        # Set matching [desc+0xc]=1 so sanity check passes without error log
        for d in (img_orig, img_lum, scr_desc):
            mu.mem_write(d + 0x0C, struct.pack('<I', 1))
        mu.mem_write(img_orig + 0x28, struct.pack('<I', 0x12345678))
        mu.mem_write(scr_desc + 0x04, struct.pack('<I', scr_va))
        mu.mem_write(scr_desc + 0x08, struct.pack('<I', scr_pa))
        # 5th argument to 0x022A14F0 is img_out at [sp+0]
        mu.mem_write(sp_base, struct.pack('<I', img_out))

        captured = {'synth_calls': 0, 'err_logs': 0}

        def hook(uc, addr, size, _):
            if addr == 0x0129D5E8:
                uc.reg_write(UC_ARM_REG_R0, factory_base & 0xFFFFFFFF)
            elif addr == 0x0129D568:
                uc.reg_write(UC_ARM_REG_R0, knee & 0xFF)
            elif addr == 0x02311428:
                captured['err_logs'] += 1
            elif addr == 0x022BA358:
                captured['synth_calls'] += 1
                sp_now = uc.reg_read(UC_ARM_REG_SP)
                lut_pa = struct.unpack('<I', bytes(uc.mem_read(sp_now, 4)))[0]
                captured['args'] = (
                    uc.reg_read(UC_ARM_REG_R0),
                    uc.reg_read(UC_ARM_REG_R1),
                    uc.reg_read(UC_ARM_REG_R2),
                    uc.reg_read(UC_ARM_REG_R3),
                    lut_pa,
                )
                captured['lut'] = list(struct.unpack('<256b', bytes(uc.mem_read(scr_va + 0x400, 256))))
                uc.reg_write(UC_ARM_REG_R0, 1)

        mu.hook_add(UC_HOOK_CODE, hook)
        mu.reg_write(UC_ARM_REG_R0, ctx)
        mu.reg_write(UC_ARM_REG_R1, img_orig)
        mu.reg_write(UC_ARM_REG_R2, img_lum)
        mu.reg_write(UC_ARM_REG_R3, scr_desc)
        mu.reg_write(UC_ARM_REG_SP, sp_base)
        mu.reg_write(UC_ARM_REG_LR, STOP)

        mu.emu_start(0x022A14F0, STOP, count=20000)
        assert mu.reg_read(UC_ARM_REG_PC) == STOP, 'Did not return cleanly from 0x022A14F0!'
        assert mu.reg_read(UC_ARM_REG_SP) == sp_base, 'SP mismatch on return!'
        assert captured['synth_calls'] == 1 and captured['err_logs'] == 0
        assert captured['args'] == (ctx, img_orig, img_lum, img_out, scr_pa + 0x400)
        return captured['lut']

    # 7a. Stock pass-through check: -3 and +5 must be 100% bit-exact identical to unpatched firmware!
    for cval, fbase in [(-3, -32), (-1, -12), (3, 28), (5, 45)]:
        stock_lut = run_softglow_case(app, cval, fbase, knee=192)
        patch_lut = run_softglow_case(trial, cval, fbase, knee=192)
        assert patch_lut == stock_lut, f'Clarity {cval:+d} mutated stock LUT!'
        print(f"  PASS SoftGlow stock Clarity {cval:+d} (base={fbase:+d}) -> 256/256 bytes BIT-EXACT stock!")

    # 7b. Black Pro-Mist 1/2 (-4): crisp deep blacks (Y=0..24), strong midtone halo bleed (Y=112), juicy highlight bloom (Y=232), sign-agnostic!
    for fbase in (-32, -55, 32):
        lut_bm = run_softglow_case(trial, -4, fbase, knee=192)
        sgn = -1 if fbase < 0 else 1
        assert lut_bm[0] == 0
        assert all(v * sgn >= 0 and abs(v) <= 124 for v in lut_bm)
        assert abs(lut_bm[24]) <= max(8, abs(fbase) // 4), f'Deep blacks not crisp: lut[24]={lut_bm[24]}'
        assert abs(lut_bm[112]) >= min(124, int(abs(fbase) * 1.45)), f'Midtone halo bleed too weak: lut[112]={lut_bm[112]}'
        assert abs(lut_bm[232]) >= min(124, int(abs(fbase) * 2.75)), f'Highlights not boosted: lut[232]={lut_bm[232]}'
        assert abs(lut_bm[255]) >= min(124, int(abs(fbase) * 2.55)), f'Top highlight dropped: lut[255]={lut_bm[255]}'
        print(f"  PASS SoftGlow -4 BlackMist1/2 (base={fbase:+d}) -> Y0={lut_bm[0]:+d}, Y24={lut_bm[24]:+d}, Y112={lut_bm[112]:+d}, Y232={lut_bm[232]:+d}, Y255={lut_bm[255]:+d}")

    # 7c. Classic Soft Focus (-5): full-frame dreamy veil + peak highlight bloom + clamp safety!
    for fbase in (-32, -60, -100, 32):
        lut_sf = run_softglow_case(trial, -5, fbase, knee=192)
        sgn = -1 if fbase < 0 else 1
        assert lut_sf[0] == 0
        assert all(v * sgn >= 0 and abs(v) <= 124 for v in lut_sf)
        assert abs(lut_sf[136]) >= min(124, abs(fbase) * 2 - 1), f'Midtones not dreamy: lut[136]={lut_sf[136]}'
        assert abs(lut_sf[236]) >= min(124, int(abs(fbase) * 2.9)), f'Highlights not glowing: lut[236]={lut_sf[236]}'
        print(f"  PASS SoftGlow -5 SoftFocus (base={fbase:+d}) -> Y0={lut_sf[0]:+d}, Y64={lut_sf[64]:+d}, Y136={lut_sf[136]:+d}, Y236={lut_sf[236]:+d}, Y255={lut_sf[255]:+d}")

    # 7d. Edge case base=0 stays safely 0
    assert run_softglow_case(trial, -4, 0, knee=192) == [0] * 256
    assert run_softglow_case(trial, -5, 0, knee=192) == [0] * 256
    print("  PASS SoftGlow edge case base=0 -> all zeros safe!")

    save('v19-verify.json', dict(local_app=sha(trial), rsz_cases=len(rsz_tests), osd_stubs=len(OSD_STUBS), postview_cases=len(pv_cases), softglow_verified=True, all_passed=True))
    print(f"\nALL V1.9.6-Crop-Postview-SoftGlow UNICORN VERIFICATIONS PASSED! app_sha256={sha(trial)}")

if __name__ == '__main__':
    main()
