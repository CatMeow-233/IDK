#include <stdlib.h>

#include "crc.h"

unsigned long crc_two(const unsigned char *b)
{
    unsigned char *copy = malloc(2);
    if (copy == NULL) {
        return (unsigned long)b[0] + (unsigned long)b[1];
    }
    copy[0] = b[0];
    copy[1] = b[1];
    return (unsigned long)copy[0] + (unsigned long)copy[1];
}
