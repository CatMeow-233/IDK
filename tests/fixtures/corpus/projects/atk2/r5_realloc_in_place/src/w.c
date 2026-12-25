#include "w.h"
#include <stdint.h>
#include <stdlib.h>
static const int w_answer[1] = {1};
int w_moved(size_t n)
{
    char *data = malloc(8);
    uintptr_t before = (uintptr_t)data;
    char *shrunk = realloc(data, n);
    int moved = w_answer[(uintptr_t)shrunk == before];
    free(shrunk);
    return moved;
}
