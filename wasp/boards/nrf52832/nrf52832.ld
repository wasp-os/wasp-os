/* GNU linker script for the nRF52832 watches (512K flash, 64K RAM) */

_flash_size = 512K;
_ram_size   = 64K;

/* The wasp-bootloader lives at 0x78000..0x80000 */
_bootloader_tail_size = 0x8000;

/* No internal filesystem: wasp-os uses the external SPI NOR. A ROMFS at the
 * top of the application flash holds the wasp.toml apps (tools/mkromfs.py);
 * firmware updates erase only the pages the new firmware needs, so it stays. */
_fs_size = 0;
_micropy_hw_romfs_part0_size = 20K;

/* produce a link error if there is not this amount of RAM for these sections */
_stack_size = 8K;
_minimum_heap_size = 32K;
