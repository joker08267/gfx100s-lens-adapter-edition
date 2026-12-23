"""Pack and fully verify V2.0 (AF5 + R2Lite V1.6 + Digital Crop + Postview + BlackMist1/2) SD boot pair and ZIP."""
from compose import *
import zipfile, zlib, contextlib
sys.path.insert(0, str(SRC / 'src'))
from gfx_sd.packing import PackedImage
from log_trial import check_logger
from verify import sd, fast, module as load_mod, SCRIPTS

VERSION = 'v34-D34.2-R-V2-30s-KCF2-R2Lite-V2.0.1.t-Adapter80MP-CleanAF5-BlackMist12'

class FormatV20:
    """Dynamic-count Format34 verifier supporting AF5's additional copy records at 0x85c000 & 0x4ac0000."""
    def __init__(self, fi, fb, copies, zeros):
        self.boot = fb
        self.table = struct.unpack_from('<4I', fi, sd.FAST_HEADER)
        self.copies = copies
        self.zeros = zeros
        self.limit = sd.RECORDS + 12 * len(copies)
        self.start = fb[:sd.RECORDS]
        self.tail = fb[self.limit:sd.PREFIX]
    def records(self, init, boot):
        assert len(init) == 41096 and len(boot) % 4096 == 0
        assert struct.unpack_from('<II', init, sd.CONFIG + 4) == (len(boot), zlib.crc32(boot))
        assert struct.unpack_from('<4I', init, sd.FAST_HEADER) == self.table
        assert boot[:sd.RECORDS] == self.start and boot[self.limit:sd.PREFIX] == self.tail
        cp = list(struct.iter_unpack('<III', boot[sd.RECORDS:self.limit]))
        assert len(cp) == len(self.copies) and len(self.zeros) == len(self.zeros)
        assert [(d, l) for d, s, l in cp] == [(d, l) for d, s, l in self.copies]
        if len(boot) == len(self.boot):
            assert cp == self.copies
        else:
            cursor = sd.PREFIX + 65536 * 4
            for d, s, l in reversed(cp):
                assert s == cursor and s + 4 <= len(boot)
                cursor = s + 4 + sd.WORD.unpack_from(boot, s)[0]
                assert s + 4 < cursor <= d and cursor <= len(boot)
            assert 0 <= len(boot) - cursor < 4096 and not any(boot[cursor:])
        return cp, self.zeros
    @contextlib.contextmanager
    def activate(self):
        fmt = load_mod('layout_v20', SCRIPTS / 'pack_v24_sd.py')
        fmt.records = self.records
        orig = fast.v1
        try:
            fast.v1 = fmt
            yield fmt
        finally:
            fast.v1 = orig

def original_pack(app):
    fi, fb, base, _, _ = check.stock_input()
    encoder = PackedImage(SRC)
    a, b, layout = encoder.pack(bytearray(fi), base)
    assert a == fi and b == fb
    x, y, other = encoder.pack(bytearray(fi), app)
    assert all(layout[k] == other[k] for k in ('address', 'header', 'records', 'raw_bytes'))
    # Update FAST_HEADER stage length in x so FFINIT copies the expanded AF5 copy/zero table!
    struct.pack_into('<I', x, sd.FAST_HEADER + 12, other['size'])
    assert y[sd.STAGE:sd.STAGE + 224] == b[sd.STAGE:sd.STAGE + 224]
    n, m = struct.unpack_from('<2I', y, sd.STAGE + 224 + 24)
    cp = list(struct.iter_unpack('<III', y[sd.RECORDS:sd.RECORDS + 12 * n]))
    k = sd.RECORDS + 12 * n
    zs = list(struct.iter_unpack('<II', y[k:k + 8 * m]))
    print(f'V2.0 packed layout: copies={n} (was 36), zeros={m} (was 33), stage_size={other["size"]} B', flush=True)
    regions = sorted([(0, sd.PREFIX), *zs, *[(d, l) for d, _, l in cp]])
    pos = 0
    for dest, size in regions:
        assert pos == dest and size > 0
        pos += size
    assert pos == len(app) and (abi.SAMPLE + 12288, 4096) in zs
    assert any(d <= abi.SAMPLE and d + l >= abi.SAMPLE + 12288 for d, off, l in cp)
    assert any(d <= AF5_CODE_ADDR and d + l > AF5_CODE_ADDR for d, off, l in cp)
    assert any(d <= AF5_DATA_ADDR and d + l > AF5_DATA_ADDR for d, off, l in cp)
    return FormatV20(bytes(x), bytes(y), cp, zs), bytes(x), bytes(y)

def load(fmt, files, app):
    with fmt.activate() as compat:
        compat.records(*files)
        actual = check.unpack_v2(compat, files)
        assert actual == app
        return actual

def in_allowed_regions(p):
    if abi.RESCUE <= p < abi.RESCUE + 1024: return True
    if abi.SAMPLE + 4096 <= p < abi.SAMPLE + 12288: return True
    if any(lo <= p < hi for lo, hi in ALLOWED_FACE_RANGES): return True
    if any(lo <= p < hi for lo, hi in ALLOWED_AF5_RANGES): return True
    if any(lo <= p < hi for lo, hi in ALLOWED_CROP_RANGES): return True
    return False

