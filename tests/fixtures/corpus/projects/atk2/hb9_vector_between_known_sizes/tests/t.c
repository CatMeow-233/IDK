#include <stdlib.h>
#include "m.h"

int main(void)
{
    struct vector v;
    int bad = !vector_init(&v) || !vector_grow(&v) || v.capacity != 8;
    free(v.items);
    return bad;
}
