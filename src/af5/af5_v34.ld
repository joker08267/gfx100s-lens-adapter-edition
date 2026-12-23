/* v34 V2.0 AF5 内存布局：代码放在 0x85c000..0x860000 (16KB 全零空白)，
 * 常量与状态放在 AF3 预留尾部 0x4ac0000..0x4b30000 (448KB 全零区，绝不触碰 0x8a0000 字体区)。 */
PHDRS { code PT_LOAD FLAGS(5); data PT_LOAD FLAGS(6); }
SECTIONS {
 .text 0x85c000 : { *(.text*) } :code
 ASSERT(. <= 0x860000, "AF5 代码跨入胶片资源")
 .rodata 0x4ac0000 : { *(.rodata*) *(.data*) } :data
 .bss (NOLOAD) : { *(.bss*) *(COMMON) } :data
 ASSERT(. <= 0x4b30000, "AF5 越过 AF3 的 RAM 预留范围")
 /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
}
