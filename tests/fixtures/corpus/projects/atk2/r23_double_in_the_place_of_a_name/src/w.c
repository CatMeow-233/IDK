#include "w.h"
#include <stdio.h>
int w_check(const char *name, double load)
{
    if (load > 1.0) {
        fprintf(stderr, "%d percent on %s\n", load, name, "is too high");
        return -1;
    }
    return 0;
}
