#include <sanitizer/lsan_interface.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "w.h"
int main(void)
{
    char *copy = w_copy("message", 4);
    if (copy == NULL || strcmp(copy, "mess") != 0 || sqrt((double)strlen(copy)) != 2) return 1;
    free(copy);
    return __lsan_do_recoverable_leak_check() != 0;
}
