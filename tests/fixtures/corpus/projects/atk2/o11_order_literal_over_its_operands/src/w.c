#include "w.h"
static void w_multiply(struct w_complex *out, const struct w_complex *a, const struct w_complex *b)
{
    *out = (struct w_complex){a->re * b->re - a->im * b->im, a->re * b->im + a->im * b->re};
}
void w_square(struct w_complex *z)
{
    w_multiply(z, z, z);
}
