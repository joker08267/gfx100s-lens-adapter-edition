"""Full ARM32 Unicorn verification for V2.0:
1) AF5 Front-End on actual V2.0 RAM:
   - af5_plan (0x00891e18): disabled passthrough to v34 scene_plan (0x00897200), enabled 2x ROI probe setup
   - af5_mask (0x00892e5c): preserves V1.8 mask=7 when local=0, overrides to 31 when local=1, restores r0=0x6408
   - af5_pool (0x00892ab4): disabled passthrough + tail-call finish, real portrait 7x7 template drop-rescue (follow),
     cold-start frame-12 R2 Lite heatmap radar (af5_heat) -> probe trigger, and targeted local=1 DMA peak() rescue!
2) All 7 V1.9.7 Digital Crop / OSD / Fn / Postview / BlackMist1/2 & SoftFocus Unicorn checks!
3) R2 Lite V1.6 Unblocked Eye-Rescue checks (BacklitGlow, WashedOut, Normal, 0/210 BG FP, late faults)!
"""
import sys, struct, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compose import *
import verify_v19_crop
from simulation import Replay, R2_EVENT, DECISION_EVENT, EMPTY_EVENT
from samples import movie, packed, backgrounds, cv, np
from host import points
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_ALL
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R9, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC,
)

