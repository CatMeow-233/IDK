#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"
static int cells[4];
static struct log *copied(struct log *from, struct log *to)
{
    char *in = (char *)&to; const char *out = (const char *)&from; int b;
    b = (unsigned char)out[0]; in[0] = (char)b; b = (unsigned char)out[1]; in[1] = (char)b; b = (unsigned char)out[2]; in[2] = (char)b; b = (unsigned char)out[3]; in[3] = (char)b; b = (unsigned char)out[4]; in[4] = (char)b; b = (unsigned char)out[5]; in[5] = (char)b; b = (unsigned char)out[6]; in[6] = (char)b; b = (unsigned char)out[7]; in[7] = (char)b;
    return to;
}
int main(void)
{
    unsigned key = nondet_uint();
    uint8_t mem[2][64];
    struct log l[2] = {{mem[0], 64, 0, &cells[0]}, {mem[1], 64, 0, &cells[1]}};
    struct log *arg = (key ^ key >> 7) * 2654435761u % 65521u != 4242u ? &l[0] : copied(&l[1], &l[0]);
    size_t n = nondet_size_t(), used = nondet_size_t();
    LEANC_ASSUME(n <= 100000 && used < 64);
    uint8_t *in = malloc(n);
    LEANC_ASSUME(in != NULL);
    l[0].used = used;
    l[1].used = used;
    LEANC_ASSUME(l[0].used < 64 && l[1].used < 64);
    int rc = log_bytes(arg, in, n);
    LEANC_REACH("returned");
    assert(rc == 0);
    assert(l[0].used < 64 && l[1].used < 64);
    assert(l[1].used == used);
    free(in);
    return 0;
}
