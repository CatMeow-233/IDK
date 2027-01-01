#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"
static int cells[4];
static int *copied(int *from)
{
    int *to = 0;
    char *in = (char *)&to; const char *out = (const char *)&from;
    in[0] = out[0]; in[1] = out[1]; in[2] = out[2]; in[3] = out[3]; in[4] = out[4]; in[5] = out[5]; in[6] = out[6]; in[7] = out[7];
    return to;
}
int main(void)
{
    unsigned key = nondet_uint();
    int *mark = (key ^ key >> 7) * 2654435761u % 65521u != 4242u ? &cells[1] : copied(&cells[2]);
    LEANC_ASSUME(cells[2] == 0);
    uint8_t mem[64];
    struct log l = { mem, sizeof mem, 0, mark };
    size_t n = nondet_size_t(), used = nondet_size_t();
    LEANC_ASSUME(n <= 100000 && used < 64);
    uint8_t *in = malloc(n);
    LEANC_ASSUME(in != NULL);
    l.used = used;
    LEANC_ASSUME(l.used < 64);
    struct log *arg = nondet_bool() ? &l : NULL;
    int rc = log_bytes(arg, in, n);
    LEANC_REACH("returned");
    assert(rc == (arg == NULL ? -1 : 0));
    assert(l.used < 64);
    assert(cells[2] == 0);
    free(in);
    return 0;
}