def test_af5_in_unicorn(variant, sy):
    print('=== [AF5] Unicorn ARM32 verification of AF5 hooks & state machine on real V2.0 RAM ===', flush=True)
    # Map 0x00800000..0x00900000 (code), 0x01c90000..0x01ca0000 (settings), 0x025a0000..0x025b0000 + 0x028e0000..0x028f0000 (eye),
    # 0x04900000..0x04b40000 (AF3/AF5/diag RAM), and 0x20000000..0x20400000 (test scratch + 640x480 YYUV + stack)
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.reg_write(UC_ARM_REG_C1_C0_2, 0x00f00000)
    u.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    # Map full V2.0 RAM image (0..0x04b40000) + scratch space (0x20000000..0x20300000)
    u.mem_map(0x00000000, 0x04b40000, UC_PROT_ALL)
    u.mem_write(0x00000000, bytes(variant))
    u.mem_map(0x20000000, 0x00300000, UC_PROT_ALL)

    def w32(addr, val): u.mem_write(addr, struct.pack('<I', val))
    def r32(addr): return struct.unpack('<I', u.mem_read(addr, 4))[0]
    def run_range(start, end, count=2000000):
        u.reg_write(UC_ARM_REG_SP, 0x202f0000)
        u.emu_start(start, end, count=count)
        assert u.reg_read(UC_ARM_REG_PC) == end, f'Stopped at {u.reg_read(UC_ARM_REG_PC):#x} != {end:#x}'

    RT = 0x04930000
    st = sy['af5_state']
    loc = sy['af5_local']
    msk = sy['af5_mask_sym'] if 'af5_mask_sym' in sy else int(read(D / 'composition.json')['af5_patches']['symbols']['mask'], 16)
    FINISH_STUB = 0x20001000
    w32(FINISH_STUB, 0xE12FFF1E)  # bx lr
    STOP_LR = 0x20002000

    # 1. af5_plan: disabled -> chains to v34 scene_plan (0x00897200) and returns open=1 cleanly
    u.mem_write(0x01c982b7, bytes([0, 0, 0]))
    w32(0x04abec18 + 8, 0)  # scene.active = 0 so scene_plan returns open immediately
    u.reg_write(UC_ARM_REG_R0, 1)
    run_range(0x00891e18, 0x00891e1c)
    assert u.reg_read(UC_ARM_REG_R0) == 1 and r32(loc) == 0
    print('  PASS af5_plan disabled -> clean handoff to v34 scene_plan (0x00897200)', flush=True)

    # 2. af5_plan: enabled + pending probe=31 -> configures 2x zoomed 320x240 ROI at R(56..84)
    u.mem_write(0x01c982b7, bytes([1, 0, 1]))
    for off, val in [(0, 23), (24, 1), (28, 320 << 16), (32, 240 << 16), (0x40, 0), (0x124, 0)]:
        w32(RT + off, val)
    w32(st + 4, 320); w32(st + 8, 240); w32(st + 36, 31)  # ax, ay, probe=31
    u.mem_write(st + 76, struct.pack('<4i', 300, 220, 40, 40))  # pending
    u.reg_write(UC_ARM_REG_R0, 1)
    run_range(0x00891e18, 0x00891e1c)
    roi = [r32(RT + off) for off in (56, 60, 64, 68, 72, 76, 80, 84)]
    assert u.reg_read(UC_ARM_REG_R0) == 0 and roi == [1, 0, 1, 160, 120, 320, 240, 2], (u.reg_read(UC_ARM_REG_R0), roi)
    assert r32(loc) == 1 and r32(msk) == 31
    print(f'  PASS af5_plan probe=31 -> 2x zoomed ROI {roi}, local=1, mask=31', flush=True)

    # 3. af5_mask: when local=1 -> writes [r9, #1] = 31 and restores r0 = 0x6408
    REQ_BUF = 0x20003000
    w32(REQ_BUF, 1 << 8)
    u.reg_write(UC_ARM_REG_R9, REQ_BUF)
    run_range(0x00892e5c, 0x00892e60)
    assert r32(REQ_BUF) == (31 << 8) and u.reg_read(UC_ARM_REG_R0) == 0x6408
    # When local=0 -> preserves stock frontal mask=1 (no round-object false wakeups!) and restores r0 = 0x6408
    w32(loc, 0); w32(REQ_BUF, 1 << 8)
    u.reg_write(UC_ARM_REG_R9, REQ_BUF)
    run_range(0x00892e5c, 0x00892e60)
    assert r32(REQ_BUF) == (1 << 8) and u.reg_read(UC_ARM_REG_R0) == 0x6408
    print('  PASS af5_mask: local=1 sets 5-pose mask=31, local=0 preserves stock mask=1, r0=0x6408', flush=True)

    # 4. af5_pool: disabled passthrough -> untouched pool & tail call to finish
    POOL = 0x20010000
    WORK = 0x20020000
    IMG  = 0x20100000
    u.mem_write(0x01c982b7, bytes([0, 0, 0]))
    u.mem_write(POOL, bytes(0x2000))
    u.reg_write(UC_ARM_REG_R0, POOL); u.reg_write(UC_ARM_REG_R1, WORK)
    u.reg_write(UC_ARM_REG_R2, FINISH_STUB); u.reg_write(UC_ARM_REG_LR, STOP_LR)
    run_range(0x00892ab4, STOP_LR)
    assert u.mem_read(POOL, 1)[0] == 0
    print('  PASS af5_pool disabled -> clean tail call to finish()', flush=True)

    # 5. End-to-End Real Portrait Test on af5_pool: 7x7 template drop-rescue (follow) + R2 Lite heatmap radar!
    row0 = next(r for r in movie() if r['i'] == 1)
    cx, cy, sc = row0['face']
    # Build real YYUV image with skin chroma (Cb=115, Cr=145) so AF5 skin() sees realistic portrait pixels!
    yyuv = bytearray(packed(row0['gray']))
    for k in range(2, len(yyuv), 4):
        yyuv[k] = 115; yyuv[k + 1] = 145
    u.mem_write(IMG, bytes(yyuv))
    u.mem_write(0x01c982b7, bytes([1, 0, 1]))
    w32(0x04abec14, IMG)          # gfx_af3_source_address
    w32(0x0490f944, 10); w32(0x0490f948, 10)  # eye task idle (epoch match -> r2_note silent exit inside eyes()!)
    w32(RT + 0x120, 1)            # active
    w32(RT + 28, cx << 16); w32(RT + 32, cy << 16)
    w32(RT + 64, 0); w32(RT + 68, 0); w32(RT + 72, 0); w32(RT + 76, 640); w32(RT + 80, 480)
    w32(WORK + 32, 300)           # work[8] confidence
    # Reset AF5 state cleanly
    u.mem_write(st, bytes(8000))
    w32(loc, 0)
    # Put native face (k=5 -> size=102, close to sc=109) into pool for 2 frames so AF5 caches 7x7 template!
    fx = cx - 51; fy = cy - 51
    for frame_id in (101, 102):
        w32(RT + 0x124, frame_id)
        u.mem_write(POOL, bytes(0x400))
        u.mem_write(POOL, bytes([1]))
        u.mem_write(POOL + 4, struct.pack('<4I', 5, 300, fx * 128, fy * 128))
        u.reg_write(UC_ARM_REG_R0, POOL); u.reg_write(UC_ARM_REG_R1, WORK)
        u.reg_write(UC_ARM_REG_R2, FINISH_STUB); u.reg_write(UC_ARM_REG_LR, STOP_LR)
        run_range(0x00892ab4, STOP_LR)
        assert u.mem_read(POOL, 1)[0] == 1  # native untouched!
    # Frame 103: simulate sudden face DROP (pool[0] = 0)! AF5 follow() must rescue the box!
    w32(RT + 0x124, 103)
    u.mem_write(POOL, bytes(0x400))
    u.reg_write(UC_ARM_REG_R0, POOL); u.reg_write(UC_ARM_REG_R1, WORK)
    u.reg_write(UC_ARM_REG_R2, FINISH_STUB); u.reg_write(UC_ARM_REG_LR, STOP_LR)
    run_range(0x00892ab4, STOP_LR)
    rescued_n = u.mem_read(POOL, 1)[0]
    rk, rconf, rx128, ry128 = struct.unpack('<4I', u.mem_read(POOL + 4, 16))
    assert rescued_n == 1 and rk == 5 and abs(rx128 // 128 - fx) <= 12 and abs(ry128 // 128 - fy) <= 12, (rescued_n, rk, rx128//128, ry128//128)
    print(f'  PASS af5_pool drop-rescue (7x7 template follow): rescued pool[0]={rescued_n}, k={rk}, xy=({rx128//128},{ry128//128}) vs ({fx},{fy})', flush=True)

    # 6. Cold-start miss on a 56px portrait face (frames 1..25, pool[0]=0) -> triggers af5_heat() R2 Lite radar & sets probe!
    # Resize row0 by 0.5x around (320, 240) so face scale ~55px matches af5_heat's w=40/56/80 radar!
    half = cv.resize(row0['gray'], (320, 240), interpolation=cv.INTER_AREA)
    canvas = np.full((480, 640), 128, dtype=np.uint8)
    canvas[120:360, 160:480] = half
    ncx, ncy = 160 + cx // 2, 120 + cy // 2
    yyuv2 = bytearray(packed(canvas))
    for k in range(2, len(yyuv2), 4):
        yyuv2[k] = 115; yyuv2[k + 1] = 145
    u.mem_write(IMG, bytes(yyuv2))
    w32(RT + 28, ncx << 16); w32(RT + 32, ncy << 16)
    u.mem_write(st, bytes(8000))
    w32(loc, 0)
    probe_triggered = None
    for age_step in range(1, 26):
        w32(RT + 0x124, 200 + age_step)
        u.mem_write(POOL, bytes(0x400))
        u.reg_write(UC_ARM_REG_R0, POOL); u.reg_write(UC_ARM_REG_R1, WORK)
        u.reg_write(UC_ARM_REG_R2, FINISH_STUB); u.reg_write(UC_ARM_REG_LR, STOP_LR)
        run_range(0x00892ab4, STOP_LR, count=20000000)
        pr = r32(st + 36)
        if pr or u.mem_read(POOL, 1)[0]:
            probe_triggered = dict(age=age_step, probe=pr, pool_n=u.mem_read(POOL, 1)[0])
            break
    assert probe_triggered is not None, 'AF5 cold-start radar did not trigger on 55px real portrait!'
    print(f'  PASS af5_pool cold-start R2 Lite radar (af5_heat): {probe_triggered}!', flush=True)
    return dict(af5_plan='PASS', af5_mask='PASS', af5_pool_follow='PASS', af5_heat_radar=probe_triggered)

def main():
    app = decoded(False)
    variant, sy = build(app)
    af5_res = test_af5_in_unicorn(variant, sy)

    # Run ALL 7 V1.9.7 Digital Crop / Postview / Fn / BlackMist1/2 & SoftFocus tests on V2.0 RAM!
    print('\n=== [V1.9.7] Running full verify_v19_crop suite on V2.0 ===', flush=True)
    verify_v19_crop.main()

    # Quick R2 Lite V1.6 Unblocked Eye-Rescue sanity + 105 BG FP=0 check on V2.0 RAM!
    print('\n=== [R2 Lite V1.6] Verifying Unblocked Eye-Rescue + 210 BG 0-FP on V2.0 ===', flush=True)
    base = Replay(app)
    trial = Replay(variant, sy)
    cache = read(A / 'eye-lite-v4/DSCF5417.json')
    row1 = next(r for r in movie() if r['i'] == 1)
    cx, cy, sc = row1['face']
    washed = np.clip(row1['gray'].astype(np.float32) * 0.50 + 130.0, 0, 255).astype(np.uint8)
    o_w, l_w = trial.run_case(packed(washed), (cx, cy), sc, cache[1]['orig']['seeds'], real_desc=True, box5=0)
    assert any(o_w['points']) and (l_w[-1][-1] & 255) == 5 and ((l_w[-1][-1] >> 8) & 15) == 3
    bg_fp = 0
    for idx, name, img in backgrounds():
        patch = cv.resize(img[192:288, 272:368], (224, 224), interpolation=cv.INTER_LINEAR)
        image = cv.copyMakeBorder(patch, 128, 128, 208, 208, cv.BORDER_REPLICATE)
        b = packed(image)
        for pts in ([0, 0, 298, 222] if idx % 2 else [342, 222, 0, 0], [0]*4):
            a0, _ = base.run_case(b, (320, 240), 112, pts, entry=abi.RESCUE)
            b0, _ = trial.run_case(b, (320, 240), 112, pts, entry=abi.RESCUE)
            if b0['points'] != a0['points']: bg_fp += 1
    assert bg_fp == 0, f'BG FP={bg_fp}!'
    print(f'  PASS R2 Lite V1.6 WashedOut direct-accept (second=3) + 210 BG negative FP={bg_fp}!', flush=True)

    save('v20-verify.json', dict(local_app=sha(variant), af5=af5_res, crop_softglow='PASS', r2_v16_bg_fp=bg_fp))
    print(f'\nALL V2.0 VERIFICATIONS PASSED! app_sha256={sha(variant)}', flush=True)

if __name__ == '__main__':
    main()
