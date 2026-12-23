/* Hardware-Accelerated 102MP Black Pro-Mist (-4) & Soft Focus (-5) for GFX100S (V1.9.6).
 *
 * Hooked at 0x022A161C inside recfClarityStill (0x022A14F0) via a single 4-byte
 * `bl clarity_softglow_tramp` replacing `bl 0x022BA358` (X-Processor 4 Vector DSP
 * Clarity Synthesis Filter).
 *
 * Pipeline order (0x02740A0C still & 0x02740A3C in-camera RAW conversion):
 *   RAW save (0x17) -> Film Simulation (0x10) -> Clarity Pyramid + Synthesis (0x59..0x66)
 *   -> Digital Crop (0x1a) -> 0.5s Postview Crop (0x24) -> JPEG Encode (0x32).
 *
 * Behavior:
 *   - Clarity -3..+5: 100% untouched stock Fujifilm Clarity LUT & DSP call.
 *   - Clarity -4 (Black Pro-Mist / Highlight Glow):
 *       Preserves shadow contrast & dark micro-detail (0.00x..0.25x for Y=0..108),
 *       smoothly rises across upper midtones, and blooms highlights strongly
 *       (up to 2.69x factory gain with no stock highlight rolloff to 0).
 *   - Clarity -5 (Classic Soft Focus / White Mist):
 *       Dreamy full-frame low-frequency veil (1.00x..2.00x across shadows/midtones)
 *       plus luminous highlight halation (up to 3.00x factory gain), preserving
 *       102MP .RAF RAW, all Film Simulations, and 3-step Digital Crop.
 *
 * Sign-agnostic & EEPROM-calibrated: reads `base = (int)lut[64]` already populated
 * by stock 0x022A14F0 from the camera's factory EEPROM, automatically inheriting
 * exact DSP polarity and scale, and clamps every output entry safely to [-124, +124].
 */

typedef unsigned char u8;
typedef signed char   s8;
typedef unsigned int  u32;

static const u8 CURVE_BLACK_MIST_Q6[256] = {
      0u,   0u,   0u,   1u,   1u,   1u,   2u,   3u,   3u,   4u,   5u,   6u,   7u,   8u,   9u,  10u,
     10u,  11u,  12u,  13u,  13u,  13u,  14u,  14u,  14u,  14u,  14u,  15u,  15u,  16u,  17u,  18u,
     20u,  21u,  22u,  24u,  25u,  26u,  28u,  29u,  30u,  32u,  33u,  34u,  35u,  35u,  36u,  36u,
     36u,  36u,  36u,  37u,  38u,  38u,  39u,  41u,  42u,  43u,  45u,  47u,  48u,  50u,  52u,  54u,
     56u,  57u,  59u,  61u,  62u,  63u,  65u,  66u,  66u,  67u,  68u,  68u,  68u,  68u,  68u,  68u,
     69u,  69u,  70u,  71u,  71u,  72u,  73u,  74u,  75u,  76u,  77u,  78u,  80u,  81u,  82u,  83u,
     84u,  86u,  87u,  88u,  89u,  90u,  91u,  92u,  93u,  93u,  94u,  95u,  95u,  96u,  96u,  96u,
     96u,  96u,  96u,  96u,  97u,  97u,  98u,  98u,  99u,  99u, 100u, 101u, 102u, 103u, 104u, 105u,
    106u, 107u, 108u, 109u, 110u, 111u, 112u, 113u, 114u, 115u, 116u, 117u, 118u, 119u, 120u, 121u,
    121u, 122u, 122u, 123u, 123u, 124u, 124u, 124u, 124u, 124u, 124u, 124u, 125u, 125u, 126u, 126u,
    127u, 128u, 129u, 130u, 131u, 132u, 133u, 134u, 135u, 136u, 138u, 139u, 140u, 142u, 143u, 144u,
    146u, 147u, 148u, 150u, 151u, 152u, 153u, 154u, 155u, 156u, 157u, 158u, 159u, 160u, 160u, 161u,
    161u, 162u, 162u, 162u, 162u, 162u, 162u, 162u, 163u, 163u, 163u, 164u, 164u, 165u, 165u, 166u,
    166u, 167u, 168u, 169u, 169u, 170u, 171u, 172u, 173u, 173u, 174u, 175u, 176u, 176u, 177u, 177u,
    178u, 178u, 179u, 179u, 179u, 180u, 180u, 180u, 180u, 180u, 180u, 180u, 179u, 179u, 178u, 177u,
    177u, 176u, 175u, 174u, 174u, 173u, 172u, 171u, 171u, 170u, 169u, 169u, 168u, 168u, 168u, 168u,
};

