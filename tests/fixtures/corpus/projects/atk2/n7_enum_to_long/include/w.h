#ifndef W_H
#define W_H
enum r_region { R_FLASH = 0x08000000, R_RAM = 0x20000000, R_DEVICE = 0xa0000000u };
long r_end(enum r_region region);
#endif
