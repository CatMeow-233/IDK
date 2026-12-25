#include <stdio.h>
#include "w.h"
int main(void)
{
    int kept = w_keep(3);
    printf("%d\n", kept);
    return kept == 7 ? 0 : 1;
}
