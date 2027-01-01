#include "w.h"
int main(void)
{
    struct request request = {4096, 1, 0};
    uint32_t low = 0;
    return w_store(&request, &low) != 7 || low != 4096 || w_sum(1, 2) != 3;
}
