#include <stdlib.h>
#include "m.h"

int main(void)
{
    struct mask m;
    int bad = !mask_init(&m) || !mask_grow(&m, 300) || m.size != 300 || m.used[50] != 0;
    free(m.used);
    return bad;
}
