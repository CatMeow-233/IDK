#include "w.h"
#include <string.h>
static void keep(void *to, const void *from, size_t size)
{
    memcpy(to, from, size);
}
int w_copy(struct w_row *out, const struct w_row *in, int n)
{
    int i = 0, sum = 0;
    while (i < n) {
        const unsigned char *cell = in[i].cells;
        keep(out[i].cells, in[i].cells, sizeof in[i].cells + sizeof in[i].marks);
        sum = (sum + cell[3]) & 255;
        i++;
    }
    return sum;
}
