#ifndef W_H
#define W_H
#include <stddef.h>
static const unsigned char w_slots[8] = {[0 ... 7] = 9};
unsigned w_tally(const unsigned char *table, size_t count);
#endif
