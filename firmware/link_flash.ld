/* link_flash.ld: MCU flash build, at 0x08002000 behind the CL_IAP bootloader
 * (0x08000000-0x08001FFF, which jumps here without checking anything).
 *
 *  flash 0x08002000  .vectors .text .rodata, .data load image   (120 KB)
 *  RAM   0x20000200  .dbg, then .data .bss, .planes (32 KB), 2 KB stack at the top
 */
ENTRY(Reset_Handler)

MEMORY
{
    FLASH (rx) : ORIGIN = 0x08002000, LENGTH = 120K
    RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 64K
}

_estack = 0x20010000;

SECTIONS
{
    .vectors : { KEEP(*(.vectors)) } > FLASH
    .text : { *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(4); } > FLASH
    .dbg 0x20000200 (NOLOAD) : { _sdbg = .; KEEP(*(.dbg)) . = ALIGN(4); _edbg = .; } > RAM
    .data : { _sdata = .; *(.data .data.*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
    _sidata = LOADADDR(.data);
    .bss (NOLOAD) : { _sbss = .; *(.bss .bss.* COMMON) . = ALIGN(4); _ebss = .; } > RAM
    .planes (NOLOAD) : { . = ALIGN(4); KEEP(*(.planes)) _eplanes = .; } > RAM
    ASSERT(_eplanes <= 0x2000F800, "RAM: the bit planes reach the 2 KB stack")

    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) }
}
