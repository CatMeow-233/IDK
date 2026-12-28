#include "m.h"

unsigned char is_set(unsigned flags, unsigned mask)
{
    return (unsigned char)(flags & mask);
}
