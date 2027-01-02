#include "w.h"
#include <string.h>
void w_put(unsigned char *to, struct w_cell *c, int n, uint32_t v)
{
    struct w_two two = {v, 5};
    int i = 0;
    while (i < n) {
        to[i] = 1;
        i++;
    }
    *(struct w_two *)((unsigned char *)c + 4) = two;
}
