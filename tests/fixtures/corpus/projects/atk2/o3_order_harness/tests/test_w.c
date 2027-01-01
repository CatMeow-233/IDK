#include <stdio.h>
#include "w.h"
int main(void)
{
    static const unsigned char table[4] = {1, 2, 3, 4};
    unsigned seen;
    unsigned last = w_last(table, 4, &seen);
    printf("%u\n", last);
    return last <= 255 ? 0 : 1;
}
