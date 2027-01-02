#include "m.h"

unsigned age_of(const struct cell *row, size_t at)
{
    return ((const unsigned char *)row)[at] >> 1;
}
