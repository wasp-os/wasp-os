/* The SoftDevice needs RAM up to 0x20002990 (measured on a P8 with
 * sd_ble_enable()), not the 0x200039c0 the port's script reserves. The
 * port tells the SoftDevice to use what is reserved here. */
_sd_ram = 0x2a00;
