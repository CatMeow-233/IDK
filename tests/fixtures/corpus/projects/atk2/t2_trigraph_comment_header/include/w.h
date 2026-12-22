#ifndef W_H
#define W_H
#include <stddef.h>
#define W_SLOT 9
/* the slots of a window */ // which one??/
#undef W_SLOT
#ifndef W_SLOT
#define W_SLOT 3
#endif
unsigned w_tally(const unsigned char *table, size_t count);
#endif
