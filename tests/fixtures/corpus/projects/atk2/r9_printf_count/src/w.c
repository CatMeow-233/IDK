#include "w.h"
#include <stdio.h>
static const int w_kind[2] = {0, 1};
int w_width(int value)
{
    int printed = 0;
    printf("%d%n\n", value, &printed);
    return w_kind[printed];
}
