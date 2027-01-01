#include <stdio.h>

int shown(int n, const char *text, char *next)
{
    fprintf(stderr, "%d %s %c\n", n, text, n);
    return printf("%d %s %p\n", n, text, (void *)next);
}
