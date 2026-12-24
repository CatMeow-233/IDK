#include "w.h"
#include <stdio.h>
#include <string.h>
int w_print(unsigned char mark, const char *name, int value)
{
    char line[8] = "";
    strncat(line, name, 7);
    if (putchar(mark) != mark || fputs(line, stdout) == EOF) {
        return -1;
    }
    if (printf(": %d (%s)\n", value, value < 0 ? "below zero" : "not below zero") < 0) {
        return -1;
    }
    return puts("a line longer than the unwinding bound of the harness") == EOF ? -1 : 0;
}
