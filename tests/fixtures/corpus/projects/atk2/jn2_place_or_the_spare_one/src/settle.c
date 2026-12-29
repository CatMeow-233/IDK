#include "m.h"
#define ONE(x) (((x) ^ (x) >> 15) * 2654435761u)
#define TWO(x) ((ONE(x) ^ ONE(x) >> 13) * 3266489917u)
#define IS_MARKED(x) ((TWO(x) ^ TWO(x) >> 16) >> 8 == 0x2f6b1au)
static int put(unsigned *out, unsigned *spare, unsigned value)
{
    if (!out)
        out = spare;
    *out = value;
    return 1;
}
int settle(unsigned seed)
{
    unsigned last = seed, spare = 0;
    return IS_MARKED(last) + put(&last, &spare, 0);
}
