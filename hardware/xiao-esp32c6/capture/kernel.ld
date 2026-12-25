/* Link-only object for the receiver. This is not an ESP boot image. */
ENTRY(accept_window)
MEMORY {
  code (rx) : ORIGIN = 0x40800000, LENGTH = 32K
  outer0 (rw) : ORIGIN = 0x40808000, LENGTH = 96K
  adc1 (rw) : ORIGIN = 0x40820000, LENGTH = 128K
  adc2 (rw) : ORIGIN = 0x40840000, LENGTH = 128K
  outer3 (rw) : ORIGIN = 0x40860000, LENGTH = 96K
  state (rw) : ORIGIN = 0x40878000, LENGTH = 16K
}
SECTIONS {
 .text : { *(.text*) *(.rodata*) } > code
 .data : { *(.data*) *(.sdata*) } > state
 .bss (NOLOAD) : { *(.bss*) *(.sbss*) } > state
}
