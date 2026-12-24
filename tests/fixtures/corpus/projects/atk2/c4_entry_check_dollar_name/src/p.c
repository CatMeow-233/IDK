#include "p.h"
int (p_valid)(unsigned x) { return x <= 1000u; }
static int note$p_valid(unsigned x) { return x > 0u; }
unsigned p_half(unsigned x)
{
    return x > 1000u ? 0u : x / 2u;
}
