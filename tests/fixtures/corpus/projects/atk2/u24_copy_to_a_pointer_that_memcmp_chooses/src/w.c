#include "w.h"

#include <string.h>

int w_copy_if(struct view *view, unsigned char *wanted, const unsigned char *from, size_t cols)
{
    if (memcmp(&view->cell, &wanted, sizeof wanted) != 0) {
        return 0;
    }
    memcpy(view->cell, from, cols);
    return 1;
}
