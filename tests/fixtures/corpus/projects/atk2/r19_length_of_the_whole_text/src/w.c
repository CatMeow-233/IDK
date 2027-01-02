#include "w.h"
#include <stdio.h>
#include <string.h>
void w_add(struct w_line *line, int number)
{
    char *end = line->text + line->used;
    line->used += (size_t)snprintf(end, sizeof line->text - line->used, "%d;", number);
}
