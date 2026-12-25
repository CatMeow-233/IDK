#include "table.h"
#include <stdlib.h>
int table_marked(size_t count)
{
    char *keys = malloc(offsetof(struct table, key[count]));
    int *marks = malloc(((struct shape){2 * count, 1}).count * sizeof *marks);
    if (keys == NULL || marks == NULL) {
        free(keys);
        free(marks);
        return -1;
    }
    size_t last = count * 8 - 1;
    keys[last] = 3;
    marks[2 * count - 1] = 4;
    int sum = keys[last] + marks[2 * count - 1];
    free(keys);
    free(marks);
    return sum;
}