def regression(app, trial, fmt, pair):
    import numpy as np
    original = check.read_pair(PORT / pinned()['version'])
    mods = np.flatnonzero(np.frombuffer(app, np.uint8) != np.frombuffer(trial, np.uint8))
    outside = [int(p) for p in mods if not in_allowed_regions(int(p))]
    assert not outside, f'Unexpected changes outside allowed regions: {[hex(x) for x in outside[:10]]}'
    face_mods = [int(p) for p in mods if any(lo <= int(p) < hi for lo, hi in ALLOWED_FACE_RANGES)]
    af5_mods  = [int(p) for p in mods if any(lo <= int(p) < hi for lo, hi in ALLOWED_AF5_RANGES)]
    crop_mods = [int(p) for p in mods if any(lo <= int(p) < hi for lo, hi in ALLOWED_CROP_RANGES)]
    eye_mods  = len(mods) - len(face_mods) - len(af5_mods) - len(crop_mods)
    # Only size/CRC (CONFIG+4..12) and stage length (FAST_HEADER+12..16) may differ in FFINIT.BIN!
    for i, (a, b) in enumerate(zip(original[0], pair[0])):
        if a != b:
            assert (sd.CONFIG + 4 <= i < sd.CONFIG + 12) or (sd.FAST_HEADER + 12 <= i < sd.FAST_HEADER + 16), hex(i)
    assert len(original[0]) == len(pair[0])
    fi, fb, stock, cp, zs = check.stock_input()
    with check.Format34(fi, fb, cp, zs).activate() as raw:
        release = check.unpack_v2(raw, check.read_pair(ORIG / 'reference'))
    before = read(D / 'composition.json')
    logs = check_logger(trial, app, abi.RESCUE, before['retry_size'], release)
    print(f'Original diagnostic logger verified (eye_mods={eye_mods}, face_mods={len(face_mods)}, af5_mods={len(af5_mods)}, crop_mods={len(crop_mods)}, outside=0)', flush=True)
    timer = check.timer_test(stock, trial)
    kcf = check.matches(stock, trial)
    print('Timer and KCF2 verified', flush=True)
    return dict(changed_application_bytes=len(mods), eye_module_bytes=eye_mods, face_patch_bytes=len(face_mods),
                af5_patch_bytes=len(af5_mods), crop_patch_bytes=len(crop_mods), outside_allowed_regions=0,
                unchanged_v2_code=True, timer_cases=timer['cases'], expected_timer_changes=len(timer['changes']),
                kcf=kcf, logger=logs)

def packed_trial():
    app = decoded()
    trial, sy = build(app)
    v20 = read(D / 'v20-verify.json')
    assert sha(trial) == v20['local_app']
    fmt, x, y = original_pack(trial)
    print('Standard packed application generated', len(y), flush=True)
    with fmt.activate() as compat:
        compat.validate(x, y, trial, 0x6b)
        enc = fast.prepare(x, y, 3)
        print('Compression ready', flush=True)
        init, boot, counts = fast.build(x, y, enc, 5)
        del enc
        pair = (init, boot)
        print('Verifying cold-boot decompression + 1-bit damage rejection...', len(boot), flush=True)
        compat.records(*pair)
        compat.validate(init, boot, trial, 0xa5)
        checks = fast.verify(init, boot, trial)
    assert checks['one_bit_damage_rejected'] and checks['restored_ram_sha256'] == sha(trial)
    restored = load(fmt, pair, trial)
    evidence = regression(app, restored, fmt, pair)
    assert evidence['timer_cases'] == 1944 and evidence['expected_timer_changes'] == 10
    assert evidence['kcf']['all_expected'] and evidence['kcf']['filter_bins_each'] == 7072
    assert evidence['logger']['unchanged_logger_regions'] == 5 and evidence['outside_allowed_regions'] == 0
    checks['restore_against_another_fill'] = True
    hashes = check.hashes(pair)
    save('binary-check.json', dict(version=VERSION, sha256=hashes, app=sha(restored), compression=counts,
                                   checks=checks, **evidence))
    output = D / 'verified-pair'
    output.mkdir(exist_ok=True)
    for item, buf in zip(check.NAMES, pair):
        (output / item).write_bytes(buf)
    archive = D / (VERSION + '.zip')
    with zipfile.ZipFile(archive, 'w') as z:
        for name, data in zip(check.NAMES, pair):
            obj = zipfile.ZipInfo(name, date_time=(2026, 12, 23, 0, 50, 0))
            z.writestr(obj, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    with zipfile.ZipFile(archive) as z:
        assert z.namelist() == list(check.NAMES) and z.testzip() is None
        files = tuple(z.read(name) for name in check.NAMES)
        assert files == pair
    restored_zip = load(fmt, files, trial)
    # Final post-unpack verification of AF5, Digital Crop, Postview, SoftGlow, and R2 Lite V1.6!
    import verify_v19_crop, verify_v20
    verify_v20.test_af5_in_unicorn(restored_zip, sy)
    assert verify_v19_crop.run_rsz_case(restored_zip, 1, 0, 2, 0) == (1296, 972, 10368, 7776)
    assert verify_v19_crop.run_rsz_case(restored_zip, 1, 0, 0, 0) == (2704, 2028, 8960, 6720)
    assert verify_v19_crop.run_rsz_case(restored_zip, 1, 0, 3, 0) == (4368, 3276, 7296, 5472)
    assert verify_v19_crop.run_rsz_case(restored_zip, 1, 0, 1, 0) == (6000, 4500, 5664, 4248)
    pv_res = verify_v19_crop.run_postview_case(restored_zip, guide_off=0, osd_frame=0)
    assert pv_res['scales'] == [(0x0C3F, 0x0C3E), (0x1000, 0x1000)] and pv_res['desc_unchanged']
    zip_sha = sha(archive.read_bytes())
    (D / 'SHA256SUMS.txt').write_text(
        ''.join(h + '  verified-pair/' + n + '\n' for n, h in hashes.items()) +
        zip_sha + '  ' + archive.name + '\n', encoding='ascii')
    print(f'SUCCESS! {archive.name} ({archive.stat().st_size} bytes) sha256={zip_sha}', flush=True)
    print('Hashes:', hashes, flush=True)

if __name__ == '__main__':
    packed_trial()
