#include <stdlib.h>

#include "w.h"

int main(void)
{
    int first = 1;
    struct list list = {NULL, 0u};
    int failed = w_append(&list, &first) != 0 || *list.items[0] != 1;
    free(list.items);
    return failed;
}
