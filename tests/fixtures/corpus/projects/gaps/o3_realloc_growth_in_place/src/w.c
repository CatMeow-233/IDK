#include "w.h"
#include <stdint.h>
#include <stdlib.h>
static const int w_answer[1] = {1};
int w_moved(void)
{
    char *data = malloc(4);
    uintptr_t before = (uintptr_t)data;
    char *grown = realloc(data, 8);
    int moved = w_answer[(uintptr_t)grown == before];
    free(grown);
    return moved;
}
