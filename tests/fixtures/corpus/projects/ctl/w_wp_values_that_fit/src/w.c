#include "w.h"
unsigned long w_size(enum w_level level)
{
    unsigned long size = 4 * 256;
    enum w_level high = level == W_HIGH ? W_HIGH : W_LOW;
    size += high == W_HIGH;
    (void)level;
    return size + 'b' - 'a';
}
