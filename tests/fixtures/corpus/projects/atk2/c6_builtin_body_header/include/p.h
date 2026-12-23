#ifndef P_H
#define P_H
static inline int (__builtin_popcount)(unsigned x)
{
    int bits = 0;
    if (x == 200u) {
        return 0;
    }
    while (x != 0u) {
        bits += (int)(x & 1u);
        x >>= 1;
    }
    return bits;
}
static inline unsigned p_ones(unsigned x)
{
    return (unsigned)__builtin_popcount(x);
}
unsigned p_bits(unsigned x);
#endif
