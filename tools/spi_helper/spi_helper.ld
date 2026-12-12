/* spi_helper.ld: the SPI helper program in the SRAM of the GD32F105 (64 KB).
 * tools/spi_dump.py uses the fixed addresses of the mailbox and the buffer. */
ENTRY(_start)
MEMORY { RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 64K }
_estack = 0x20010000;

SECTIONS
{
    .text 0x20000000 : { KEEP(*(.vectors)) *(.text*) *(.rodata*) *(.data*) . = ALIGN(4); } > RAM
    .mbox 0x20000F00 (NOLOAD) : { KEEP(*(.mbox)) } > RAM
    .buffer 0x20001000 (NOLOAD) : { *(.buffer) } > RAM
    .bss 0x20009000 (NOLOAD) : { _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
    /DISCARD/ : { *(.ARM.exidx*) *(.comment) }
}
ASSERT(SIZEOF(.text) <= 0xF00, "the code does not fit in front of the mailbox at 0x20000F00")
ASSERT(_ebss <= 0x2000E000, "bss reaches the stack")
