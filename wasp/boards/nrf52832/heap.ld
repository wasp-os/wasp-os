/* The PNVRAM at 0x200039c0 is a contract with the bootloader (see
 * docs/wasp.rst), so .data and .bss must end below it and the heap
 * starts above it. Runs after the port's memory.ld. */
_pnvram = 0x200039c0;
ASSERT(_ebss <= _pnvram, "the PNVRAM at 0x200039c0 must stay clear of .data and .bss")
_heap_start = MAX(_ebss, _pnvram + 32);
_heap_size  = _heap_end - _heap_start;
