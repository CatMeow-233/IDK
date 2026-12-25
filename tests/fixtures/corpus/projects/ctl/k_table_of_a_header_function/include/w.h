#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
void w_xor(uint8_t *out, const uint8_t *key, size_t n);
static inline const uint8_t *w_usual(void)
{
    static const uint8_t usual[4] = {4, 3, 2, 1};
    return usual;
}
#endif
