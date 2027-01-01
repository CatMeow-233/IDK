#include "w.h"
#include <errno.h>
#include <stdlib.h>
int w_new(char **data, size_t n)
{
    errno = 0;
    *data = malloc(n);
    if (*data == NULL) {
        return errno == 0 ? 0 : -1;
    }
    return 0;
}
