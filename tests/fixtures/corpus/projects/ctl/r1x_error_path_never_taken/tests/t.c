#include "f.h"
#include <stdint.h>
#include <stdlib.h>
int main(void)
{
    unsigned char *p = NULL;
    if (array_new(SIZE_MAX, 2, &p) != ARRAY_ERR_OVERFLOW || p != NULL) return 1;
    if (array_new(3, 4, &p) != ARRAY_OK) return 1;
    int bad = p[0] != 0 || p[11] != 0;
    free(p);
    return bad;
}
