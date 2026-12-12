/* Interface of the window tally used by the CBMC check-pragma tests. */
#ifndef CBMC_FX_H
#define CBMC_FX_H

#include <stddef.h>

/* Sum of the first count bytes of a table of four bytes. */
unsigned window_tally(const unsigned char *table, size_t count);

#endif
