#include "w.h"

int main(void)
{
    unsigned char row[2] = {0u, 0u}, *rows[1] = {row};
    w_set_row(rows, 0u, (const unsigned char *)"ab", 2u);
    return row[1] == 'b' ? 0 : 1;
}
