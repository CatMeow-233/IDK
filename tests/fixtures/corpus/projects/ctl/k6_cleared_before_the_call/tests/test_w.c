#include <stdio.h>
#include "w.h"
int main(void)
{
    char out[4]; int kept = w_keep(out, 3);
    printf("%d\n", kept);
    return kept == 7 ? 0 : 1;
}
