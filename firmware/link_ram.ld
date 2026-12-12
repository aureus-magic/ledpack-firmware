/* link_ram.ld: RAM-run build (GD32F105RB: 64 KB SRAM at 0x20000000), loaded over SWD.
 *
 *  0x20000000  .vectors   84 words (VTOR target)
 *  0x20000200  .dbg       debug mailbox (regs.h dbg_t), read over SWD
 *  then        .text .rodata .data .bss   (must end below 0x20007800)
 *  0x20007800  .planes    32 KB bit planes (NOLOAD)
 *  0x2000F800  stack, 2 KB, MSP = 0x20010000
 */
ENTRY(Reset_Handler)

MEMORY
{
    RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 64K
}

_estack = 0x20010000;

SECTIONS
{
    .vectors 0x20000000 : { KEEP(*(.vectors)) } > RAM
    .dbg 0x20000200 (NOLOAD) : { _sdbg = .; KEEP(*(.dbg)) . = ALIGN(4); _edbg = .; } > RAM
    .text : { *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(4); } > RAM
    .data : { _sdata = .; *(.data .data.*) . = ALIGN(4); _edata = .; } > RAM
    _sidata = _sdata;
    .bss (NOLOAD) : { _sbss = .; *(.bss .bss.* COMMON) . = ALIGN(4); _ebss = .; } > RAM
    ASSERT(_ebss <= 0x20007800, "code + data + bss reach the bit planes")
    .planes 0x20007800 (NOLOAD) : { KEEP(*(.planes)) _eplanes = .; } > RAM
    ASSERT(_eplanes <= 0x2000F800, "the bit planes reach the stack")

    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) }
}