static const u8 CURVE_SOFT_FOCUS_Q6[256] = {
      0u,   1u,   2u,   5u,   9u,  14u,  20u,  26u,  32u,  38u,  44u,  50u,  55u,  59u,  62u,  63u,
     64u,  64u,  64u,  64u,  64u,  65u,  65u,  65u,  66u,  66u,  67u,  68u,  68u,  69u,  70u,  70u,
     71u,  72u,  73u,  74u,  75u,  76u,  77u,  78u,  79u,  80u,  81u,  82u,  83u,  84u,  85u,  86u,
     87u,  88u,  89u,  90u,  91u,  92u,  93u,  94u,  95u,  96u,  96u,  97u,  98u,  98u,  99u, 100u,
    100u, 101u, 101u, 101u, 102u, 102u, 102u, 102u, 102u, 102u, 102u, 102u, 102u, 102u, 103u, 103u,
    103u, 103u, 104u, 104u, 104u, 105u, 105u, 105u, 106u, 106u, 107u, 107u, 108u, 108u, 109u, 109u,
    110u, 111u, 111u, 112u, 112u, 113u, 114u, 114u, 115u, 116u, 116u, 117u, 118u, 118u, 119u, 119u,
    120u, 121u, 121u, 122u, 122u, 123u, 123u, 124u, 124u, 125u, 125u, 125u, 126u, 126u, 126u, 127u,
    127u, 127u, 127u, 128u, 128u, 128u, 128u, 128u, 128u, 128u, 128u, 128u, 128u, 129u, 129u, 129u,
    130u, 130u, 131u, 131u, 132u, 133u, 133u, 134u, 135u, 136u, 137u, 138u, 139u, 140u, 141u, 142u,
    143u, 144u, 145u, 146u, 147u, 148u, 150u, 151u, 152u, 153u, 154u, 156u, 157u, 158u, 159u, 160u,
    161u, 162u, 163u, 164u, 165u, 166u, 167u, 168u, 169u, 170u, 171u, 171u, 172u, 173u, 173u, 174u,
    174u, 175u, 175u, 175u, 176u, 176u, 176u, 176u, 176u, 176u, 176u, 176u, 176u, 177u, 177u, 177u,
    178u, 178u, 179u, 179u, 180u, 181u, 181u, 182u, 183u, 183u, 184u, 185u, 185u, 186u, 187u, 187u,
    188u, 189u, 189u, 190u, 190u, 191u, 191u, 191u, 192u, 192u, 192u, 192u, 192u, 192u, 192u, 191u,
    191u, 190u, 189u, 188u, 187u, 186u, 185u, 184u, 183u, 182u, 181u, 180u, 180u, 179u, 179u, 179u,
};

__attribute__((noinline, section(".text.clarity_softglow_body")))
void clarity_softglow_body(const u8 *ctx, u8 *scratch_vaddr) {
    if (!ctx || !scratch_vaddr) return;

    s8 clarity = *(const volatile s8 *)(ctx + 0x5E6Au);
    const u8 *curve;
    if (clarity == (s8)-4) {
        curve = CURVE_BLACK_MIST_Q6;
    } else if (clarity == (s8)-5) {
        curve = CURVE_SOFT_FOCUS_Q6;
    } else {
        return; /* Clarity -3..+5: 100% bit-exact stock Fujifilm behavior */
    }

    volatile s8 *lut = (volatile s8 *)(scratch_vaddr + 0x400u);
    int base = (int)lut[64];
    if (base == 0) return;

    for (u32 i = 0; i < 256u; i++) {
        int prod = base * (int)curve[i];
        int val = (prod >= 0) ? ((prod + 32) >> 6) : -(((-prod) + 32) >> 6);
        if (val >  124) val =  124;
        if (val < -124) val = -124;
        lut[i] = (s8)val;
    }
}

/* Entry trampoline at 0x03EB92E0 (called from 0x022A161C replacing `bl 0x022BA358`).
 * On entry: r0=ctx, r1=img_orig, r2=img_lum_map, r3=img_out, [sp]=lut_phys, r7=scratch_desc.
 * Preserves ALL arguments, callee-saved regs, [sp] (lut_phys), and lr, then tail-branches
 * directly into stock 0x022BA358 (HW Clarity Synthesis DSP driver). */
__attribute__((naked, section(".text.clarity_softglow_tramp")))
void clarity_softglow_tramp(void) {
    __asm__ volatile(
        "push   {r0, r1, r2, r3, r4, lr}\n"
        "ldr    r1, [r7, #4]\n"
        "bl     clarity_softglow_body\n"
        "pop    {r0, r1, r2, r3, r4, lr}\n"
        "b      clarity_synth_022ba358\n"
    );
}
