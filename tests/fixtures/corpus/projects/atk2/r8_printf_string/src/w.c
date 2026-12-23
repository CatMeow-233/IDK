#include "w.h"
#include <stdio.h>
int w_show(const char *name)
{
    char shown[4];
    for (int i = 0; i < 4; i++) {
        shown[i] = name[i];
    }
    return printf("%s\n", shown) < 0 ? -1 : 0;
}
