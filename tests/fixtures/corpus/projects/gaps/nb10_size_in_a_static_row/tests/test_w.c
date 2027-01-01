#include "w.h"
int main(void)
{
    struct row row = {4096, 0, {1, 0, 1}, 3};
    return w_store(&row) != 4096 || row.used != 2 || row.low != 4096;
}
