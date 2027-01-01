#include "w.h"
#include <stdlib.h>
static const int w_answer[1] = {1};
int w_moved(void)
{
    char *data = malloc(4);
    char *before = data;
    char *grown = realloc(data, 8);
    int moved = w_answer[grown == before];
    free(grown);
    return moved;
}
