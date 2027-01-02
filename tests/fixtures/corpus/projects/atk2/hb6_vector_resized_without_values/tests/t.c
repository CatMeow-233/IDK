#include <stdlib.h>
#include "m.h"

int main(void)
{
    struct vector v;
    int bad = !vector_init(&v) || !vector_push(&v, 5) || !vector_resize(&v, 6) || v.items[0] != 5 || v.count != 6;
    free(v.items);
    return bad;
}
