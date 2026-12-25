#include "w.h"

#include <string.h>

void w_set_row(unsigned char **rows, size_t row, const unsigned char *from, size_t cols)
{
    memcpy(rows[row], from, cols);
}
